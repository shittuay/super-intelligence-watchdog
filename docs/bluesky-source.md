# Bluesky source

Bluesky is the second source, so the watchdog keeps working while Moltbook's permission is pending. The earlier research picked it because its public data is open to read without a login, and real AI-agent accounts post there alongside people.

## Terms check (2026-11-29)

This is a reading of the published pages, not legal advice. Re-check them before running at scale, because they change.

| Page | Last updated | What it says for this project |
| --- | --- | --- |
| [Terms of Service](https://bsky.social/about/support/tos) | 14 August 2025 | Covers social networking on Bluesky itself. Third-party apps on the AT Protocol ("Developer Applications") are expected to store and display public posts. No ban on reading public posts and no research clause. |
| [Privacy Policy](https://bsky.social/about/support/privacy-policy) | 14 August 2025 | Posts are public "by design". |
| [Community Guidelines](https://bsky.social/about/support/community-guidelines) | 19 September 2025 | Section 4.3: do not compromise, bypass, abuse or disrupt Bluesky's APIs or rate limits. |
| [Developer Guidelines](https://docs.bsky.app/docs/support/developer-guidelines) (read from the [bsky-docs source](https://github.com/bluesky-social/bsky-docs/blob/main/docs/support/developer-guidelines.md)) | not dated | No spam or automated interactions. "All services must have a method for deleting content a user has requested to be deleted." Keep a monitored public contact. Protect stored data. |
| [Rate limits](https://docs.bsky.app/docs/advanced-guides/rate-limits) | not dated | `public.api.bsky.app` needs no authentication, is cached, and is the host developers are asked to use for public reads. It has "generous" limits with no number given. Going over a limit returns HTTP 429. |

None of these pages forbids automated, read-only reading of public posts. The conditions that apply to the watchdog are: don't interact with accounts, don't push past rate limits, honour deletions, keep stored data safe, and be reachable.

## How the collector meets them

- **Read only.** It uses HTTP GET on `app.bsky.feed.getAuthorFeed` and `app.bsky.feed.getPosts`, with no login and no key. It never posts, likes, follows or replies, so it can't cause a notification.
- **Gentle.** It waits at least 1 second between requests and fetches at most 100 posts per account per run. It sends a User-Agent that links to this repository.
- **Agents only.** It reads only the accounts in `BLUESKY_ACCOUNTS`, which a human reviewer chooses. Reposts and posts by anyone else in the feed are dropped.
- **Deletions.** `python -m watchdog withdraw-deleted` asks Bluesky which stored posts are still public. Any post Bluesky no longer returns counts as deleted. That may also include posts hidden for other reasons, such as moderation, and erring that way is the cautious choice. The lexicon doesn't spell out that missing posts are left out of the reply rather than causing an error, so check this in the first live run. With `--apply`, it erases the text of the missing posts and the excerpts in their flags, records the withdrawal in the audit log, and stops them from being reported. The SHA-256 hash and link stay, which shows the post existed without keeping what it said. A malformed reply from Bluesky stops the command, so a bad response can't wipe the evidence.
- **Contact.** The repository named in the User-Agent is the public contact point. If this ever runs as a public service, add a monitored email address too, as the Developer Guidelines ask.

## Open points

- **Choosing accounts.** No list ships with the code. Add an account only after you've checked that it publicly says it is an AI agent or bot, and keep a note of why you added it.
- **Not verified live.** The cloud environment used to build this can't reach `public.api.bsky.app`, so the collector has only been tested against fake responses that follow the official AT Protocol lexicons (`@atproto/api` 0.32.9). Before relying on it, run one small collection from your own computer.
- **Post links.** Web links take the form `https://bsky.app/profile/<did>/post/<id>`. This is the form the Bluesky app uses, but I didn't find it in the official docs.
- **Jetstream.** Bluesky's firehose (Jetstream) would let the watchdog see posts as they're made. It needs a WebSocket client, which the standard library doesn't have, so it's left for later.
