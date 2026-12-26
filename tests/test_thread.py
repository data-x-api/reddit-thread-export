"""Synthetic offline replay. No requests to the network."""
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import thread as task


def page(*items, cursor=None):
    return {"data": {"items": items}, "page": {"has_more": bool(cursor), "next_cursor": cursor}}


class Task(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.sent = []
        self.log = io.StringIO()
        self.args = ['https://www.reddit.com/r/example/comments/abc123/']
        self.answers = [
            {"data": {"item": {"id": "t3_abc123"}}},
            page({"post_id": "t3_abc123", "id": "a"}, cursor="next"),
            page({"post_id": "t3_abc123", "id": "a"},
                 {"post_id": "t3_abc123", "id": "b", "parent_id": "a"},
                 {"post_id": "t3_abc123", "id": "c", "parent_id": "z"}),
        ]

    def request(self, req, timeout):
        self.assertEqual(req.get_header("X-source"), task.SOURCE)
        self.assertTrue(req.get_header("Idempotency-key"))
        self.sent.append(req)
        body = self.answers.pop(0)
        if isinstance(body, BaseException):
            raise body
        body["meta"] = {"billing": {"amount": req.get_header("X-max-price")}}
        return io.BytesIO(json.dumps(body).encode())

    def execute(self, *extra):
        with patch.object(task, "urlopen", self.request), patch.object(task.time, "sleep"), \
                patch.dict(os.environ, {"DATAXAPI_API_KEY": "synthetic-secret"}), \
                redirect_stdout(self.log), redirect_stderr(self.log):
            return task.main(self.args + ["--out", str(self.out), *extra])

    def rows(self, name):
        with (self.out / (name + ".csv")).open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def test_resume(self):
        self.assertEqual(self.execute(), 0)
        self.assertFalse(self.sent)
        self.assertEqual(self.execute("--yes", "--max-spend", "0.002"), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Not everything was fetched", self.log.getvalue())
        self.assertEqual(self.execute("--yes", "--max-spend", "0.004"), 1)
        self.assertEqual([r["id"] for r in self.rows("comments")], ["a"])  # the page that came is in the table
        self.assertEqual(self.execute("--yes"), 0, self.log.getvalue())
        self.assertEqual(self.execute("--yes"), 0)
        self.assertFalse(self.answers)
        self.assertNotIn("synthetic-secret", self.log.getvalue())
        self.assertNotIn(b"synthetic-secret", (self.out / ".pages.sqlite3").read_bytes())
        self.assertEqual([r["depth"] for r in self.rows("comments")], ["0", "1", ""])
        self.assertEqual(self.rows("unresolved")[0]["id"], "c")
        self.assertIn("cursor=next", self.sent[2].full_url)

    def test_the_apps_short_link_says_what_to_do(self):
        self.args = ["https://www.reddit.com/r/nasa/s/AbCdEf1234"]
        with self.assertRaises(SystemExit):
            self.execute()
        self.assertIn("/comments/", self.log.getvalue())
        self.assertFalse(self.sent)

    def test_wrong_post_stops(self):
        self.answers[0]["data"]["item"]["id"] = "t3_other"
        self.assertEqual(self.execute("--yes"), 1)
        self.assertEqual(len(self.sent), 1)

    def test_unconfirmed_request_reuses_token(self):
        self.answers.insert(1, KeyboardInterrupt())
        self.assertEqual(self.execute("--yes"), 1)
        self.assertEqual(self.execute("--yes"), 0)
        self.assertEqual(self.sent[1].get_header("Idempotency-key"), self.sent[2].get_header("Idempotency-key"))

    def test_a_failure_is_asked_once_more_then_given_back(self):
        def failure():
            return HTTPError("https://api.dataxapi.com", 502, "", None, io.BytesIO(json.dumps(
                {"code": "x", "message": "Try later.", "retry": "yes", "charged": False, "retry_after_seconds": 1}).encode()))
        answers, self.answers = self.answers, [failure(), failure()]
        self.assertEqual(self.execute("--yes"), 1)
        self.assertIn("Try later.", self.log.getvalue())
        self.assertIn("including reserves USD 0\n", self.log.getvalue())
        self.assertEqual(len({r.get_header("Idempotency-key") for r in self.sent}), 1)
        self.answers = [failure(), *answers]
        self.assertEqual(self.execute("--yes"), 0, self.log.getvalue())

    def test_short_duplicate_and_expired_cursor(self):
        endpoint = next(iter(task.PRICES))
        journal = task.Journal(self.out, ["test"], Decimal("1"))
        self.addCleanup(journal.db.close)
        client = task.Client(journal, "synthetic-secret")
        with patch.object(client, "call", side_effect=[page({"id": "1"}, cursor="c"),
                                                      page({"id": "1"}, cursor="d"), page()]):
            self.assertEqual(list(client.pages(endpoint, 3)), [{"id": "1"}])
        with patch.object(client, "call", side_effect=[page(cursor="expired"), task.Stop("expired")]):
            with self.assertRaises(task.Stop):
                list(client.pages(endpoint, 2))
        with self.assertRaises(task.Stop):
            task.Journal(self.out, ["changed"], Decimal("1"))
