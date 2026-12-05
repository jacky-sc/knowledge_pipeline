from pathlib import Path

HOME = Path.home()
DATA_ROOT = HOME / "Data" / "chats"
RAW_ROOT = DATA_ROOT / "raw"
CANONICAL_ROOT = DATA_ROOT / "canonical"

HERMES = {
    "db_path": HOME / ".hermes" / "state.db",
    "out_dir": CANONICAL_ROOT / "hermes",
}

LUMO = {
    "in_dir": RAW_ROOT / "lumo",
    "out_dir": CANONICAL_ROOT / "lumo",
}

CLINE = {
    "in_dir": RAW_ROOT / "cline",
    "out_dir": CANONICAL_ROOT / "cline",
}

def get_newest_takeout_file() -> Path:
    takeout_dir = RAW_ROOT / "takeout"
    if not takeout_dir.exists():
        return takeout_dir / "MyActivity.json"
    files = list(takeout_dir.glob("*MyActivity.json"))
    if not files:
        return takeout_dir / "MyActivity.json"
    return max(files, key=lambda p: p.stat().st_mtime)

TAKEOUT = {
    "in_path": get_newest_takeout_file(),
    "out_dir": CANONICAL_ROOT / "takeout",
    "gap_minutes": 15.0,
}