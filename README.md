# Knowledge Pipeline: Documentation

A high-performance system for ingesting AI conversations from multiple sources, standardizing them into a canonical archive, and preparing them for distillation into a Second Brain (Obsidian).

## Quick Start

### 1. Run the Full Ingest
To archive all your conversations from all supported sources into the canonical format:

```bash
# From the project root (or any subdirectory, as long as `src/` is on PYTHONPATH)
cd ~/Projects/knowledge_pipeline/src

# Run each source via the unified CLI (`main.py`)
python3 main.py hermes --full
python3 main.py lumo --full
python3 main.py cline --full
python3 main.py takeout --full
```

### 2. Incremental Sync
To run a daily/hourly sync (only processes new chats):
```bash
python3 main.py hermes
python3 main.py lumo
python3 main.py cline
python3 main.py takeout
```

---

## System Architecture

The pipeline follows a Three-Tier Data Model to ensure that raw data is never lost and the "truth" is immutable.

### Tier 1: Raw (The Sources)
- Location: ~/Data/chats/raw/ (and source app folders).
- Rule: Read-only. The pipeline never modifies these files.
- Sources: Hermes SQLite DB, Lumo JSONs, Cline Session folders, Google Takeout JSONs.

### Tier 2: Canonical (The Frozen Truth)
- Location: ~/Data/chats/canonical/<source>/
- Format: Every session consists of a pair:
    1.  YYYYMMDD_slug.md: A clean, human-readable transcript.
    2.  meta/YYYYMMDD_slug.jsonl: A machine-readable sidecar containing all source metadata.
- Rule: Immutable. Once written, these files are not changed.
- **Exception:** Takeout sessions are synthesized from turn-groups. If a session grows (new turns appear within the time gap window), the corresponding .md and .jsonl pair will be regenerated to reflect the full conversation.

### Tier 3: Derived (The Insights)
- Location: ~/Data/chats/logs/ and ~/Data/chats/derived/
- Content: Clusters, theme reports, and consensus facts.
- Rule: Disposable. Must be 100% regenerable from the Canonical tier.

---

## Technical Specification

### The "Canonical" File Format
To ensure consistency across different AI apps, every exporter must output the following:

#### Markdown (.md)
- Frontmatter: Contains title, id, source, created, ended, and message_count.
- Structure: Turns are denoted by ## <role> . <ISO-timestamp>.
- Noise Reduction: 
    - Tool results are stripped.
    - Assistant tool-call requests are stripped (unless they contain actual text).
    - Large code blocks are replaced with [code block] markers.

#### Sidecar (.jsonl)
- Structure: One JSON object per message.
- Contents: Full raw content, code_blocks array, and all original source-specific metadata (e.g., token_count for Hermes).

---

## Command Line Interface (CLI)

The system uses a unified entry point: `main.py`.

### Usage
```bash
python3 main.py <source> [options]
```

### Sources
- hermes: Ingests from the `.hermes/state.db` SQLite database.
- lumo: Ingests from Lumo JSON exports.
- cline: Ingests from Cline session folders.
- takeout: Ingests from Google Takeout `MyActivity.json` (AI Mode only).

### Global Flags
| Flag | Description | Default |
|---|---|---|
| --full | Force a full backfill. Overwrites existing canonical files. | False |
| --out <path> | Override the canonical output directory. | ~/Data/chats/canonical/<source> |

### Source-Specific Flags
- Takeout:
    - --gap <minutes>: Time threshold to group individual turns into a single session. Default: 15.0.
- Hermes:
    - --db <path>: Path to the state.db. Default: ~/.hermes/state.db.

---

## Maintenance & Troubleshooting

### Collision Handling
If two chats on the same day have the same title, the system automatically appends a counter (e.g., 20261130_my-chat.md and 20261130_my-chat_1.md) to prevent data loss.

### Atomic Writes
The pipeline uses a "write-then-rename" strategy. Files are written to a .tmp extension first. This ensures that if a process is killed mid-run, you are not left with half-written, corrupted files.

### Incremental Logic

### Running Tests
To verify the pipeline logic, run the test suite from the project root:
```bash
python3 -m unittest discover tests
```

The system reads the session_id from the .jsonl sidecar. If that ID is already present in the output folder, the session is skipped. To force a refresh of a specific session, delete its .md and .jsonl pair and run the exporter again.
