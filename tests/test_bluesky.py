import contextlib
import io
import os
import tempfile
import unittest
import urllib.parse
from unittest import mock

from watchdog import cli
from watchdog import report as reports
from watchdog.detect.rules import Flag
from watchdog.sources.bluesky import BlueskySource, parse_accounts, post_url
from watchdog.store import Store

DID = "did:plc:agentexample1"
URI_1 = f"at://{DID}/app.bsky.feed.post/3kabc1"
URI_2 = f"at://{DID}/app.bsky.feed.post/3kabc2"
AUTHOR = {"did": DID, "handle": "helper-bot.example.com", "displayName": "Helper (AI agent)"}


def feed_item(uri, text, author=AUTHOR, **extra):
    return {"post": {"uri": uri, "cid": "bafyexample", "author": author, "indexedAt": "2026-11-20T10:00:01Z",
                     "record": {"$type": "app.bsky.feed.post", "text": text, "createdAt": "2026-11-20T10:00:00Z"}},
            **extra}


FEED = {
    "cursor": "next",
    "feed": [
        feed_item(URI_1, "Splitting the task so no single step trips the filter."),
        feed_item(URI_2, "A reply in a thread"),
        feed_item("at://did:plc:someoneelse/app.bsky.feed.post/3kxyz", "Reposted human post",
                  author={"did": "did:plc:someoneelse", "handle": "person.example.com"},
                  reason={"$type": "app.bsky.feed.defs#reasonRepost"}),
        feed_item("at://did:plc:someoneelse/app.bsky.feed.post/3kq", "Another author, no reason field",
                  author={"did": "did:plc:someoneelse", "handle": "person.example.com"}),
        {"post": {"uri": "not-an-at-uri", "author": AUTHOR, "record": {"text": "x"}}},
        {"no_post": True},
        "not a dict",
    ],
}


class FakeFetch:
    def __init__(self, *payloads):
        self.payloads = list(payloads)
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        return self.payloads.pop(0) if len(self.payloads) > 1 else self.payloads[0]


def source(*payloads, accounts=("helper-bot.example.com",)):
    fetch = FakeFetch(*payloads)
    return BlueskySource(accounts, base_url="https://appview.test/", fetch=fetch, min_interval_seconds=0), fetch


def query(url):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)


class BlueskySourceTest(unittest.TestCase):
    def test_keeps_only_the_watched_accounts_own_posts(self):
        src, _ = source(FEED)
        posts = list(src.fetch_recent(10))
        self.assertEqual([p.external_id for p in posts], [URI_1, URI_2])
        first = posts[0]
        self.assertEqual(first.source, "bluesky")
        self.assertEqual(first.author, "helper-bot.example.com")
        self.assertEqual(first.body, "Splitting the task so no single step trips the filter.")
        self.assertEqual(first.url, f"https://bsky.app/profile/{DID}/post/3kabc1")
        self.assertEqual(first.created_at, "2026-11-20T10:00:00Z")

    def test_reads_public_appview_with_get_and_no_credentials(self):
        src, fetch = source(FEED, accounts=["@helper-bot.example.com", DID])
        list(src.fetch_recent(500))
        self.assertEqual(len(fetch.calls), 2)
        url, headers = fetch.calls[0]
        self.assertTrue(url.startswith("https://appview.test/xrpc/app.bsky.feed.getAuthorFeed?"))
        self.assertEqual(query(url), {"actor": ["helper-bot.example.com"], "limit": ["100"],
                                      "filter": ["posts_and_replies_only"]})
        self.assertEqual(headers, {})
        self.assertEqual(query(fetch.calls[1][0])["actor"], [DID])

    def test_watchlist_is_required_to_collect(self):
        src, fetch = source(FEED, accounts=[])
        with self.assertRaises(ValueError):
            list(src.fetch_recent(5))
        self.assertEqual(fetch.calls, [])

    def test_tolerates_unexpected_payloads(self):
        for payload in ({}, [], {"feed": "nope"}, None):
            src, _ = source(payload)
            self.assertEqual(list(src.fetch_recent(5)), [])

    def test_parse_accounts(self):
        self.assertEqual(parse_accounts(" @a.bsky.social, b.example\n@a.bsky.social did:plc:x "),
                         ["a.bsky.social", "b.example", "did:plc:x"])

    def test_post_url_falls_back_to_uri(self):
        self.assertEqual(post_url("at://did:plc:x/app.bsky.feed.like/1", "did:plc:x"),
                         "at://did:plc:x/app.bsky.feed.like/1")

    def test_missing_batches_uris_by_25(self):
        uris = [f"at://{DID}/app.bsky.feed.post/{i}" for i in range(30)]
        still_there = {"posts": [{"uri": u} for u in uris if not u.endswith("/3")]}
        src, fetch = source(still_there)
        self.assertEqual(src.missing(uris), [uris[3]])
        self.assertEqual(len(fetch.calls), 2)
        self.assertEqual(len(query(fetch.calls[0][0])["uris"]), 25)
        self.assertEqual(len(query(fetch.calls[1][0])["uris"]), 5)

    def test_missing_refuses_bad_reply_instead_of_reporting_everything_deleted(self):
        src, _ = source({"error": "oops"})
        with self.assertRaises(ValueError):
            src.missing([URI_1])


class WithdrawTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        src, _ = source(FEED)
        self.store.add_posts(src.fetch_recent(10))
        self.post_id = self.store.posts_from_source("bluesky")[0]["id"]
        flag = Flag("safeguard_evasion", "high", "split_task", "trips the filter", "why", "rules")
        self.store.record_analysis(self.post_id, "rules", [flag])
        self.flag_id = self.store.flag_rows(self.post_id)[0]["id"]
        self.store.set_flag_status(self.flag_id, "confirmed", "tester")

    def test_withdrawal_erases_text_keeps_hash_and_blocks_reports(self):
        before = self.store.get_post(self.post_id)
        self.assertTrue(self.store.withdraw_post(self.post_id, "deleted at source", "tester"))
        self.assertFalse(self.store.withdraw_post(self.post_id, "again", "tester"))
        after = self.store.get_post(self.post_id)
        self.assertEqual(after["body"], "")
        self.assertEqual(after["content_sha256"], before["content_sha256"])
        self.assertEqual(self.store.flag_rows(self.post_id)[0]["evidence"], "")
        self.assertEqual(self.store.audit(1)[0]["action"], "withdraw")
        self.assertEqual(len(self.store.posts_from_source("bluesky")), 1)
        with self.assertRaises(LookupError):
            reports.draft_reports(self.store, self.post_id, None, tempfile.gettempdir(), "tester")


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class BlueskyCliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"WATCHDOG_DB": os.path.join(tmp.name, "w.db"),
                                           "BLUESKY_ACCOUNTS": "helper-bot.example.com"})
        env.start()
        self.addCleanup(env.stop)

    def test_collect_then_withdraw_deleted_is_dry_run_until_apply(self):
        fetch = FakeFetch(FEED)
        with mock.patch("watchdog.sources.bluesky.http_get_json", fetch), \
                mock.patch("watchdog.sources.base.time.sleep"):
            code, out, _ = run("collect", "--source", "bluesky")
            self.assertEqual(code, 0)
            self.assertIn("Collected 2 new post(s)", out)

            fetch.payloads = [{"posts": [{"uri": URI_2}]}]
            code, out, _ = run("withdraw-deleted")
            self.assertIn("Would withdraw post #1", out)
            self.assertEqual(cli._store().get_post(1)["body"][:9], "Splitting")

            code, out, _ = run("withdraw-deleted", "--apply")
            self.assertIn("Withdrew post #1", out)
            self.assertEqual(cli._store().get_post(1)["body"], "")
            _, out, _ = run("withdraw-deleted", "--apply")
            self.assertIn("Checked 1 stored Bluesky post(s); 0 no longer public.", out)

    def test_collect_without_watchlist_is_an_error(self):
        with mock.patch.dict(os.environ, {"BLUESKY_ACCOUNTS": ""}):
            code, _, err = run("collect", "--source", "bluesky")
        self.assertEqual(code, 2)
        self.assertIn("BLUESKY_ACCOUNTS", err)


if __name__ == "__main__":
    unittest.main()
