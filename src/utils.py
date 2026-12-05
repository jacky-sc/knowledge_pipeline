import re
import json
from pathlib import Path
from typing import Optional

def slugify(text: str) -> str:
    """Create a safe filename slug from the first user message."""
    if not text:
        return "untitled"
    text = re.sub(r"[^a-zA-Z0-9\s-]", "", text)
    text = text[:60].strip()
    return re.sub(r"\s+", "-", text).lower()

def normalize_text(text: Optional[str]) -> str:
    """Clean up whitespace and normalize the text for the .md file."""
    if not text:
        return ""
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()

def extract_code_blocks(text: str) -> tuple[str, list[dict]]:
    """Extract fenced code blocks from text. Returns cleaned text and block metadata."""
    blocks = []

    def replacer(match):
        info = match.group(1).strip()
        body = match.group(2)
        lang = info.split()[0] if info else None
        blocks.append({"lang": lang, "content": body})
        return "[code block]"

    cleaned = re.sub(r"```(.*?)\n(.*?)```", replacer, text, flags=re.DOTALL)
    return cleaned, blocks

def atomic_write(path: Path, content: str) -> None:
    """Write to a temp file and rename to ensure atomic output."""
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(content, encoding="utf-8")
    temp_path.replace(path)

def collect_existing_session_ids(meta_dir: Path) -> set[str]:
    """Scan existing meta/*.jsonl files to find already-archived session IDs."""
    ids = set()
    if not meta_dir.exists():
        return ids
    for path in meta_dir.glob("*.jsonl"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                first_line = f.readline()
            record = json.loads(first_line)
            ids.add(record.get("session_id"))
        except Exception:
            continue
    return ids

def unique_basename(output_dir: Path, date_prefix: str, slug: str) -> str:
    """Create a unique filename to prevent collisions."""
    basename = f"{date_prefix}_{slug}"
    if not (output_dir / f"{basename}.md").exists():
        return basename
    counter = 1
    while (output_dir / f"{basename}_{counter}.md").exists():
        counter += 1
    return f"{basename}_{counter}"
