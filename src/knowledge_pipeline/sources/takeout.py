"""Takeout exporter for Google AI-Mode chats.

Expects a JSON array in MyActivity.json. AI-Mode records have
header == "AI Mode" and a `safeHtmlItem` value that contains an
html/text representation of the turn. We strip HTML tags and split
each turn into (prompt, response) to rebuild a conversation.
"""

import json
import re
import html
import html.parser
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple, List

from ..canonical import sidecar_index, unique_basename
from ..shared import (
    slugify,
    normalize_text,
    extract_code_blocks,
    atomic_write,
    yaml_quote,
)


# ---------------------------------------------------------------------------
# HTML stripper — replaces the old regex converter.
# Google Takeout uses escaped \u003c-sequences and literal HTML, so we decode
# first, then walk the DOM with the stdlib parser and collect text.
# ---------------------------------------------------------------------------

class _TextExtractor(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._pending_newline = False

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"br", "p"}:
            self._pending_newline = True

    def handle_endtag(self, tag):
        if tag.lower() in {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")
            self._pending_newline = False

    def handle_data(self, data):
        if self._pending_newline:
            self.parts.append("\n")
            self._pending_newline = False
        self.parts.append(data)


def _html_to_text(html_text: str) -> str:
    # Takeout often escapes angle brackets as \u003c / \u003e.
    text = html_text.encode().decode("unicode_escape")
    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    text = "".join(parser.parts)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return html.unescape(text).strip()


def extract_prompt_response(html_text: str) -> Tuple[Optional[str], Optional[str]]:
    """Parse a single AI-Mode turn into (prompt, response)."""
    plain = _html_to_text(html_text)
    prompt_marker = "Your prompt:"
    response_marker = "Search's response:"

    prompt: Optional[str] = None
    response: Optional[str] = None

    if prompt_marker in plain:
        after_prompt = plain.split(prompt_marker, 1)[1]
        if response_marker in after_prompt:
            p, r = after_prompt.split(response_marker, 1)
            prompt = p.strip() or None
            response = r.strip() or None
        else:
            prompt = after_prompt.strip() or None
    elif response_marker in plain:
        response = plain.split(response_marker, 1)[1].strip() or None
    else:
        response = plain.strip() or None

    return prompt, response


# ---------------------------------------------------------------------------
# Exporter
# ---------------------------------------------------------------------------

class TakeoutExporter:
    def __init__(self, input_path: Path, output_dir: Path, gap_minutes: float = 15.0):
        self.input_path = Path(input_path)
        self.output_dir = Path(output_dir)
        self.meta_dir = self.output_dir / "meta"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        self.gap = timedelta(minutes=gap_minutes)

    def run(self, full_mode: bool = False) -> Tuple[int, int]:
        usable: List[Tuple[datetime, str, dict]] = []
        with open(self.input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for obj in data:
            if obj.get("header") != "AI Mode":
                continue
            html_items = obj.get("safeHtmlItem")
            if not html_items:
                continue
            html_text = html_items[0].get("html") if isinstance(html_items, list) else html_items.get("html")
            if not html_text:
                continue
            ts = self._parse_time(obj.get("time"))
            if ts:
                usable.append((ts, html_text, obj))

        usable.sort(key=lambda x: x[0])
        sessions = self._group_sessions(usable)
        sidecars = sidecar_index(self.meta_dir)

        processed = 0
        skipped = 0
        for session in sessions:
            session_id = self._session_id(session)
            existing = sidecars.get(session_id)
            if not full_mode and existing:
                jsonl_path = self.meta_dir / f"{existing}.jsonl"
                try:
                    with open(jsonl_path, "r", encoding="utf-8") as f:
                        existing_count = sum(1 for _ in f)
                    if len(session) <= existing_count:
                        skipped += 1
                        continue
                except OSError:
                    existing = None

            title = self._derive_title(session)
            date_prefix = session[0][0].strftime("%Y%m%d")
            slug = slugify(title)
            basename = existing or unique_basename(self.output_dir, date_prefix, slug)
            md_path = self.output_dir / f"{basename}.md"
            jsonl_path = self.meta_dir / f"{basename}.jsonl"

            parsed_turns = []
            for ts, html_text, raw in session:
                prompt, response = extract_prompt_response(html_text)
                parsed_turns.append((ts, prompt, response, raw))

            md_lines = self._build_markdown(session, title, parsed_turns)
            atomic_write(md_path, "\n".join(md_lines))
            self._write_jsonl(jsonl_path, session_id, parsed_turns)
            processed += 1

        return processed, skipped

    def _group_sessions(self, usable: List[Tuple[datetime, str, dict]]) -> List[List[Tuple[datetime, str, dict]]]:
        if not usable:
            return []
        sessions: List[List[Tuple[datetime, str, dict]]] = [[usable[0]]]
        for item in usable[1:]:
            last_ts = sessions[-1][-1][0]
            if item[0] - last_ts <= self.gap:
                sessions[-1].append(item)
            else:
                sessions.append([item])
        return sessions

    def _build_markdown(self, session, title, parsed_turns) -> list[str]:
        start_ts = session[0][0]
        end_ts = session[-1][0]
        total_messages = sum((1 if p else 0) + (1 if r else 0) for _, p, r, _ in parsed_turns)
        lines = [
            "---",
            f"title: {yaml_quote(title[:60])}",
            f"id: {yaml_quote(self._session_id(session))}",
            "source: takeout-ai-mode",
            f"created: {start_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"ended: {end_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"messages: {total_messages}",
            "---",
            "",
        ]
        for ts, prompt, response, _ in parsed_turns:
            ts_iso = ts.strftime("%Y-%m-%dT%H:%MZ")
            if prompt:
                p_clean = normalize_text(prompt)
                if p_clean:
                    lines.extend([f"## user · {ts_iso}", "", p_clean, ""])
            if response:
                r_clean = normalize_text(response)
                if r_clean:
                    lines.extend([f"## assistant · {ts_iso}", "", r_clean, ""])
        return lines

    def _write_jsonl(self, path: Path, session_id: str, parsed_turns) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for i, (ts, prompt, response, raw_record) in enumerate(parsed_turns):
                record = {
                    "i": i,
                    "session_id": session_id,
                    "time": ts.isoformat(),
                    "prompt": prompt,
                    "response": response,
                    "raw": raw_record,
                }
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def _session_id(self, session) -> str:
        start_ts = session[0][0]
        return f"takeout-{start_ts.strftime('%Y%m%d%H%M%S')}"

    def _derive_title(self, session) -> str:
        for _, html_text, _ in session:
            prompt, _ = extract_prompt_response(html_text)
            if prompt:
                return prompt.strip()
        return "untitled"

    @staticmethod
    def _parse_time(time_str: str) -> Optional[datetime]:
        if not time_str:
            return None
        try:
            dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        except Exception:
            return None
        if dt.year > 2030:
            return None
        return dt


def main() -> None:  # pragma: no cover – invoked from CLI
    import argparse
    from .. import config

    parser = argparse.ArgumentParser(description="Google Takeout AI Mode -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--gap", type=float, default=config.TAKEOUT["gap_minutes"], help="Minutes between AI Mode turns to consider them the same session")
    parser.add_argument("--in", dest="input_path", type=Path, default=config.TAKEOUT["in_path"], help="Path to Takeout MyActivity.json")
    parser.add_argument("--out", type=Path, default=config.TAKEOUT["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exp = TakeoutExporter(args.input_path, args.out, gap_minutes=args.gap)
    processed, skipped = exp.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")


if __name__ == "__main__":  # pragma: no cover
    main()
