import json
from pathlib import Path
from typing import Iterator

def _iter_sidecars(meta_dir: Path) -> Iterator[tuple[dict, Path]]:
    if not meta_dir.exists():
        return
    for path in meta_dir.glob("*.jsonl"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                record = json.loads(f.readline())
        except Exception:
            continue
        if isinstance(record, dict):
            yield record, path

def sidecar_index(meta_dir: Path) -> dict[str, str]:
    """Map session_id -> sidecar basename (without .jsonl) for every archived session.

    Single pass over the meta directory; used both for skip decisions and
    to keep re-runs idempotent (an existing session is rewritten under its
    original filename instead of creating a '_1' duplicate).
    """
    index: dict[str, str] = {}
    for record, path in _iter_sidecars(meta_dir):
        sid = record.get("session_id")
        if sid is not None:
            index.setdefault(str(sid), path.stem)
    return index

def unique_basename(output_dir: Path, date_prefix: str, slug: str) -> str:
    """Create a unique filename to prevent collisions."""
    basename = f"{date_prefix}_{slug}"
    if not (output_dir / f"{basename}.md").exists():
        return basename
    counter = 1
    while (output_dir / f"{basename}_{counter}.md").exists():
        counter += 1
    return f"{basename}_{counter}"
