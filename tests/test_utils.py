import unittest
import tempfile
import shutil
import json
from pathlib import Path
from knowledge_pipeline.shared import (
    slugify,
    normalize_text,
    extract_code_blocks,
    atomic_write,
    yaml_quote,
)
from knowledge_pipeline.canonical import sidecar_index

class TestUtils(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Hello World!"), "hello-world")
        self.assertEqual(slugify("Hello   World"), "hello-world")
        self.assertEqual(slugify(""), "untitled")
        self.assertEqual(slugify("Special @#$ Characters"), "special-characters")
        self.assertEqual(slugify("This is a very long title that should be truncated eventually"), "this-is-a-very-long-title-that-should-be-truncated-eventuall")

    def test_normalize_text(self):
        self.assertEqual(normalize_text("  Hello  \n\n\n  World  "), "Hello\n\nWorld")
        self.assertEqual(normalize_text(None), "")
        self.assertEqual(normalize_text("No extra newlines"), "No extra newlines")

    def test_extract_code_blocks(self):
        text = "Here is code:\n```python\nprint('hi')\n```\nAnd more:\n```\nplain text\n```"
        cleaned, blocks = extract_code_blocks(text)
        self.assertEqual(cleaned, "Here is code:\n[code block]\nAnd more:\n[code block]")
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]['lang'], 'python')
        self.assertEqual(blocks[0]['content'], "\nprint('hi')\n")
        self.assertEqual(blocks[1]['lang'], None)
        self.assertEqual(blocks[1]['content'], "\nplain text\n")

    def test_extract_code_blocks_inline_backticks_in_body(self):
        # A literal ``` inside the code (not at line start) must not close the block.
        text = 'Intro\n```js\nconst s = "```";\nconsole.log(s);\n```\nDone'
        cleaned, blocks = extract_code_blocks(text)
        self.assertEqual(cleaned, "Intro\n[code block]\nDone")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]['lang'], 'js')
        self.assertEqual(blocks[0]['content'], '\nconst s = "```";\nconsole.log(s);\n')

    def test_extract_code_blocks_inline_opening_fence(self):
        text = "Here is code:\n```python\nprint('hi')\n```\nAnd more: ```\nplain text\n```"
        cleaned, blocks = extract_code_blocks(text)
        self.assertEqual(cleaned, "Here is code:\n[code block]\nAnd more: [code block]")
        self.assertEqual(len(blocks), 2)

    def test_extract_code_blocks_unclosed_fence_left_untouched(self):
        text = "Intro\n```python\nnever closed"
        cleaned, blocks = extract_code_blocks(text)
        self.assertEqual(cleaned, text)
        self.assertEqual(blocks, [])

    def test_yaml_quote(self):
        self.assertEqual(yaml_quote("plain title"), '"plain title"')
        self.assertEqual(yaml_quote('has: colon'), '"has: colon"')
        import json as _json
        self.assertEqual(yaml_quote('quote "inside"'), _json.dumps('quote "inside"'))
        self.assertEqual(yaml_quote("multi\nline"), '"multi\\nline"')

    def test_sidecar_index(self):
        import json
        with tempfile.TemporaryDirectory() as tmpdir:
            meta = Path(tmpdir) / "meta"
            meta.mkdir()
            (meta / "20230101_a.jsonl").write_text(json.dumps({"session_id": "s1", "i": 0}) + "\n")
            (meta / "20230102_b.jsonl").write_text(json.dumps({"session_id": "s2"}) + "\n" + json.dumps({"session_id": "s2"}) + "\n")
            (meta / "broken.jsonl").write_text("not json\n")
            index = sidecar_index(meta)
            self.assertEqual(index, {"s1": "20230101_a", "s2": "20230102_b"})

    def test_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test.txt"
            content = "Hello Atomic World"
            atomic_write(path, content)
            self.assertEqual(path.read_text(), content)
            self.assertFalse((path.with_suffix(".txt.tmp")).exists())

if __name__ == "__main__":
    unittest.main()
