import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path
from ..canonical import sidecar_index, unique_basename
from ..shared import (
    slugify,
    normalize_text,
    extract_code_blocks,
    atomic_write,
    yaml_quote,
)

class HermesExporter:
    def __init__(self, db_path: Path, output_dir: Path):
        self.db_path = Path(db_path)
        self.output_dir = Path(output_dir)
        self.meta_dir = self.output_dir / "meta"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)

    def get_connection(self) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)

    def run(self, full_mode: bool = False) -> tuple[int, int]:
        conn = self.get_connection()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT id, started_at, ended_at FROM sessions ORDER BY started_at ASC")
        sessions = cursor.fetchall()

        sidecars = sidecar_index(self.meta_dir)

        processed = 0
        skipped = 0

        for session in sessions:
            session_id = str(session["id"])
            existing = sidecars.get(session_id)
            if not full_mode and existing:
                skipped += 1
                continue

            started_at = session["started_at"]
            date_prefix = datetime.fromtimestamp(started_at, tz=timezone.utc).strftime("%Y%m%d")

            cursor.execute(
                "SELECT content FROM messages WHERE session_id = ? AND role = 'user' ORDER BY timestamp ASC LIMIT 1",
                (session_id,),
            )
            first_msg = cursor.fetchone()
            title_text = first_msg["content"] if first_msg else "untitled"
            slug = slugify(title_text)

            basename = existing or unique_basename(self.output_dir, date_prefix, slug)
            md_path = self.output_dir / f"{basename}.md"
            jsonl_path = self.meta_dir / f"{basename}.jsonl"

            cursor.execute(
                "SELECT id, session_id, role, content, timestamp, tool_calls FROM messages WHERE session_id = ? ORDER BY timestamp ASC",
                (session_id,),
            )
            messages = cursor.fetchall()

            if not messages:
                continue

            md_lines = self._build_markdown(session, messages)
            atomic_write(md_path, "\n".join(md_lines))
            self._write_jsonl(jsonl_path, messages)
            processed += 1

        conn.close()
        return processed, skipped

    def _build_markdown(self, session: sqlite3.Row, messages: list[sqlite3.Row]) -> list[str]:
        started_at = session["started_at"]
        ended_at = session["ended_at"]
        lines = [
            "---",
            f"title: {yaml_quote(self._derive_title(messages)[:60])}",
            f"id: {yaml_quote(str(session['id']))}",
            "source: hermes",
            f"created: {self._ts_iso(started_at)}",
            f"ended: {self._ts_iso(ended_at) if ended_at else 'null'}",
            f"messages: {len(messages)}",
            "---",
            "",
        ]
        for msg in messages:
            record = dict(msg)
            content = record.get("content") or ""
            role = record["role"]
            if role == "tool":
                continue
            if role == "assistant" and record.get("tool_calls"):
                clean_content, _ = extract_code_blocks(content)
                if not normalize_text(clean_content):
                    continue
            clean_content, _ = extract_code_blocks(content)
            clean_content = normalize_text(clean_content)
            if not clean_content:
                continue
            ts_iso = self._ts_iso(record["timestamp"])
            lines.extend([
                f"## {role} · {ts_iso}",
                "",
                clean_content,
                "",
            ])
        return lines

    def _write_jsonl(self, path: Path, messages: list[sqlite3.Row]) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for i, msg in enumerate(messages):
                record = dict(msg)
                content = record.get("content") or ""
                _, code_blocks = extract_code_blocks(content)
                record["i"] = i
                record["code_blocks"] = code_blocks
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    @staticmethod
    def _ts_iso(ts: float) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    @staticmethod
    def _derive_title(messages: list[sqlite3.Row]) -> str:
        for msg in messages:
            if msg["role"] == "user" and msg["content"]:
                return msg["content"].strip()
        return "untitled"

def main():
    import argparse
    from .. import config
    parser = argparse.ArgumentParser(description="Hermes -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--db", type=Path, default=config.HERMES["db_path"], help="Path to Hermes state.db")
    parser.add_argument("--out", type=Path, default=config.HERMES["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = HermesExporter(args.db, args.out)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()
