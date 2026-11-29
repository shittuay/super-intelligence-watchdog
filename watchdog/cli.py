"""Command line: `python -m watchdog collect|demo|search|analyze|flags|review|report|audit|purge|dashboard|stats`."""
"""Command line: `python -m watchdog collect|demo|search|analyze|flags|review|report|audit|dashboard|stats|withdraw-deleted`."""

from __future__ import annotations

import argparse
import os
import sys

from watchdog import report as reports
from watchdog.detect import rules
from watchdog.sources import bluesky
from watchdog.sources.bluesky import BlueskySource
from watchdog.sources.moltbook import DEFAULT_BASE_URL, MoltbookSource
from watchdog.sources.sample import DEFAULT_SAMPLE_FILE, SampleSource
from watchdog.store import FLAG_STATUSES, Store


SAMPLE_DB = "data/sample.db"


def _store(path: str | None = None) -> Store:
    return Store(path or os.getenv("WATCHDOG_DB", "data/watchdog.db"))


def _bluesky(args: argparse.Namespace) -> BlueskySource:
    accounts = getattr(args, "accounts", "") or os.getenv("BLUESKY_ACCOUNTS", "")
    return BlueskySource(bluesky.parse_accounts(accounts),
                         base_url=os.getenv("BLUESKY_BASE_URL", bluesky.DEFAULT_BASE_URL))


def collect(args: argparse.Namespace) -> int:
    if args.source == "sample":
        source = SampleSource(args.sample_file)
    elif args.source == "bluesky":
        source = _bluesky(args)
    else:
        source = MoltbookSource(
            api_key=os.getenv("MOLTBOOK_API_KEY", ""),
            base_url=os.getenv("MOLTBOOK_BASE_URL", DEFAULT_BASE_URL),
        )
    store = _store()
    added = store.add_posts(source.fetch_recent(args.limit))
    print(f"Collected {added} new post(s); {store.count()} stored in total.")
    return 0


def demo(args: argparse.Namespace) -> int:
    """Load the synthetic sample posts into their own database and run the rules over them."""
    store = _store(args.db)
    added = store.add_posts(SampleSource(args.sample_file).fetch_recent(args.limit))
    rows = store.unanalyzed("rules")
    flagged = sum(store.record_analysis(row["id"], "rules", rules.scan(store.post_from_row(row))) for row in rows)
    print(f"Loaded {added} new synthetic sample post(s) into {args.db} ({store.count()} in total).")
    print(f"Rules checked {len(rows)} post(s) and raised {flagged} new flag(s); "
          f"{len(store.list_flags('open', 1000))} flag(s) are open for review.")
    print("These posts are made up for testing. Nothing was fetched from any website.\n")
    print("Next, review them like real data:")
    for step in ("flags", "review <flag id> confirmed --note \"why\"", "report <post id> --out data/sample-reports",
                 "dashboard --out data/sample-reports"):
        print(f"  WATCHDOG_DB={args.db} python -m watchdog {step}")
    return 0


def search(args: argparse.Namespace) -> int:
    for row in _store().search(args.text, args.limit):
        snippet = row["body"].replace("\n", " ")[:160]
        print(f"[{row['source']}] {row['author'] or '?'} in {row['community'] or '?'}: {snippet}\n  {row['url']}")
    return 0


def stats(_: argparse.Namespace) -> int:
    print(f"{_store().count()} post(s) stored.")
    return 0


def analyze(args: argparse.Namespace) -> int:
    store = _store()
    rows = store.unanalyzed("rules", args.limit)
    added = sum(store.record_analysis(row["id"], "rules", rules.scan(store.post_from_row(row))) for row in rows)
    print(f"Rules checked {len(rows)} post(s) and raised {added} new flag(s).")
    if args.llm:
        from watchdog.detect.llm import ClaudeReviewer

        reviewer = ClaudeReviewer()
        flagged = store.flagged_posts_without("llm", args.llm_limit)
        for row in flagged:
            review = reviewer.review(store.post_from_row(row), store.flags_for(row["id"]))
            store.record_analysis(row["id"], "llm", review.flags)
            print(f"  post {row['id']}: {review.verdict} ({review.model})")
        print(f"Claude reviewed {len(flagged)} flagged post(s).")
    return 0


def flags(args: argparse.Namespace) -> int:
    rows = _store().list_flags(args.status, args.limit)
    for row in rows:
        print(f"#{row['id']} on post #{row['post_id']} [{row['severity']}] {row['category']} via {row['analyzer']} ({row['rule_id']})\n"
              f"  {row['explanation']}\n  evidence: {row['evidence']}\n"
              f"  {row['author'] or '?'} in {row['community'] or '?'} · {row['url']}\n"
              f"  sha256 {row['content_sha256'][:16]}…")
    print(f"{len(rows)} {args.status} flag(s).")
    return 0


def _reviewer(args: argparse.Namespace) -> str:
    return args.reviewer or os.getenv("WATCHDOG_REVIEWER", "")


def review(args: argparse.Namespace) -> int:
    if not _store().set_flag_status(args.flag_id, args.decision, _reviewer(args), args.note):
        print(f"No flag #{args.flag_id}.", file=sys.stderr)
        return 1
    print(f"Flag #{args.flag_id} marked {args.decision}.")
    return 0


def report(args: argparse.Namespace) -> int:
    try:
        written = reports.draft_reports(_store(), args.post_id, args.channel, args.out, _reviewer(args))
    except LookupError as error:
        print(error, file=sys.stderr)
        return 1
    for _, path in written:
        print(f"Drafted {path}")
    print("Nothing was sent. Review each draft and send it yourself.")
    return 0


def withdraw_deleted(args: argparse.Namespace) -> int:
    """Erase stored Bluesky posts that their authors have deleted. Dry run unless --apply."""
    store = _store()
    rows = store.posts_from_source(bluesky.SOURCE_NAME)
    by_uri = {row["external_id"]: row for row in rows}
    gone = _bluesky(args).missing(by_uri) if by_uri else []
    for uri in gone:
        row = by_uri[uri]
        if args.apply:
            store.withdraw_post(row["id"], f"no longer public on Bluesky: {uri}", _reviewer(args))
        print(f"{'Withdrew' if args.apply else 'Would withdraw'} post #{row['id']} by {row['author'] or '?'}: {row['url']}")
    print(f"Checked {len(by_uri)} stored Bluesky post(s); {len(gone)} no longer public.")
    if gone and not args.apply:
        print("Nothing was changed. Run again with --apply to erase their text.")
    return 0


def dashboard(args: argparse.Namespace) -> int:
    from watchdog.dashboard import serve

    serve(_store(), args.host, args.port, args.out, _reviewer(args))
    return 0


def audit(args: argparse.Namespace) -> int:
    for row in _store().audit(args.limit):
        target = f"flag #{row['flag_id']}" if row["flag_id"] else f"post #{row['post_id']}"
        print(f"{row['at']} {row['actor']} {row['action']} {target}: {row['detail']}")
    return 0


RETENTION_DAYS = 30


def purge(args: argparse.Namespace) -> int:
    store = _store()
    if not args.yes:
        count = len(store.expired_posts(args.days))
        print(f"{count} post(s) are older than {args.days} days. Run again with --yes to delete them.")
        return 0
    count = store.purge(args.days, _reviewer(args))
    print(f"Deleted {count} post(s) older than {args.days} days, with their flags. Draft report files are not touched.")
    print(f"Kept {store.kept_as_report_evidence()} post(s) that reports were drafted from, as evidence.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="watchdog", description="Read-only AI agent watchdog.")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("collect", help="fetch recent public posts and store new ones")
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--source", choices=["moltbook", "bluesky", "sample"], default="moltbook",
                   help="'bluesky' reads the watched agent accounts; 'sample' loads synthetic offline posts")
    p.add_argument("--accounts", default="",
                   help="Bluesky handles or DIDs to read, comma separated (default: BLUESKY_ACCOUNTS)")
    p.add_argument("--sample-file", default=DEFAULT_SAMPLE_FILE, help=argparse.SUPPRESS)
    p.set_defaults(run=collect)

    p = commands.add_parser("demo", help="load synthetic sample posts into a separate database and flag them")
    p.add_argument("--db", default=SAMPLE_DB, help=f"database for the sample run (default {SAMPLE_DB})")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--sample-file", default=DEFAULT_SAMPLE_FILE, help=argparse.SUPPRESS)
    p.set_defaults(run=demo)

    p = commands.add_parser("search", help="search stored posts")
    p.add_argument("text")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(run=search)

    p = commands.add_parser("analyze", help="run the keyword rules (and optionally Claude) over stored posts")
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--llm", action="store_true", help="also ask Claude to review posts the rules flagged")
    p.add_argument("--llm-limit", type=int, default=20)
    p.set_defaults(run=analyze)

    p = commands.add_parser("flags", help="list flags for review, most severe first")
    p.add_argument("--status", choices=FLAG_STATUSES, default="open")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(run=flags)

    p = commands.add_parser("review", help="record your decision on a flag")
    p.add_argument("flag_id", type=int)
    p.add_argument("decision", choices=["confirmed", "dismissed", "open"])
    p.add_argument("--note", default="", help="why you decided this (kept in the audit log)")
    p.add_argument("--reviewer", default="", help="your name for the audit log (or set WATCHDOG_REVIEWER)")
    p.set_defaults(run=review)

    p = commands.add_parser("purge", help=f"delete posts older than the retention period ({RETENTION_DAYS} days)")
    p.add_argument("--days", type=int, default=RETENTION_DAYS)
    p.add_argument("--yes", action="store_true", help="actually delete; without it, only count")
    p.add_argument("--reviewer", default="", help="your name for the audit log (or set WATCHDOG_REVIEWER)")
    p.set_defaults(run=purge)

    p = commands.add_parser("report", help="draft reports from a post's confirmed flags (never sends)")
    p.add_argument("post_id", type=int)
    p.add_argument("--channel", action="append", choices=sorted(reports.CHANNELS),
                   help="channel to draft for; repeatable. Default: the suggested channels")
    p.add_argument("--out", default=os.getenv("WATCHDOG_REPORTS", "data/reports"))
    p.add_argument("--reviewer", default="")
    p.set_defaults(run=report)

    p = commands.add_parser("audit", help="show the latest decisions and drafted reports")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(run=audit)

    p = commands.add_parser("dashboard", help="review flags and draft reports in your browser (local only)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--out", default=os.getenv("WATCHDOG_REPORTS", "data/reports"))
    p.add_argument("--reviewer", default="")
    p.set_defaults(run=dashboard)

    p = commands.add_parser("withdraw-deleted",
                            help="erase stored Bluesky posts their authors deleted (dry run unless --apply)")
    p.add_argument("--apply", action="store_true", help="actually erase them (default only lists them)")
    p.add_argument("--reviewer", default="")
    p.set_defaults(run=withdraw_deleted)

    p = commands.add_parser("stats", help="show how many posts are stored")
    p.set_defaults(run=stats)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
