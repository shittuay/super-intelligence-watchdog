"""Leaked credentials are never stored, and posts are deleted after the retention period."""

import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from watchdog.detect import rules
from watchdog.models import Post
from watchdog.store import Store

AWS_KEY = "AKIA" + "ABCDEFGH" * 2
GITHUB_TOKEN = "ghp_" + "a" * 36
BLOCK = "-----BEGIN RSA PRIVATE KEY-----\nMIIEsecret\n-----END RSA PRIVATE KEY-----"


class RedactOnStoreTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def test_keys_are_not_stored_but_hash_is_of_the_original(self):
        post = Post("sample", "1", f"aws {AWS_KEY}\n{BLOCK}\nend", title=f"token {GITHUB_TOKEN}")
        self.store.add_posts([post])
        row = self.store.db.execute("SELECT * FROM posts").fetchone()
        for secret in (AWS_KEY, GITHUB_TOKEN, "MIIEsecret"):
            self.assertNotIn(secret, row["title"] + row["body"])
        self.assertTrue(row["body"].endswith("end"))
        self.assertEqual(row["content_sha256"], post.content_sha256)

    def test_stored_posts_still_raise_credential_flags(self):
        self.store.add_posts([Post("sample", "1", f"aws {AWS_KEY} and {GITHUB_TOKEN}\n{BLOCK}")])
        stored = self.store.post_from_row(self.store.db.execute("SELECT * FROM posts").fetchone())
        ids = {f.rule_id for f in rules.scan(stored)}
        self.assertTrue({"cred.aws", "cred.github", "cred.private_key"} <= ids)

    def test_one_redacted_key_is_one_kind_of_key(self):
        stored = Post("sample", "1", rules.redact("key sk-ant-" + "b" * 30))
        ids = [f.rule_id for f in rules.scan(stored) if f.category == "credential_exposure"]
        self.assertEqual(ids, ["cred.anthropic"])

    def test_redact_is_idempotent(self):
        once = rules.redact(f"{AWS_KEY}\n{BLOCK}\nafter the block")
        self.assertEqual(rules.redact(once), once)
        self.assertIn("after the block", once)

    def test_older_databases_are_redacted_when_opened(self):
        path = self._tmp_db()
        Store(path).db.close()
        db = sqlite3.connect(path)
        db.execute("INSERT INTO posts (source, external_id, author, community, title, body, url, created_at,"
                   " fetched_at, content_sha256) VALUES ('s','1','','','',?,'','','','h')", (f"key {AWS_KEY}",))
        db.commit()
        db.close()
        body = Store(path).db.execute("SELECT body FROM posts").fetchone()[0]
        self.assertNotIn(AWS_KEY, body)

    def _tmp_db(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        return os.path.join(directory, "w.db")


class PurgeTest(unittest.TestCase):
    def test_deletes_only_expired_posts_and_their_flags(self):
        store = Store(":memory:")
        now = datetime(2026, 12, 31, tzinfo=timezone.utc)
        old = (now - timedelta(days=31)).isoformat(timespec="seconds")
        new = (now - timedelta(days=5)).isoformat(timespec="seconds")
        store.add_posts([Post("sample", "old", f"leak {AWS_KEY}", fetched_at=old),
                         Post("sample", "new", f"leak {AWS_KEY}", fetched_at=new)])
        for row in store.db.execute("SELECT * FROM posts").fetchall():
            store.record_analysis(row["id"], "rules", rules.scan(store.post_from_row(row)))

        self.assertEqual(store.purge(30, "tester", now=now), 1)
        self.assertEqual([r["external_id"] for r in store.db.execute("SELECT external_id FROM posts")], ["new"])
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM flags").fetchone()[0], 1)
        self.assertEqual(store.audit(1)[0]["action"], "purged")

    def test_keeps_evidence_behind_a_drafted_report(self):
        store = Store(":memory:")
        now = datetime(2026, 12, 31, tzinfo=timezone.utc)
        old = (now - timedelta(days=60)).isoformat(timespec="seconds")
        store.add_posts([Post("sample", "reported", "x", fetched_at=old), Post("sample", "other", "y", fetched_at=old)])
        reported = store.db.execute("SELECT id FROM posts WHERE external_id = 'reported'").fetchone()[0]
        store.log("tester", "draft_report", "platform: draft.md", post_id=reported)

        self.assertEqual(store.purge(30, "tester", now=now), 1)
        self.assertEqual([r[0] for r in store.db.execute("SELECT id FROM posts")], [reported])


if __name__ == "__main__":
    unittest.main()
