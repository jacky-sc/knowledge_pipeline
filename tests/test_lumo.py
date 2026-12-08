import json
import tempfile
import unittest
from pathlib import Path

from knowledge_pipeline.sources.lumo import LumoExporter


def _msg_node(node_id, parent, role, text, create_time):
    return {
        "id": node_id,
        "parent": parent,
        "message": {
            "id": f"msg_{node_id}",
            "author": {"role": role},
            "content": {"parts": [text]},
            "create_time": create_time,
        },
    }


def _branched_mapping():
    # root has two children: 'a' (older) and 'b' (newer, with its own child 'b2').
    return {
        "root": {"id": "root", "parent": None, "message": None},
        "a": _msg_node("a", "root", "user", "oldest child", 1.0),
        "b": _msg_node("b", "root", "user", "newer child", 2.0),
        "b2": _msg_node("b2", "b", "assistant", "child of newer", 3.0),
    }


class TestLumoTreeTraversal(unittest.TestCase):
    def _exporter(self, tmp):
        return LumoExporter(input_dir=Path(tmp) / "in", output_dir=Path(tmp) / "out")

    def test_current_node_selects_its_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            exporter = self._exporter(tmp)
            data = {"mapping": _branched_mapping(), "current_node": "b2"}
            messages = exporter._extract_messages(data)
            # Must walk root -> b (ancestor of b2) -> b2, NOT the older child 'a'.
            self.assertEqual(
                [m["content"]["parts"][0] for m in messages],
                ["newer child", "child of newer"],
            )

    def test_falls_back_to_oldest_child_without_current_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            exporter = self._exporter(tmp)
            data = {"mapping": _branched_mapping(), "current_node": None}
            messages = exporter._extract_messages(data)
            self.assertEqual(
                [m["content"]["parts"][0] for m in messages],
                ["oldest child"],
            )

    def test_dangling_parent_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            exporter = self._exporter(tmp)
            mapping = {
                "root": {"id": "root", "parent": None, "message": None},
                "a": _msg_node("a", "root", "user", "hello", 1.0),
                # Parent references a node that does not exist in the mapping.
                "orphan": _msg_node("orphan", "missing-node", "user", "lost", 2.0),
            }
            messages = exporter._extract_messages({"mapping": mapping, "current_node": None})
            self.assertEqual([m["content"]["parts"][0] for m in messages], ["hello"])


class TestLumoExporterEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.input_dir = Path(self.tmp_dir.name) / "in"
        self.output_dir = Path(self.tmp_dir.name) / "out"
        self.input_dir.mkdir(parents=True)
        self.exporter = LumoExporter(input_dir=self.input_dir, output_dir=self.output_dir)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _write_conversation(self, filename="conv.json"):
        data = {
            "id": "conv-1",
            "title": "Test Chat",
            "create_time": 1672560000.0,
            "update_time": 1672563600.0,
            "mapping": _branched_mapping(),
            "current_node": "b2",
        }
        (self.input_dir / filename).write_text(json.dumps(data), encoding="utf-8")
        return data

    def test_export_writes_markdown_and_sidecar(self):
        self._write_conversation()
        processed, skipped = self.exporter.run()
        self.assertEqual((processed, skipped), (1, 0))

        md_files = list(self.output_dir.glob("*.md"))
        self.assertEqual(len(md_files), 1)
        content = md_files[0].read_text(encoding="utf-8")
        self.assertIn("source: lumo", content)
        self.assertIn("newer child", content)

        sidecars = list((self.output_dir / "meta").glob("*.jsonl"))
        self.assertEqual(len(sidecars), 1)
        first_line = json.loads(sidecars[0].read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(first_line["session_id"], "conv-1")

    def test_second_run_is_idempotent(self):
        self._write_conversation()
        self.exporter.run()
        processed, skipped = self.exporter.run()
        self.assertEqual((processed, skipped), (0, 1))
        self.assertEqual(len(list(self.output_dir.glob("*.md"))), 1)

    def test_corrupt_file_is_skipped_not_fatal(self):
        self._write_conversation("good.json")
        (self.input_dir / "bad.json").write_text("{ not valid json", encoding="utf-8")

        processed, skipped = self.exporter.run()
        self.assertEqual(processed, 1)
        self.assertEqual(len(list(self.output_dir.glob("*.md"))), 1)


if __name__ == "__main__":
    unittest.main()