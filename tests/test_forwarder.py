import json
import tempfile
import unittest
from pathlib import Path

from spool_for_plex.forwarder import WebhookForwarder, WebhookForwardError


class ForwarderTests(unittest.TestCase):
    def test_spool_flush_preserves_unsent_events_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool = Path(tmp) / "outbox.jsonl"
            forwarder = WebhookForwarder("https://example.invalid/webhook", spool)
            forwarder.spool({"dedup_key": "one"})
            forwarder.spool({"dedup_key": "two"})

            calls = []

            def failing_post(payload):
                calls.append(payload["dedup_key"])
                raise WebhookForwardError("offline")

            forwarder.post = failing_post
            self.assertEqual(forwarder.flush_spool(), 0)
            lines = [json.loads(line) for line in spool.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([line["dedup_key"] for line in lines], ["one", "two"])
            self.assertEqual(calls, ["one"])

    def test_spool_flush_removes_successfully_sent_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool = Path(tmp) / "outbox.jsonl"
            forwarder = WebhookForwarder("https://example.invalid/webhook", spool)
            forwarder.spool({"dedup_key": "one"})
            forwarder.post = lambda payload: None
            self.assertEqual(forwarder.flush_spool(), 1)
            self.assertFalse(spool.exists())



    def test_public_webhook_requires_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                WebhookForwarder("http://example.com/webhook", Path(tmp) / "outbox.jsonl")
            local = WebhookForwarder("http://192.168.1.20:9000/webhook", Path(tmp) / "outbox.jsonl")
            self.assertEqual(local.webhook_url, "http://192.168.1.20:9000/webhook")


if __name__ == "__main__":
    unittest.main()
