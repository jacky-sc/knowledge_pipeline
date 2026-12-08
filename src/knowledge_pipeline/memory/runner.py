import sys
from typing import Iterable, Optional, Tuple

from .clean import dedup_messages
from .extract import extract_facts
from .factstore import FactStore
from .llm import LLMClient
from .models import Conversation
from .store import EventStore
from .verify import verify_quotes


def run_brain(
    conversations: Iterable[Conversation],
    client: LLMClient,
    fact_store: FactStore,
    event_store: EventStore,
    model: str = "mimo-v2.6-pro",
    limit: Optional[int] = None,
) -> Tuple[int, int]:
    """The driver loop the EventStore was always waiting for.

    For each conversation: skip if already extracted (event log), else
    clean -> extract -> verify -> upsert into FactStore -> emit completion.
    One conversation failing never aborts the batch.
    """
    done = set(event_store.get_done_conversation_ids())
    processed = 0
    skipped = 0
    failed = 0

    for conv in conversations:
        if limit is not None and processed >= limit:
            break
        if conv.id in done:
            skipped += 1
            continue
        try:
            cleaned = dedup_messages(conv)
            run = extract_facts(cleaned, client, model=model)
            verified = verify_quotes(run.facts, cleaned)
            fact_store.upsert_run(verified, conv.id)
            event_store.emit("extraction_complete", {
                "conversation_id": conv.id,
                "facts": [f.model_dump(mode="json") for f in verified],
            })
            done.add(conv.id)
            processed += 1
        except Exception as e:  # per-item isolation for long batch runs
            print(f"warning: brain failed on {conv.id}: {e!r}", file=sys.stderr)
            failed += 1
            continue

    if failed:
        print(f"warning: {failed} conversation(s) failed extraction", file=sys.stderr)
    return processed, skipped
