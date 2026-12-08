# Knowledge Pipeline

Two cooperating tools live in this repo:

1. **Ingestion / canonical archive** — load AI conversations from sources and
   write immutable Markdown + JSONL sidecars.
2. **Memory** — experimental temporal fact extraction with a SQLite fact store.
   Not wired into ingestion end-to-end yet.

The design goal: raw source material is never modified, canonical files are
write-once, and anything derived can be regenerated.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

This installs the `knowledge-pipeline` command. Python 3.10+ required.
Dependencies: `pydantic`, `httpx`, `python-dotenv`.

## Quick start

```bash
knowledge-pipeline
knowledge-pipeline hermes --full
knowledge-pipeline takeout --gap 30
```

Optional `.env` (git-ignored):

```
OLLAMA_API_KEY=...
OLLAMA_BASE_URL=https://your-ollama-cloud-host/api/chat
OLLAMA_TIMEOUT=120
```

Data defaults to `~/Data/chats/` (`raw/` inputs, archive under
`canonical/<source>/`). Override with `--out` / `--in` / `--db`.

## Archive layout

- Raw: `~/Data/chats/raw/...` — never modified
- Canonical: `canonical/<source>/YYYYMMDD_slug.md` + `canonical/<source>/meta/...jsonl`
- Derived: reserved for `derived/` output from the brain; not produced yet

Markdown uses YAML-quoted frontmatter. Turns use `## <role> · <ISO-timestamp>`.
Collisions get `_N`. Writes are atomic.

Incremental behavior is sidecar-based. Sessions already present are skipped on
re-runs. Takeout re-exports a session only when its turn count exceeds the
archived count.

## Memory

`knowledge_pipeline.memory` extracts facts from conversations and stores them in
SQLite.

Current pieces:
- `memory/extract.py` — prompt + JSON extraction; labels source messages so
  the LLM can cite exact `message_id`s.
- `memory/verify.py` — deterministic check that the quoted text exists in the
  cited message.
- `memory/factstore.py` — SQLite-backed store with `observed_at`, `valid_from`,
  `valid_until`, `superseded_by`, `status`.
- `memory/store.py` — legacy JSONL event log, still useful as an audit trail.
- `memory/llm.py` — Ollama-compatible client with response caching; supports
  `OLLAMA_API_KEY` / `OLLAMA_BASE_URL` / `OLLAMA_TIMEOUT` from `.env`.

Not implemented yet:
- archive-to-brain pipeline
- contradiction detection / supersession
- markdown digest output
- any UI or review surface

Memory output is a queryable fact table, not notes. Example schema:

```sql
SELECT text, observed_at, valid_from, valid_until, status
FROM facts
WHERE status = 'active'
ORDER BY observed_at DESC;
```

## Development

```bash
python -m pytest
```

Layout:

```
src/knowledge_pipeline/
  __init__.py           # package exports + __version__
  cli.py                # CLI entry point (`knowledge-pipeline` command)
  config.py             # default paths
  shared.py             # shared helpers
  canonical.py          # sidecar index; makes re-runs idempotent
  sources/              # one exporter per source
    hermes.py
    lumo.py
    cline.py
    takeout.py
  memory/               # experimental fact-extraction pipeline
    models.py           # Pydantic models
    extract.py          # LLM extraction
    verify.py           # deterministic quote verification
    factstore.py        # SQLite fact table
    store.py            # JSONL event log
    clean.py            # normalize/dedup input conversations
    llm.py              # Ollama-compatible client with response caching
tests/
```

`.env` is git-ignored. Tests use tmp dirs.
