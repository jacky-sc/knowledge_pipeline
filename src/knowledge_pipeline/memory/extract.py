import json
import hashlib
import re
from typing import List
from .models import Conversation, Fact, Quote, ExtractionRun
from .llm import LLMClient


EXTRACTION_PROMPT = """You are a fact extraction assistant.

Read the following AI conversation and extract durable, user-relevant facts.
For each fact, provide:
- text: a concise statement of the fact
- quote.message_id: the id of the source message (use the ids shown in brackets)
- quote.text: a verbatim substring from that message that supports the fact
- kind: "permanent" (long-term useful) or "ephemeral" (context-only)
- confidence: a number from 0.0 to 1.0

Respond with ONLY a JSON array. No markdown fences, no commentary, no keys other than shown below.

[
  {
    "text": "...",
    "quote": {"message_id": "m1", "text": "..."},
    "kind": "permanent",
    "confidence": 0.95
  }
]
"""



def _prompt_hash(model: str) -> str:
    return hashlib.sha256(f"{model}|{EXTRACTION_PROMPT}".encode()).hexdigest()


def _conversation_text(conv: Conversation) -> str:
    """Render the conversation so each message is labeled with its exact id."""
    lines = []
    for m in conv.messages:
        prefix = f"[{m.id}] {m.role}:"
        lines.append(prefix)
        for line in (m.content or "").splitlines():
            lines.append(f"    {line}")
    return "\n".join(lines)


def _extract_json_block(text: str) -> str:
    """Pull the first JSON array out of an LLM response, ignoring fences if present."""
    text = text.strip()
    # strip ```json ... ``` or ``` ... ``` fences
    fence_match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if fence_match:
        return fence_match.group(1)
    # fallback: find the first '[' ... matching ']' at top level-ish
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


def _fact_id(conversation_id: str, text: str, message_id: str) -> str:
    key = f"{conversation_id}|{message_id}|{text}".encode()
    return "fact_" + hashlib.sha256(key).hexdigest()[:16]


def _build_facts(
    raw_items: list,
    model: str,
    prompt_hash: str,
    conv: Conversation,
) -> List[Fact]:
    """Validate raw LLM output and map it to Fact objects.

    Any quote with a message_id that does not exist in the conversation is
    still emitted; the deterministic verifier will mark it QUOTE_NOT_FOUND.
    """
    valid_ids = {m.id for m in conv.messages}

    facts = []
    for item in raw_items:
        try:
            text = item["text"]
            quote = item["quote"]
            q_text = quote["text"]
            q_id = quote.get("message_id") or ""
        except (KeyError, TypeError) as exc:
            raise ValueError(
                f"Malformed fact from LLM (missing key {exc!s}): {item!r}"
            ) from exc

        if q_id not in valid_ids:
            # Leave it for the verifier to flag, but don't silently rewrite.
            pass

        try:
            conf = float(item.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5

        observed_at = next(
            (m.timestamp for m in conv.messages if m.id == q_id and m.timestamp is not None),
            conv.messages[0].timestamp if conv.messages else None,
        )
        if observed_at is None:
            from datetime import datetime, timezone
            observed_at = datetime.now(timezone.utc)

        facts.append(
            Fact(
                id=_fact_id(conv.id, str(text), q_id),
                text=str(text),
                quote=Quote(text=str(q_text), message_id=str(q_id)),
                kind=str(item.get("kind", "permanent")).lower(),
                confidence=max(0.0, min(1.0, conf)),
                model=model,
                prompt_hash=prompt_hash,
                observed_at=observed_at,
                valid_from=observed_at,
            )
        )
    return facts


def extract_facts(
    conv: Conversation,
    client: LLMClient,
    model: str = "mimo-v2.6-pro",
) -> ExtractionRun:
    prompt_hash = _prompt_hash(model)

    prompt = EXTRACTION_PROMPT
    input_text = _conversation_text(conv)

    response = client.chat(model=model, prompt=prompt, input_text=input_text)

    json_part = _extract_json_block(response)
    try:
        data = json.loads(json_part)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"LLM returned non-JSON response: {exc}. Extracted starts: {json_part[:200]!r}"
        ) from exc

    if not isinstance(data, list):
        raise ValueError(f"LLM response JSON is not an array: {type(data).__name__}")

    facts = _build_facts(data, model, prompt_hash, conv)

    return ExtractionRun(
        conversation_id=conv.id,
        model=model,
        prompt_hash=prompt_hash,
        facts=facts,
    )
