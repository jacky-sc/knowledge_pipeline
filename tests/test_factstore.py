from datetime import datetime, timezone
from knowledge_pipeline.memory.models import Conversation, Message
from knowledge_pipeline.memory.clean import normalize_conversation, dedup_messages
from knowledge_pipeline.memory.extract import extract_facts
from knowledge_pipeline.memory.verify import verify_quotes
from knowledge_pipeline.memory.factstore import FactStore
from knowledge_pipeline.memory.llm import LLMClient


def test_fact_store_roundtrip(tmp_path):
    raw = {
        "id": "conv_store",
        "title": "Store Test",
        "messages": [
            {"id": "m1", "role": "user", "content": "I use Python at work.", "timestamp": "2024-03-01T10:00:00Z"},
        ],
    }
    conv = dedup_messages(normalize_conversation(raw))
    client = LLMClient(mock_mode=True, cache_path=str(tmp_path / "cache.db"))
    run = extract_facts(conv, client)
    verified = verify_quotes(run.facts, conv)

    store = FactStore(str(tmp_path / "facts.db"))
    store.upsert_run(verified, conv.id)
    current = store.list_facts(current_only=True)
    assert len(current) == 1
    row = current[0]
    assert row["conversation_id"] == "conv_store"
    assert row["source_message_id"] == "m1"
    assert row["status"] == "active"
    assert row["valid_until"] is None
    store.close()


def test_fact_id_is_conversation_scoped():
    raw_a = {"id": "a", "title": "A", "messages": [{"id": "m1", "role": "user", "content": "x"}]}
    raw_b = {"id": "b", "title": "B", "messages": [{"id": "m1", "role": "user", "content": "x"}]}
    client = LLMClient(mock_mode=True, cache_path="/tmp/kp_fact_id_test.db")
    ids = []
    for raw in (raw_a, raw_b):
        conv = normalize_conversation(raw)
        ids.append(extract_facts(conv, client).facts[0].id)
    assert ids[0] != ids[1]
