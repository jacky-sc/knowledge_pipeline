import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from ..config import CANONICAL_ROOT
from .models import Conversation, Message


def _parse_ts(ts) -> Optional[datetime]:
    """Parse the timestamp flavors used across sidecars (epoch s, epoch ms, ISO)."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        v = float(ts)
        if v > 1e10:  # milliseconds
            v /= 1000.0
        try:
            return datetime.fromtimestamp(v, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _read_title(md_path: Path, fallback: str) -> str:
    """Pull `title:` from the canonical Markdown frontmatter (JSON-quoted scalar)."""
    if not md_path.exists():
        return fallback
    try:
        with open(md_path, "r", encoding="utf-8") as f:
            in_frontmatter = False
            for line in f:
                stripped = line.strip()
                if stripped == "---":
                    if in_frontmatter:
                        break  # closing fence
                    in_frontmatter = True
                    continue
                if not in_frontmatter:
                    continue
                if line.startswith("title: "):
                    raw = line[len("title: "):].strip()
                    try:
                        return str(json.loads(raw))
                    except (json.JSONDecodeError, ValueError):
                        return raw.strip('"')
    except OSError:
        pass
    return fallback


def _record_to_messages(source: str, record: dict, idx: int, sid: str) -> list[Message]:
    mid = f"{sid}#{record.get('i', idx)}"

    if source == "takeout":
        # Takeout sidecars store prompt/response turns, not role/content.
        msgs = []
        ts = _parse_ts(record.get("time"))
        prompt, response = record.get("prompt"), record.get("response")
        if prompt and str(prompt).strip():
            msgs.append(Message(id=f"{mid}u", role="user", content=str(prompt), timestamp=ts))
        if response and str(response).strip():
            msgs.append(Message(id=f"{mid}a", role="assistant", content=str(response), timestamp=ts))
        return msgs

    role = record.get("role") or "user"
    if role == "tool":
        return []

    if source == "cline":
        blocks = record.get("content_blocks")
        if isinstance(blocks, list):
            content = "\n".join(
                b.get("text", "") for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            )
        else:
            content = str(blocks or "")
        ts = _parse_ts(record.get("ts"))
    else:  # hermes / lumo
        content = str(record.get("content") or "")
        ts = _parse_ts(record.get("timestamp") or record.get("create_time"))

    if not content.strip():
        return []
    return [Message(id=mid, role=role, content=content, timestamp=ts)]


def _load_sidecar(sidecar_path: Path, source: str) -> Optional[Conversation]:
    records = []
    try:
        with open(sidecar_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    records.append(obj)
    except OSError:
        return None
    if not records:
        return None

    sid = str(records[0].get("session_id") or sidecar_path.stem)
    md_path = sidecar_path.parent.parent / f"{sidecar_path.stem}.md"
    title = _read_title(md_path, fallback=sidecar_path.stem)

    messages = []
    for idx, record in enumerate(records):
        messages.extend(_record_to_messages(source, record, idx, sid))
    if not messages:
        return None

    return Conversation(
        id=sid,
        title=title,
        messages=messages,
        metadata={"source": source, "sidecar": sidecar_path.name},
    )


def load_conversations(
    root: Path = CANONICAL_ROOT,
    sources: Optional[set[str]] = None,
) -> Iterator[Conversation]:
    """Yield Conversations from the canonical archive (md + meta/*.jsonl sidecars)."""
    root = Path(root)
    if not root.exists():
        return
    for src_dir in sorted(root.iterdir()):
        if not src_dir.is_dir():
            continue
        if sources and src_dir.name not in sources:
            continue
        meta = src_dir / "meta"
        if not meta.exists():
            continue
        for path in sorted(meta.glob("*.jsonl")):
            conv = _load_sidecar(path, src_dir.name)
            if conv is not None:
                yield conv
