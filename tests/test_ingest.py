import json
import tempfile
import unittest
from pathlib import Path

from knowledge_pipeline.memory.ingest import load_conversations


def _write_sidecar(root: Path, source: str, name: str, records: list[dict],
                   md_title: str | None = None):
    meta = root / source / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    sidecar = meta / f"{name}.jsonl"
    sidecar.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
    )
    if md_title is not None:
        md = root / source / f"{name}.md"
        md.write_text(
            f'---\ntitle: {json.dumps(md_title)}\nid: "{name}"\nsource: {source}\n---\n\nbody\n',
            encoding="utf-8",
        )
    return sidecar


class TestIngest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hermes_sidecar_with_frontmatter_title(self):
        _write_sidecar(
            self.root, "hermes", "20260101_chat",
            [
                {"i": 0, "session_id": "s-1", "role": "user", "content": "hello", "timestamp": 1767225600.0},
                {"i": 1, "session_id": "s-1", "role": "assistant", "content": "hi", "timestamp": 1767225601.0},
                {"i": 2, "session_id": "s-1", "role": "tool", "content": "{}", "timestamp": 1767225602.0},
            ],
            md_title="My Chat!",
        )
        [conv] = load_conversations(root=self.root)
        self.assertEqual(conv.id, "s-1")
        self.assertEqual(conv.title, "My Chat!")
        self.assertEqual(conv.metadata["source"], "hermes")
        # tool messages are dropped
        self.assertEqual([m.role for m in conv.messages], ["user", "assistant"])
        self.assertEqual(conv.messages[0].id, "s-1#0")
        self.assertIsNotNone(conv.messages[0].timestamp)

    def test_lumo_epoch_seconds_parsed(self):
        _write_sidecar(
            self.root, "lumo", "conv-a",
            [{"i": 0, "session_id": "conv-a", "role": "user", "content": "q", "create_time": 1767225600}],
        )
        [conv] = load_conversations(root=self.root)
        self.assertEqual(conv.messages[0].timestamp.year, 2026)

    def test_cline_content_blocks_joined(self):
        _write_sidecar(
            self.root, "cline", "sess-1",
            [{
                "i": 0, "session_id": "sess-1", "role": "user",
                "content_blocks": [{"type": "text", "text": "part one"}, {"type": "image"}],
                "ts": 1767225600000,  # epoch milliseconds
            }],
        )
        [conv] = load_conversations(root=self.root)
        self.assertEqual(conv.messages[0].content, "part one")
        self.assertIsNotNone(conv.messages[0].timestamp)

    def test_takeout_prompt_response_maps_to_roles(self):
        _write_sidecar(
            self.root, "takeout", "takeout-20260101120000",
            [
                {"i": 0, "session_id": "takeout-20260101120000", "time": "2026-01-01T12:00:00Z",
                 "prompt": "What is X?", "response": "X is Y."},
                {"i": 1, "session_id": "takeout-20260101120000", "time": "2026-01-01T12:01:00Z",
                 "prompt": "Thanks", "response": None},
            ],
        )
        [conv] = load_conversations(root=self.root)
        roles = [(m.role, m.content) for m in conv.messages]
        self.assertEqual(roles, [
            ("user", "What is X?"),
            ("assistant", "X is Y."),
            ("user", "Thanks"),
        ])
        self.assertEqual(conv.messages[0].timestamp.year, 2026)

    def test_corrupt_and_empty_sidecars_skipped(self):
        meta = self.root / "lumo" / "meta"
        meta.mkdir(parents=True)
        (meta / "broken.jsonl").write_text("not json\n", encoding="utf-8")
        (meta / "empty.jsonl").write_text("", encoding="utf-8")
        # all-tool sidecar -> no messages -> skipped
        _write_sidecar(self.root, "hermes", "tools-only",
                       [{"i": 0, "session_id": "t", "role": "tool", "content": "{}"}])

        found = list(load_conversations(root=self.root))
        self.assertEqual(found, [])

    def test_missing_root_yields_nothing(self):
        found = list(load_conversations(root=self.root / "nope"))
        self.assertEqual(found, [])

    def test_title_falls_back_to_sidecar_name(self):
        _write_sidecar(self.root, "lumo", "fallback-name",
                       [{"i": 0, "session_id": "x", "role": "user", "content": "hi"}])
        [conv] = load_conversations(root=self.root)
        self.assertEqual(conv.title, "fallback-name")


if __name__ == "__main__":
    unittest.main()
