import json
import re
import html
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional
from utils import slugify, normalize_text, atomic_write, collect_existing_session_ids, unique_basename

def extract_prompt_response(html_text: str) -> tuple[Optional[str], Optional[str]]:
    conv = HtmlConverter()
    plain = conv.convert(html_text)
    response_marker = "Search's response:"
    prompt_marker = "Your prompt:"
    prompt = None
    response = None
    if prompt_marker in plain:
        parts = plain.split(prompt_marker, 1)
        after_prompt = parts[1]
        if response_marker in after_prompt:
            prompt_part, response_part = after_prompt.split(response_marker, 1)
            prompt = prompt_part.strip()
            response = response_part.strip()
        else:
            prompt = after_prompt.strip()
    elif response_marker in plain:
        response = plain.split(response_marker, 1)[1].strip()
    else:
        response = plain.strip()
    return prompt, response

class HtmlConverter:
    """Minimal HTML-to-Markdown converter for Google Takeout safeHtmlItem."""
    def convert(self, html_text: str) -> str:
        text = html_text
        text = re.sub(r"\\u003c/?strong\\u003e", "", text)
        text = re.sub(r"\\u003c/?em\\u003e", "", text)
        text = re.sub(r"\\u003cbr\\s*/?\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(r"\\u003c/?p\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(r"\\u003chr\\s*/?\\u003e", "\\n---\\n", text, flags=re.IGNORECASE)
        for i in range(6, 0, -1):
            text = re.sub(
                rf"\\u003ch{i}\\b[^\\u003e]*\\u003e(.*?)\\u003c/h{i}\\u003e",
                lambda m, level=i: f"{'#' * level} {self._strip_tags(m.group(1))}\\n",
                text,
                flags=re.DOTALL | re.IGNORECASE,
            )
        text = re.sub(r"\\u003cul\\b[^\\u003e]*\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(r"\\u003c/ul\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(r"\\u003col\\b[^\\u003e]*\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(r"\\u003c/ol\\u003e", "\\n", text, flags=re.IGNORECASE)
        text = re.sub(
            r"\\u003cli\\b[^\\u003e]*\\u003e(.*?)\\u003c/li\\u003e",
            lambda m: f"- {self._strip_tags(m.group(1)).strip()}\\n",
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )
        text = self._strip_tags(text)
        text = html.unescape(text)
        return text

    @staticmethod
    def _strip_tags(text: str) -> str:
        return re.sub(r"\\u003c[^\\u003e]+\\u003e", "", text)

class TakeoutExporter:
    def __init__(self, input_path: Path, output_dir: Path, gap_minutes: float = 15.0):
        self.input_path = Path(input_path)
        self.output_dir = Path(output_dir)
        self.meta_dir = self.output_dir / "meta"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        self.gap = timedelta(minutes=gap_minutes)


    def run(self, full_mode: bool = False) -> tuple[int, int]:
        usable = []
        decoder = json.JSONDecoder()
        with open(self.input_path, "r", encoding="utf-8") as f:
            for ch in iter(lambda: f.read(1), ""):
                if ch.isspace():
                    continue
                if ch == "[":
                    break
                raise ValueError("Takeout file does not start with JSON array")
            buffer = ""
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                buffer += chunk
                while True:
                    try:
                        obj, idx = decoder.raw_decode(buffer)
                    except json.JSONDecodeError:
                        break
                    if obj.get("header") == "AI Mode":
                        html_items = obj.get("safeHtmlItem")
                        if html_items:
                            html_text = html_items[0].get("html") if isinstance(html_items, list) else html_items.get("html")
                            if html_text:
                                ts = self._parse_time(obj.get("time"))
                                if ts:
                                    usable.append((ts, html_text, obj))
                    buffer = buffer[idx:].lstrip(", ")
                    if buffer.startswith("]"):
                        break
        usable.sort(key=lambda x: x[0])
        sessions = self._group_sessions(usable)
        existing_ids = set()
        if not full_mode:
            existing_ids = collect_existing_session_ids(self.meta_dir)
        processed = 0
        skipped = 0
        for session in sessions:
            session_id = self._session_id(session)
            
            if not full_mode and session_id in existing_ids:
                title = self._derive_title(session)
                date_prefix = session[0][0].strftime('%Y%m%d')
                slug = slugify(title)
                basename = unique_basename(self.output_dir, date_prefix, slug)
                jsonl_path = self.meta_dir / f"{basename}.jsonl"
                try:
                    with open(jsonl_path, "r", encoding="utf-8") as f:
                        existing_count = sum(1 for _ in f)
                    if len(session) <= existing_count:
                        skipped += 1
                        continue
                except Exception:
                    pass 
            
            title = self._derive_title(session)
            date_prefix = session[0][0].strftime("%Y%m%d")
            slug = slugify(title)
            basename = unique_basename(self.output_dir, date_prefix, slug)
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


    def run(self, full_mode: bool = False) -> tuple[int, int]:
        usable = []
        decoder = json.JSONDecoder()
        with open(self.input_path, "r", encoding="utf-8") as f:
            for ch in iter(lambda: f.read(1), ""):
                if ch.isspace():
                    continue
                if ch == "[":
                    break
                raise ValueError("Takeout file does not start with JSON array")
            buffer = ""
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                buffer += chunk
                while True:
                    try:
                        obj, idx = decoder.raw_decode(buffer)
                    except json.JSONDecodeError:
                        break
                    if obj.get("header") == "AI Mode":
                        html_items = obj.get("safeHtmlItem")
                        if html_items:
                            html_text = html_items[0].get("html") if isinstance(html_items, list) else html_items.get("html")
                            if html_text:
                                ts = self._parse_time(obj.get("time"))
                                if ts:
                                    usable.append((ts, html_text, obj))
                    buffer = buffer[idx:].lstrip(", ")
                    if buffer.startswith("]"):
                        break
        usable.sort(key=lambda x: x[0])
        sessions = self._group_sessions(usable)
        existing_ids = set()
        if not full_mode:
            existing_ids = collect_existing_session_ids(self.meta_dir)
        processed = 0

    def _group_sessions(self, usable: list) -> list[list]:
        if not usable:
            return []
        sessions = [[usable[0]]]
        for item in usable[1:]:
            last_ts = sessions[-1][-1][0]
            if item[0] - last_ts <= self.gap:
                sessions[-1].append(item)
            else:
                sessions.append([item])
        return sessions

    def _build_markdown(self, session: list, title: str, parsed_turns: list) -> list[str]:
        start_ts = session[0][0]
        end_ts = session[-1][0]
        total_messages = 0
        for ts, prompt, response, raw in parsed_turns:
            if prompt: total_messages += 1
            if response: total_messages += 1

        lines = [
            "---",
            f"title: {title[:60]}",
            f"id: {self._session_id(session)}",
            "source: takeout-ai-mode",
            f"created: {start_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"ended: {end_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"messages: {total_messages}",
            "---",
            "",
        ]
        for ts, prompt, response, raw in parsed_turns:
            ts_iso = ts.strftime("%Y-%m-%dT%H:%MZ")
            if prompt:
                prompt_clean = normalize_text(prompt)
                if prompt_clean:
                    lines.extend([f"## user · {ts_iso}", "", prompt_clean, ""])
            if response:
                response_clean = normalize_text(response)
                if response_clean:
                    lines.extend([f"## assistant · {ts_iso}", "", response_clean, ""])
        return lines

    def _write_jsonl(self, path: Path, session_id: str, parsed_turns: list) -> None:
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

    def _session_id(self, session: list) -> str:
        start_ts = session[0][0]
        return f"takeout-{start_ts.strftime('%Y%m%d%H%M%S')}"

    def _derive_title(self, session: list) -> str:
        for ts, html_text, raw in session:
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

def main():
    import argparse
    import config
    parser = argparse.ArgumentParser(description="Google Takeout AI Mode -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--gap", type=float, default=config.TAKEOUT["gap_minutes"], help="Minutes between AI Mode turns to consider them the same session")
    parser.add_argument("--in", dest="input_path", type=Path, default=config.TAKEOUT["in_path"], help="Path to Takeout MyActivity.json")
    parser.add_argument("--out", type=Path, default=config.TAKEOUT["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = TakeoutExporter(args.input_path, args.out, gap_minutes=args.gap)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()

        skipped = 0
        for session in sessions:
            session_id = self._session_id(session)
            
            if not full_mode and session_id in existing_ids:
                title = self._derive_title(session)
                date_prefix = session[0][0].strftime('%Y%m%d')
                slug = slugify(title)
                basename = unique_basename(self.output_dir, date_prefix, slug)
                jsonl_path = self.meta_dir / f"{basename}.jsonl"
                try:
                    with open(jsonl_path, "r", encoding="utf-8") as f:
                        existing_count = sum(1 for _ in f)
                    if len(session) <= existing_count:
                        skipped += 1
                        continue
                except Exception:
                    pass 
            
            title = self._derive_title(session)
            date_prefix = session[0][0].strftime("%Y%m%d")
            slug = slugify(title)
            basename = unique_basename(self.output_dir, date_prefix, slug)
            md_path = self.output_dir / f"{basename}.md"
            jsonl_path = self.meta_dir / f"{basename}.jsonl"
            
            parsed_turns = []
            for ts, html_text, raw in session:
                prompt, response = extract_prompt_response(html_text)
                parsed_turns.append((ts, prompt, response, raw))
            
            md_lines = self._build_markdown(session, title, parsed_turns)
            atomic_write(md_path, "\\n".join(md_lines))
            self._write_jsonl(jsonl_path, session_id, parsed_turns)
            processed += 1
        return processed, skipped


    def run(self, full_mode: bool = False) -> tuple[int, int]:
        usable = []
        decoder = json.JSONDecoder()
        with open(self.input_path, "r", encoding="utf-8") as f:
            for ch in iter(lambda: f.read(1), ""):
                if ch.isspace():
                    continue
                if ch == "[":
                    break
                raise ValueError("Takeout file does not start with JSON array")
            buffer = ""
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                buffer += chunk
                while True:
                    try:
                        obj, idx = decoder.raw_decode(buffer)
                    except json.JSONDecodeError:
                        break
                    if obj.get("header") == "AI Mode":
                        html_items = obj.get("safeHtmlItem")
                        if html_items:
                            html_text = html_items[0].get("html") if isinstance(html_items, list) else html_items.get("html")
                            if html_text:
                                ts = self._parse_time(obj.get("time"))
                                if ts:
                                    usable.append((ts, html_text, obj))
                    buffer = buffer[idx:].lstrip(", ")
                    if buffer.startswith("]"):
                        break
        usable.sort(key=lambda x: x[0])
        sessions = self._group_sessions(usable)
        existing_ids = set()
        if not full_mode:
            existing_ids = collect_existing_session_ids(self.meta_dir)
        processed = 0

    def _group_sessions(self, usable: list) -> list[list]:
        if not usable:
            return []
        sessions = [[usable[0]]]
        for item in usable[1:]:
            last_ts = sessions[-1][-1][0]
            if item[0] - last_ts <= self.gap:
                sessions[-1].append(item)
            else:
                sessions.append([item])
        return sessions

    def _build_markdown(self, session: list, title: str, parsed_turns: list) -> list[str]:
        start_ts = session[0][0]
        end_ts = session[-1][0]
        total_messages = 0
        for ts, prompt, response, raw in parsed_turns:
            if prompt: total_messages += 1
            if response: total_messages += 1

        lines = [
            "---",
            f"title: {title[:60]}",
            f"id: {self._session_id(session)}",
            "source: takeout-ai-mode",
            f"created: {start_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"ended: {end_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"messages: {total_messages}",
            "---",
            "",
        ]
        for ts, prompt, response, raw in parsed_turns:
            ts_iso = ts.strftime("%Y-%m-%dT%H:%MZ")
            if prompt:
                prompt_clean = normalize_text(prompt)
                if prompt_clean:
                    lines.extend([f"## user · {ts_iso}", "", prompt_clean, ""])
            if response:
                response_clean = normalize_text(response)
                if response_clean:
                    lines.extend([f"## assistant · {ts_iso}", "", response_clean, ""])
        return lines

    def _write_jsonl(self, path: Path, session_id: str, parsed_turns: list) -> None:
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
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\\n")

    def _session_id(self, session: list) -> str:
        start_ts = session[0][0]
        return f"takeout-{start_ts.strftime('%Y%m%d%H%M%S')}"

    def _derive_title(self, session: list) -> str:
        for ts, html_text, raw in session:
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

def main():
    import argparse
    import config
    parser = argparse.ArgumentParser(description="Google Takeout AI Mode -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--gap", type=float, default=config.TAKEOUT["gap_minutes"], help="Minutes between AI Mode turns to consider them the same session")
    parser.add_argument("--in", dest="input_path", type=Path, default=config.TAKEOUT["in_path"], help="Path to Takeout MyActivity.json")
    parser.add_argument("--out", type=Path, default=config.TAKEOUT["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = TakeoutExporter(args.input_path, args.out, gap_minutes=args.gap)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()

        skipped = 0
        for session in sessions:
            session_id = self._session_id(session)
            
            # Incremental Logic: If session exists, check if it has grown.
            if not full_mode and session_id in existing_ids:
                title = self._derive_title(session)
                date_prefix = session[0][0].strftime('%Y%m%d')
                slug = slugify(title)
                basename = unique_basename(self.output_dir, date_prefix, slug)
                jsonl_path = self.meta_dir / f"{basename}.jsonl"
                try:
                    with open(jsonl_path, "r", encoding="utf-8") as f:
                        existing_count = sum(1 for _ in f)
                    if len(session) <= existing_count:
                        skipped += 1
                        continue
                except Exception:
                    pass 
            
            title = self._derive_title(session)
            date_prefix = session[0][0].strftime("%Y%m%d")
            slug = slugify(title)

    def _group_sessions(self, usable: list) -> list[list]:
        if not usable:
            return []
        sessions = [[usable[0]]]
        for item in usable[1:]:
            last_ts = sessions[-1][-1][0]
            if item[0] - last_ts <= self.gap:
                sessions[-1].append(item)
            else:
                sessions.append([item])
        return sessions

    def _build_markdown(self, session: list, title: str, parsed_turns: list) -> list[str]:
        start_ts = session[0][0]
        end_ts = session[-1][0]
        total_messages = 0
        for ts, prompt, response, raw in parsed_turns:
            if prompt: total_messages += 1
            if response: total_messages += 1

        lines = [
            "---",
            f"title: {title[:60]}",
            f"id: {self._session_id(session)}",
            "source: takeout-ai-mode",
            f"created: {start_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"ended: {end_ts.strftime('%Y-%m-%dT%H:%MZ')}",
            f"messages: {total_messages}",
            "---",
            "",
        ]
        for ts, prompt, response, raw in parsed_turns:
            ts_iso = ts.strftime("%Y-%m-%dT%H:%MZ")
            if prompt:
                prompt_clean = normalize_text(prompt)
                if prompt_clean:
                    lines.extend([f"## user · {ts_iso}", "", prompt_clean, ""])
            if response:
                response_clean = normalize_text(response)
                if response_clean:
                    lines.extend([f"## assistant · {ts_iso}", "", response_clean, ""])
        return lines

    def _write_jsonl(self, path: Path, session_id: str, parsed_turns: list) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for i, (ts, prompt, response, raw_record) in enumerate(parsed_turns):
                record = {
                    "i": i,
                    "session_id": session_id,
                    "time": ts.isoformat(),
                    "prompt": prompt,
                    "response": response,

    def _session_id(self, session: list) -> str:
        start_ts = session[0][0]
        return f"takeout-{start_ts.strftime('%Y%m%d%H%M%S')}"

    def _derive_title(self, session: list) -> str:
        for ts, html_text, raw in session:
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
        # Defensive rejection of implausible timestamps (corrupted data)
        if dt.year > 2030:
            return None
        return dt

def main():
    import argparse
    import config
    parser = argparse.ArgumentParser(description="Google Takeout AI Mode -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--gap", type=float, default=config.TAKEOUT["gap_minutes"], help="Minutes between AI Mode turns to consider them the same session")
    parser.add_argument("--in", dest="input_path", type=Path, default=config.TAKEOUT["in_path"], help="Path to Takeout MyActivity.json")
    parser.add_argument("--out", type=Path, default=config.TAKEOUT["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = TakeoutExporter(args.input_path, args.out, gap_minutes=args.gap)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()

                    "raw": raw_record,
                }
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\\n")

            basename = unique_basename(self.output_dir, date_prefix, slug)
            md_path = self.output_dir / f"{basename}.md"
            jsonl_path = self.meta_dir / f"{basename}.jsonl"
            
            # Compute prompt/response pairs once per turn
            parsed_turns = []
            for ts, html_text, raw in session:
                prompt, response = extract_prompt_response(html_text)
                parsed_turns.append((ts, prompt, response, raw))
            
            md_lines = self._build_markdown(session, title, parsed_turns)
            atomic_write(md_path, "\\n".join(md_lines))
            self._write_jsonl(jsonl_path, session_id, parsed_turns)
            processed += 1
        return processed, skipped
