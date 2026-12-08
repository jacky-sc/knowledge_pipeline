import sys
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from ..canonical import sidecar_index, unique_basename
from ..shared import (
    slugify,
    normalize_text,
    extract_code_blocks,
    atomic_write,
    yaml_quote,
)

def parse_ts(ts: int | str | None) -> Optional[float]:
    """Parse timestamps in ms or ISO format."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return float(ts) / 1000.0 if ts > 1e10 else float(ts)
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except Exception:
            return None
    return None

class ClineExporter:
    def __init__(self, input_dir: Path, output_dir: Path):
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.meta_dir = self.output_dir / "meta"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)

    def run(self, full_mode: bool = False) -> tuple[int, int]:
        sidecars = sidecar_index(self.meta_dir)
        processed = 0
        skipped = 0
        failed = 0
        for meta_path in sorted(self.input_dir.rglob("*.json")):
            if meta_path.name.endswith(".messages.json"):
                continue
            session_id = meta_path.stem
            messages_path = meta_path.with_suffix(".messages.json")
            if not messages_path.exists():
                continue
            existing = sidecars.get(session_id)
            if not full_mode and existing:
                skipped += 1
                continue
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                with open(messages_path, "r", encoding="utf-8") as f:
                    msg_data = json.load(f)
                messages = msg_data.get("messages", [])
                if not messages:
                    continue
                title = self._derive_title(meta, messages)
                date_prefix = self._derive_date(meta, messages)
                slug = slugify(title)
                basename = existing or unique_basename(self.output_dir, date_prefix, slug)
                md_path = self.output_dir / f"{basename}.md"
                jsonl_path = self.meta_dir / f"{basename}.jsonl"
                md_lines = self._build_markdown(meta, title, messages, session_id)
                atomic_write(md_path, "\n".join(md_lines))
                self._write_jsonl(jsonl_path, session_id, messages)
                processed += 1
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
                print(f"warning: skipping {meta_path}: {e!r}", file=sys.stderr)
                failed += 1
                continue
        if failed:
            print(f"warning: {failed} session(s) skipped due to errors", file=sys.stderr)
        return processed, skipped

    def _build_markdown(self, meta: dict, title: str, messages: list[dict], session_id: str) -> list[str]:
        started_at = parse_ts(meta.get("started_at"))
        ended_at = parse_ts(meta.get("ended_at"))
        lines = [
            "---",
            f"title: {yaml_quote(title[:60])}",
            f"id: {yaml_quote(str(meta.get('session_id') or session_id))}",
            "source: cline",
            f"created: {self._ts_iso(started_at) if started_at else 'null'}",
            f"ended: {self._ts_iso(ended_at) if ended_at else 'null'}",
            f"messages: {len(messages)}",
            "---",
            "",
        ]
        for msg in messages:
            role = msg.get("role", "unknown")
            ts = parse_ts(msg.get("ts"))
            ts_iso = self._ts_iso(ts) if ts else "unknown"
            text_blocks = []
            for block in msg.get("content", []) if isinstance(msg.get("content"), list) else []:
                if block.get("type") == "text":
                    text_blocks.append(block.get("text", ""))
            content = "\n".join(text_blocks)
            clean_content, _ = extract_code_blocks(content)
            clean_content = normalize_text(clean_content)
            if not clean_content:
                continue
            lines.extend([
                f"## {role} · {ts_iso}",
                "",
                clean_content,
                "",
            ])
        return lines

    def _write_jsonl(self, path: Path, session_id: str, messages: list[dict]) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for i, msg in enumerate(messages):
                content = msg.get("content", [])
                text = "\n".join(b.get("text", "") for b in (content if isinstance(content, list) else []) if b.get("type") == "text")
                _, code_blocks = extract_code_blocks(text)
                record = {
                    "i": i,
                    "id": msg.get("id"),
                    "session_id": session_id,
                    "role": msg.get("role"),
                    "content_blocks": content,
                    "code_blocks": code_blocks,
                    "ts": msg.get("ts"),
                    "modelInfo": msg.get("modelInfo"),
                    "metrics": msg.get("metrics"),
                }
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    @staticmethod
    def _ts_iso(ts: float) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    @staticmethod
    def _derive_title(meta: dict, messages: list[dict]) -> str:
        title = meta.get("prompt") or meta.get("metadata", {}).get("title")
        if title:
            return str(title).strip()
        for msg in messages:
            if msg.get("role") == "user":
                text = "\n".join(b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text")
                if text:
                    return text.strip()
        return "untitled"

    @staticmethod
    def _derive_date(meta: dict, messages: list[dict]) -> str:
        ts = parse_ts(meta.get("started_at"))
        if ts:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%d")
        if messages:
            ts = parse_ts(messages[0].get("ts"))
            if ts:
                return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%d")
        return "unknown"

def main():
    import argparse
    from .. import config
    parser = argparse.ArgumentParser(description="Cline -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--in", dest="input_dir", type=Path, default=config.CLINE["in_dir"], help="Directory containing Cline session folders")
    parser.add_argument("--out", type=Path, default=config.CLINE["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = ClineExporter(args.input_dir, args.out)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()
