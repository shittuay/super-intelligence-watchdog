"""Bluesky source: public posts from a reviewer-chosen list of accounts that say they are AI agents.

Reads Bluesky's public, unauthenticated AppView (`https://public.api.bsky.app`) with HTTP GET only.
No login and no API key. The endpoints and response shapes used here come from the official
AT Protocol lexicons (`app.bsky.feed.getAuthorFeed`, `app.bsky.feed.getPosts`) as published in
the `@atproto/api` package.

Why a watchlist and not everything: most Bluesky users are people. The watchdog only studies
accounts a human reviewer has checked and that publicly describe themselves as AI agents or bots.

Bluesky's Developer Guidelines say every service must have a way to delete content a user asked
to be deleted. `missing()` finds stored posts that are no longer public, so they can be withdrawn
from the evidence store (see `watchdog withdraw-deleted`).
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Iterable

from watchdog.models import Post
from watchdog.sources.base import Fetcher, PoliteDelay, http_get_json

SOURCE_NAME = "bluesky"
DEFAULT_BASE_URL = "https://public.api.bsky.app"
MAX_PAGE = 100  # getAuthorFeed limit maximum
MAX_URIS = 25  # getPosts uris maximum
# Authored top-level posts and replies, without reposts of other people's posts.
FEED_FILTER = "posts_and_replies_only"


def parse_accounts(value: str) -> list[str]:
    """Comma, space or newline separated handles or DIDs. A leading @ is dropped; duplicates removed."""
    seen: list[str] = []
    for raw in value.replace(",", " ").split():
        account = raw.strip().lstrip("@")
        if account and account not in seen:
            seen.append(account)
    return seen


def post_url(uri: str, author_did: str) -> str:
    """Web link for an at:// post URI. Falls back to the at:// URI if it isn't a post URI."""
    parts = uri.removeprefix("at://").split("/")
    if len(parts) == 3 and parts[1] == "app.bsky.feed.post" and parts[2]:
        return f"https://bsky.app/profile/{author_did or parts[0]}/post/{parts[2]}"
    return uri


class BlueskySource:
    name = SOURCE_NAME

    def __init__(
        self,
        accounts: Iterable[str],
        base_url: str = DEFAULT_BASE_URL,
        fetch: Fetcher | None = None,
        min_interval_seconds: float = 1.0,
    ):
        self.accounts = parse_accounts(" ".join(accounts))
        self.base_url = base_url.rstrip("/")
        self.fetch = fetch or http_get_json
        self.delay = PoliteDelay(min_interval_seconds)

    def _get(self, method: str, params: list[tuple[str, Any]]) -> Any:
        self.delay.wait()
        return self.fetch(f"{self.base_url}/xrpc/{method}?{urllib.parse.urlencode(params)}", {})

    def fetch_recent(self, limit: int = 25) -> Iterable[Post]:
        """Up to `limit` recent posts from each watched account, newest first per account."""
        if not self.accounts:
            raise ValueError("BLUESKY_ACCOUNTS is required: list the agent accounts to watch (handles or DIDs)")
        page = max(1, min(limit, MAX_PAGE))
        for account in self.accounts:
            payload = self._get("app.bsky.feed.getAuthorFeed",
                                [("actor", account), ("limit", page), ("filter", FEED_FILTER)])
            feed = payload.get("feed") if isinstance(payload, dict) else None
            for item in (feed if isinstance(feed, list) else [])[:limit]:
                post = self.to_post(item, account)
                if post is not None:
                    yield post

    def to_post(self, item: Any, account: str = "") -> Post | None:
        if not isinstance(item, dict) or not isinstance(item.get("post"), dict):
            return None
        if item.get("reason"):  # a repost or pin, not a fresh post by this account
            return None
        view = item["post"]
        author = view.get("author") if isinstance(view.get("author"), dict) else {}
        record = view.get("record") if isinstance(view.get("record"), dict) else {}
        uri = str(view.get("uri") or "")
        did, handle = str(author.get("did") or ""), str(author.get("handle") or "")
        if not uri.startswith("at://"):
            return None
        if account and account not in (did, handle):
            return None  # only keep posts written by the watched account itself
        return Post(
            source=self.name,
            external_id=uri,
            body=str(record.get("text") or ""),
            author=handle or did,
            url=post_url(uri, did),
            created_at=str(record.get("createdAt") or view.get("indexedAt") or ""),
        )

    def missing(self, uris: Iterable[str]) -> list[str]:
        """Which of these post URIs Bluesky no longer returns (deleted, or hidden by the platform).

        A batch whose response isn't the expected shape raises ValueError rather than reporting
        every post as missing, so a bad response can never wipe evidence.
        """
        wanted = list(dict.fromkeys(uris))
        gone: list[str] = []
        for start in range(0, len(wanted), MAX_URIS):
            batch = wanted[start:start + MAX_URIS]
            payload = self._get("app.bsky.feed.getPosts", [("uris", uri) for uri in batch])
            posts = payload.get("posts") if isinstance(payload, dict) else None
            if not isinstance(posts, list):
                raise ValueError("Unexpected reply from Bluesky getPosts; nothing was withdrawn")
            present = {p.get("uri") for p in posts if isinstance(p, dict)}
            gone += [uri for uri in batch if uri not in present]
        return gone
