import json

from knowledge_pipeline.memory.models import Conversation, Message
from knowledge_pipeline.memory.clean import normalize_conversation, dedup_messages
from knowledge_pipeline.memory.llm import LLMClient
from knowledge_pipeline.memory.extract import extract_facts
from knowledge_pipeline.memory.verify import verify_quotes
from knowledge_pipeline.memory.store import EventStore

RAW_CONV = {
    "id": "conv_1",
    "title": "Test Chat",
    "messages": [
        {"id": "m1", "role": "user", "content": "My name is SecretName and I love coding."},
        {"id": "m2", "role": "assistant", "content": "That's great, SecretName!"},
    ],
}

def test_dedup_messages_removes_only_consecutive_duplicates():
    conv = normalize_conversation({
        "id": "c",
        "title": "t",
        "messages": [
            {"id": "m1", "role": "user", "content": "same"},
            {"id": "m2", "role": "user", "content": "same"},       # adjacent duplicate artifact
            {"id": "m3", "role": "assistant", "content": "same"},   # same text, different role -> keep
            {"id": "m4", "role": "user", "content": "different"},
            {"id": "m5", "role": "user", "content": "different"},   # adjacent duplicate artifact
            {"id": "m6", "role": "user", "content": "same"},        # repeated later, not adjacent -> keep
        ],
    })
    deduped = dedup_messages(conv)
    assert [m.id for m in deduped.messages] == ["m1", "m3", "m4", "m6"]

def test_pipeline_zero_token(tmp_path):
    client = LLMClient(mock_mode=True, cache_path=str(tmp_path / "cache.db"))
    store = EventStore(log_path=str(tmp_path / "events.jsonl"))

    conv = dedup_messages(normalize_conversation(RAW_CONV))
    run = extract_facts(conv, client)
    assert len(run.facts) > 0

    # Fact IDs must be deterministic (content-hash based, not process-random)
    run2 = extract_facts(conv, client)
    assert [f.id for f in run.facts] == [f.id for f in run2.facts]

    verified = verify_quotes(run.facts, conv)
    assert verified[0].verdict == "QUOTE_FOUND"

    store.emit("extraction_complete", {
        "conversation_id": conv.id,
        "facts": [f.model_dump() for f in verified],
    })
    assert conv.id in store.get_done_conversation_ids()

def test_verify_quotes_marks_hallucinated_quote():
    conv = normalize_conversation(RAW_CONV)
    from knowledge_pipeline.memory.models import Fact, Quote
    bad = Fact(
        id="fact_x",
        text="hallucinated fact",
        quote=Quote(text="this text never appeared", message_id="m1"),
        kind="permanent",
        confidence=0.9,
        model="test-model",
        prompt_hash="abc",
    )
    [verified] = verify_quotes([bad], conv)
    assert verified.verdict == "QUOTE_NOT_FOUND"


def test_extract_facts_structured_input(tmp_path):
    """The extraction call should pass labeled message ids so quotes can be verified."""
    client = LLMClient(mock_mode=True, cache_path=str(tmp_path / "cache.db"))
    conv = normalize_conversation({
        "id": "conv_x",
        "title": "T",
        "messages": [
            {"id": "alpha", "role": "user", "content": "first"},
            {"id": "beta", "role": "assistant", "content": "second"},
        ],
    })
    run = extract_facts(conv, client)
    [fact] = run.facts
    assert fact.quote.message_id == "alpha"
    assert fact.quote.text in conv.messages[0].content
    assert verify_quotes([fact], conv)[0].verdict == "QUOTE_FOUND"


def test_extract_facts_rejects_invalid_json(tmp_path):
    class BadClient:
        def chat(self, model, prompt, input_text):
            return "this is not json"

    conv = normalize_conversation({
        "id": "c",
        "title": "T",
        "messages": [{"id": "m1", "role": "user", "content": "hi"}],
    })
    try:
        extract_facts(conv, BadClient())  # type: ignore[arg-type]
        assert False, "expected ValueError"
    except ValueError as e:
        assert "non-JSON" in str(e)


def test_extract_facts_accepts_json_fences(tmp_path):
    class FencedClient:
        def chat(self, model, prompt, input_text):
            return '```json\n[{"text": "ok", "quote": {"message_id": "m1", "text": "hi"}, "kind": "permanent", "confidence": 0.8}]\n```'

    conv = normalize_conversation({
        "id": "c",
        "title": "T",
        "messages": [{"id": "m1", "role": "user", "content": "hi"}],
    })
    run = extract_facts(conv, FencedClient())  # type: ignore[arg-type]
    [fact] = run.facts
    assert fact.text == "ok"
    assert verify_quotes([fact], conv)[0].verdict == "QUOTE_FOUND"
