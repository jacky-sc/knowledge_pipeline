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

class LumoExporter:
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
        for path in sorted(self.input_dir.glob("*.json")):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                session_id = data.get("id") or data.get("conversation_id")
                if not session_id:
                    continue
                session_id = str(session_id)
                existing = sidecars.get(session_id)
                if not full_mode and existing:
                    skipped += 1
                    continue
                messages = self._extract_messages(data)
                if not messages:
                    continue
                title = data.get("title") or self._derive_title(messages)
                date_prefix = self._derive_date(data, messages)
                slug = slugify(title)
                basename = existing or unique_basename(self.output_dir, date_prefix, slug)
                md_path = self.output_dir / f"{basename}.md"
                jsonl_path = self.meta_dir / f"{basename}.jsonl"
                md_lines = self._build_markdown(data, title, messages)
                atomic_write(md_path, "\n".join(md_lines))
                self._write_jsonl(jsonl_path, data, messages)
                processed += 1
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
                print(f"warning: skipping {path}: {e!r}", file=sys.stderr)
                failed += 1
                continue
        if failed:
            print(f"warning: {failed} file(s) skipped due to errors", file=sys.stderr)
        return processed, skipped

    def _extract_messages(self, data: dict) -> list[dict]:
        mapping = data.get("mapping", {})
        if not mapping:
            return []
        roots = [n for n in mapping.values() if n.get("parent") is None]
        if not roots:
            return []
        children = {node_id: [] for node_id in mapping}
        for node_id, node in mapping.items():
            parent_id = node.get("parent")
            if parent_id and parent_id in children:
                children[parent_id].append(node_id)
        def pick_child(node_id: str) -> Optional[str]:
            kids = children.get(node_id, [])
            if not kids:
                return None
            for kid in kids:
                if self._is_ancestor(mapping, kid, data.get("current_node"), children):
                    return kid
            return min(kids, key=lambda k: mapping[k].get("message", {}).get("create_time") or 0)
        result = []
        visited = set()
        current = roots[0].get("id", "client-created-root")
        while current and current in mapping and current not in visited:
            visited.add(current)
            node = mapping[current]
            msg = node.get("message")
            if msg:
                result.append(msg)
            current = pick_child(current)
        return result

    @staticmethod
    def _is_ancestor(mapping: dict, node_id: str, target_id: Optional[str], children: dict) -> bool:
        if not target_id:
            return False
        visited = set()
        stack = [node_id]
        while stack:
            current = stack.pop()
            if current == target_id:
                return True
            if current in visited:
                continue
            visited.add(current)
            stack.extend(children.get(current, []))
        return False

    def _build_markdown(self, data: dict, title: str, messages: list[dict]) -> list[str]:
        create_time = data.get("create_time")
        update_time = data.get("update_time")
        session_id = data.get("id") or data.get("conversation_id")
        lines = [
            "---",
            f"title: {yaml_quote(title[:60])}",
            f"id: {yaml_quote(str(session_id))}",
            "source: lumo",
            f"created: {self._ts_iso(create_time) if create_time else 'null'}",
            f"ended: {self._ts_iso(update_time) if update_time else 'null'}",
            f"messages: {len(messages)}",
            "---",
            "",
        ]
        for msg in messages:
            content_parts = msg.get("content", {}).get("parts", [])
            content = "\n".join(str(p) for p in content_parts) if content_parts else ""
            clean_content, _ = extract_code_blocks(content)
            clean_content = normalize_text(clean_content)
            if not clean_content:
                continue
            role = msg.get("author", {}).get("role", "unknown")
            ts = msg.get("create_time")
            ts_iso = self._ts_iso(ts) if ts else "unknown"
            lines.extend([
                f"## {role} · {ts_iso}",
                "",
                clean_content,
                "",
            ])
        return lines

    def _write_jsonl(self, path: Path, data: dict, messages: list[dict]) -> None:
        session_id = data.get("id") or data.get("conversation_id")
        with open(path, "w", encoding="utf-8") as f:
            for i, msg in enumerate(messages):
                content_parts = msg.get("content", {}).get("parts", [])
                content = "\n".join(str(p) for p in content_parts) if content_parts else ""
                _, code_blocks = extract_code_blocks(content)
                record = {
                    "i": i,
                    "id": msg.get("id"),
                    "session_id": session_id,
                    "role": msg.get("author", {}).get("role"),
                    "content": content,
                    "code_blocks": code_blocks,
                    "create_time": msg.get("create_time"),
                    "metadata": msg.get("metadata", {}),
                }
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    @staticmethod
    def _ts_iso(ts: float) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    @staticmethod
    def _derive_title(messages: list[dict]) -> str:
        for msg in messages:
            if msg.get("author", {}).get("role") == "user":
                parts = msg.get("content", {}).get("parts", [])
                if parts:
                    return str(parts[0]).strip()
        return "untitled"

    @staticmethod
    def _derive_date(data: dict, messages: list[dict]) -> str:
        ts = data.get("create_time")
        if ts:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%d")
        for msg in messages:
            ts = msg.get("create_time")
            if ts:
                return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%d")
        return "unknown"

def main():
    import argparse
    from .. import config
    parser = argparse.ArgumentParser(description="Lumo JSON -> canonical archive exporter")
    parser.add_argument("--full", action="store_true", help="Force backfill all sessions")
    parser.add_argument("--in", dest="input_dir", type=Path, default=config.LUMO["in_dir"], help="Directory containing Lumo JSON exports")
    parser.add_argument("--out", type=Path, default=config.LUMO["out_dir"], help="Output directory for canonical files")
    args = parser.parse_args()
    exporter = LumoExporter(args.input_dir, args.out)
    processed, skipped = exporter.run(full_mode=args.full)
    print(f"Done. Processed: {processed}, Skipped: {skipped}")

if __name__ == "__main__":
    main()
