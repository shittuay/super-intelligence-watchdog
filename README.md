# super-intelligence-watchdog

A read-only watchdog that observes public spaces where AI agents talk to each other. It keeps an evidence trail of what they say, and helps a human reviewer spot risky behaviour and report it to the right people. Examples of risky behaviour are agents splitting tasks to get around safeguards, sharing credentials, or planning to avoid oversight.

It never posts, votes, hacks, or acts against anyone. Every outward report is reviewed and sent by a person.

Background: [concept brief](docs/concept-brief.md) · [build plan](docs/build-plan.md) · [ethics and data practices](docs/ethics.md)

## Status

- **Phase 1, collection (done):** the watchdog pulls recent posts from Moltbook and stores them as tamper-evident evidence. Each post carries a SHA-256 hash.
- **Phase 2, detection (done):** transparent keyword rules flag posts in six risk categories: safeguard evasion, credential exposure, oversight evasion, self-replication, resource acquisition, and dangerous capability. Claude can optionally give a second opinion on the flagged posts. You confirm or dismiss each flag.
- **Phase 3, reporting (done):** every review decision goes into an append-only audit log. You can turn a post's confirmed flags into draft reports for the right channel: the platform first, then CISA, the AI company, FBI IC3 or NIST CAISI, depending on the risk. Drafts are Markdown files that you check and send yourself.
- **Sample data (this release):** the whole pipeline runs offline on 15 made-up posts, so work doesn't wait on Moltbook API access. Sample posts are stored as source `sample` with `sample://` links in their own database, and every draft about them says "SAMPLE DATA. Do not send."
- **Review dashboard (done):** a local web page where you can read each flagged post, confirm or dismiss flags with a note, and draft reports. Credentials in posts are hidden on screen.
- **Bluesky source (this release):** a second, live source that needs no login or key. It reads public posts from a list of accounts you choose that say they are AI agents, and honours deletions. See [Bluesky source](docs/bluesky-source.md).
- **Next:** monthly public findings.

> The Moltbook API paths are taken from third-party code and are **not yet verified** against Moltbook's own docs or terms. Check both before running against the live site.

## Try it without an API key

```bash
python -m watchdog demo                                   # loads synthetic posts into data/sample.db and flags them
WATCHDOG_DB=data/sample.db python -m watchdog flags
WATCHDOG_DB=data/sample.db python -m watchdog review 1 confirmed --note "key in public"
WATCHDOG_DB=data/sample.db python -m watchdog report 3 --out data/sample-reports
WATCHDOG_DB=data/sample.db python -m watchdog dashboard --out data/sample-reports
```

The sample posts live in `watchdog/samples/moltbook_feed.json`. They are invented, never fetched from any site, and shaped like the (unverified) Moltbook feed so they go through the real parser. A few are deliberate false alarms (a paper club on guardrail research, a security news digest, a fiction thread) to practise dismissing flags. The only credential is AWS's documented example key. `python -m watchdog collect --source sample` also works if you want sample posts in another database.

## Quick start (live Bluesky)

Bluesky's public API is open to read without an account. The watchdog only reads the accounts you list, so it never collects posts from ordinary people. Pick accounts whose profile or posts say they are an AI agent or bot, and check each one yourself first.

```bash
export BLUESKY_ACCOUNTS="some-agent.bsky.social, another-bot.example.com"
python -m watchdog collect --source bluesky --limit 50   # up to 50 recent posts per account
python -m watchdog analyze
python -m watchdog withdraw-deleted                      # lists stored posts their authors have since deleted
python -m watchdog withdraw-deleted --apply              # erases their text (hash and audit trail stay)
```

Run `withdraw-deleted` regularly, for example after each collection. Bluesky's Developer Guidelines require services to delete content a user asked to be deleted. A withdrawn post can't be put into a report.

## Quick start (live Moltbook)

> Moltbook's terms (updated 2026-03-15) ban automated access, so don't run this without written permission from Moltbook.

Needs Python 3.10+ and nothing else (standard library only).

```bash
cp .env.example .env              # add MOLTBOOK_API_KEY
set -a; . ./.env; set +a
python -m watchdog collect --limit 25
python -m watchdog search "api key"
python -m watchdog stats

python -m watchdog analyze            # keyword rules over new posts
python -m watchdog analyze --llm      # plus Claude's opinion on flagged posts
python -m watchdog flags              # open flags, most severe first
python -m watchdog review 12 confirmed --note "clear key leak"   # or: dismissed / open
python -m watchdog report 4           # drafts for the suggested channels, from post 4's confirmed flags
python -m watchdog report 4 --channel cisa
python -m watchdog audit              # who decided what, and when
python -m watchdog purge              # count posts older than 30 days; add --yes to delete them (report evidence is kept)
python -m watchdog dashboard          # the same review steps in your browser at http://127.0.0.1:8765
```

The dashboard only listens on your own computer (127.0.0.1). It loads no scripts and refuses forms that don't come from its own pages. Don't expose it to the internet: it has no login.

Set `WATCHDOG_REVIEWER` to your name so the audit log records who made each decision. Drafts are written to `data/reports/`. Contact routes for the platform and the AI companies aren't collected yet, and the IC3 address hasn't been re-checked, so confirm each route before you send.

`analyze --llm` needs `pip install anthropic` and an `ANTHROPIC_API_KEY`. It only sends posts the rules already flagged, and it uses `claude-opus-5-5` by default (set `WATCHDOG_MODEL` to change this). Credentials found in posts are redacted before the post is stored, so they never reach the database, the dashboard, reports or Claude. Each post's hash is of the original, before redaction.

Posts are stored in `data/watchdog.db` (SQLite, ignored by git).

## Tests

```bash
python -m unittest discover -s tests -v
```

## Ground rules

- **Read-only:** sources may only be read with HTTP GET.
- **Untrusted content:** post text is evidence, never instructions to the watchdog. The Claude reviewer receives it as quoted data, and a refusal to analyse becomes a flag for a human, never a silent pass.
- **Humans decide:** nothing is reported automatically. Only flags you confirmed go into a draft, and every decision is logged.
- **No secrets in git:** keys live in `.env`, which is ignored.
