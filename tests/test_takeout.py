import unittest
import tempfile
import shutil
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta
from knowledge_pipeline.sources.takeout import TakeoutExporter, extract_prompt_response

class TestTakeoutExporter(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.input_path = Path(self.tmp_dir.name) / "MyActivity.json"
        self.output_dir = Path(self.tmp_dir.name) / "output"
        self.exporter = TakeoutExporter(self.input_path, self.output_dir)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def create_takeout_file(self, turns):
        # turns: list of (timestamp_iso, html_text)
        data = []
        for ts, html in turns:
            data.append({
                "header": "AI Mode",
                "time": ts,
                "safeHtmlItem": [{"html": html}]
            })
        # Wrap in array
        with open(self.input_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_group_sessions(self):
        # 2 turns close together, 1 far away
        t1 = datetime(2023, 1, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2023, 1, 1, 10, 10, tzinfo=timezone.utc)
        t3 = datetime(2023, 1, 1, 11, 0, tzinfo=timezone.utc)
        usable = [(t1, "html1", {}), (t2, "html2", {}), (t3, "html3", {})]
        
        sessions = self.exporter._group_sessions(usable)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(len(sessions[0]), 2)
        self.assertEqual(len(sessions[1]), 1)

    def test_session_id_stability(self):
        t1 = datetime(2023, 1, 1, 10, 0, tzinfo=timezone.utc)
        session = [(t1, "html1", {})]
        sid1 = self.exporter._session_id(session)
        
        # Add turn to same session
        t2 = datetime(2023, 1, 1, 10, 5, tzinfo=timezone.utc)
        session.append((t2, "html2", {}))
        sid2 = self.exporter._session_id(session)
        
        self.assertEqual(sid1, sid2)

    def test_extract_prompt_response(self):
        html = "Your prompt: Hello AI! Search's response: Hi there!"
        prompt, resp = extract_prompt_response(html)
        self.assertEqual(prompt, "Hello AI!")
        self.assertEqual(resp, "Hi there!")

        html_only_resp = "Search's response: Just a response"
        prompt, resp = extract_prompt_response(html_only_resp)
        self.assertIsNone(prompt)
        self.assertEqual(resp, "Just a response")

    def test_extract_prompt_response_prompt_only(self):
        prompt, resp = extract_prompt_response("Your prompt: Only a question?")
        self.assertEqual(prompt, "Only a question?")
        self.assertIsNone(resp)

    def test_extract_prompt_response_no_markers(self):
        prompt, resp = extract_prompt_response("Just some raw text")
        self.assertIsNone(prompt)
        self.assertEqual(resp, "Just some raw text")

    def test_extract_prompt_response_unicode_escapes_and_br(self):
        # Takeout stores literal \uXXXX escapes and <br> tags in the HTML payload.
        html = r"Your prompt: line one \u003cbr\u003eline two Search's response: ok"
        prompt, resp = extract_prompt_response(html)
        self.assertEqual(prompt, "line one\nline two")
        self.assertEqual(resp, "ok")

    def test_group_sessions_gap_boundary(self):
        t1 = datetime(2023, 1, 1, 10, 0, tzinfo=timezone.utc)
        t2 = t1 + timedelta(minutes=15)               # exactly at the gap -> same session
        t3 = t2 + timedelta(minutes=15, seconds=1)    # just past the gap -> new session
        usable = [(t1, "h1", {}), (t2, "h2", {}), (t3, "h3", {})]

        sessions = self.exporter._group_sessions(usable)
        self.assertEqual([len(s) for s in sessions], [2, 1])

    def test_no_duplicate_files_when_session_grows(self):
        turns = [
            ("2023-01-01T10:00:00Z", "Your prompt: Hi! Search's response: Hello!"),
        ]
        self.create_takeout_file(turns)
        self.exporter.run(full_mode=False)
        self.assertEqual(len(list(self.output_dir.glob("*.md"))), 1)

        turns.append(("2023-01-01T10:05:00Z", "Your prompt: Again? Search's response: Yes!"))
        self.create_takeout_file(turns)
        self.exporter.run(full_mode=False)
        self.assertEqual(len(list(self.output_dir.glob("*.md"))), 1)
        self.assertEqual(len(list((self.output_dir / "meta").glob("*.jsonl"))), 1)

    def test_incremental_growth(self):
        # 1. Initial run
        turns = [
            ("2023-01-01T10:00:00Z", "Your prompt: Hi! Search's response: Hello!"),
        ]
        self.create_takeout_file(turns)
        processed, skipped = self.exporter.run(full_mode=False)
        self.assertEqual(processed, 1)
        
        # Find the created file
        md_file = list(self.output_dir.glob("*.md"))[0]
        first_content = md_file.read_text()
        
        # 2. Add a turn to the same session
        turns.append(("2023-01-01T10:05:00Z", "Your prompt: How are you? Search's response: I am good!"))
        self.create_takeout_file(turns)
        
        # Run incrementally
        processed, skipped = self.exporter.run(full_mode=False)
        
        # Should process 1 (because it grew), not skip it
        self.assertEqual(processed, 1)
        self.assertEqual(skipped, 0)
        
        # Verify content changed
        new_content = md_file.read_text()
        self.assertNotEqual(first_content, new_content)
        self.assertIn("How are you?", new_content)

if __name__ == "__main__":
    unittest.main()
