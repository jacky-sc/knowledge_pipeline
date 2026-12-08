import json
import tempfile
import unittest
from pathlib import Path

from knowledge_pipeline.memory.ingest import load_conversations
from knowledge_pipeline.memory.runner import run_brain
from knowledge_pipeline.memory.llm import LLMClient
from knowledge_pipeline.memory.factstore import FactStore
from knowledge_pipeline.memory.store import EventStore


def _write_conversation(root: Path):
    meta = root / "lumo" / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    records = [
        {"i": 0, "session_id": "conv-brain-1", "role": "user",
         "content": "My name is TestPerson and I use Linux.", "create_time": 1767225600.0},
        {"i": 1, "session_id": "conv-brain-1", "role": "assistant",
         "content": "Noted, TestPerson!", "create_time": 1767225601.0},
    ]
    (meta / "conv-brain-1.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    (root / "lumo" / "conv-brain-1.md").write_text(
        '---\ntitle: "Brain Test"\nid: "conv-brain-1"\nsource: lumo\n---\n', encoding="utf-8")


class TestRunBrain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.archive = root / "archive"
        _write_conversation(self.archive)
        self.client = LLMClient(mock_mode=True, cache_path=str(root / "cache.db"))
        self.fact_store = FactStore(db_path=str(root / "facts.db"))
        self.event_store = EventStore(log_path=str(root / "events.jsonl"))

    def tearDown(self):
        self.fact_store.close()
        self.client.close()
        self.tmp.cleanup()

    def _run(self, **kw):
        return run_brain(
            load_conversations(root=self.archive),
            client=self.client,
            fact_store=self.fact_store,
            event_store=self.event_store,
            **kw,
        )

    def test_end_to_end_extraction_stores_verified_facts(self):
        processed, skipped = self._run()
        self.assertEqual((processed, skipped), (1, 0))

        facts = self.fact_store.list_facts()
        self.assertGreater(len(facts), 0)
        self.assertEqual(facts[0]["conversation_id"], "conv-brain-1")
        # mock client quotes verbatim from the source message -> provenance check passes
        self.assertEqual(facts[0]["verdict"], "QUOTE_FOUND")

        self.assertIn("conv-brain-1", self.event_store.get_done_conversation_ids())

    def test_second_run_is_idempotent(self):
        self._run()
        before = len(self.fact_store.list_facts())
        processed, skipped = self._run()
        self.assertEqual((processed, skipped), (0, 1))
        # no duplicate facts created on the re-run
        self.assertEqual(len(self.fact_store.list_facts()), before)

    def test_limit_stops_early(self):
        # only one conversation exists, so limit=0 must process nothing
        processed, skipped = self._run(limit=0)
        self.assertEqual((processed, skipped), (0, 0))

    def test_failing_conversation_does_not_abort_batch(self):
        class BadClient:
            def chat(self, model, prompt, input_text):
                raise RuntimeError("boom")

        processed, skipped = run_brain(
            load_conversations(root=self.archive),
            client=BadClient(),
            fact_store=self.fact_store,
            event_store=self.event_store,
        )
        self.assertEqual((processed, skipped), (0, 0))
        # failed conversation was NOT marked done -> will retry next run
        self.assertEqual(self.event_store.get_done_conversation_ids(), [])


if __name__ == "__main__":
    unittest.main()
