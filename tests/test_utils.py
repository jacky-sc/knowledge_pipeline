import unittest
import tempfile
import shutil
import json
from pathlib import Path
from src.utils import slugify, normalize_text, extract_code_blocks, atomic_write

class TestUtils(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Hello World!"), "hello-world")
        self.assertEqual(slugify("Hello   World"), "hello-world")
        self.assertEqual(slugify(""), "untitled")
        self.assertEqual(slugify("Special @#$ Characters"), "special-characters")
        self.assertEqual(slugify("This is a very long title that should be truncated eventually"), "this-is-a-very-long-title-that-should-be-truncated-eventu")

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

    def test_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test.txt"
            content = "Hello Atomic World"
            atomic_write(path, content)
            self.assertEqual(path.read_text(), content)
            self.assertFalse((path.with_suffix(".txt.tmp")).exists())

if __name__ == "__main__":
    unittest.main()
