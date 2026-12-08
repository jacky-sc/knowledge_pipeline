import re
from typing import List
from .models import Conversation, Message

def strip_code_blocks(text: str) -> str:
    return re.sub(r'```.*?```', '[CODE_BLOCK]', text, flags=re.DOTALL)

def normalize_conversation(conv_data: dict) -> Conversation:
    """Pure function: take a plain dict, return a validated Conversation."""
    conv_id = conv_data.get("id", conv_data.get("chat_id", "unknown"))
    title = conv_data.get("title", "Untitled")

    messages = []
    for m in conv_data.get("messages", []):
        messages.append(Message(
            id=m.get("id", "msg_unknown"),
            role=m.get("role", "user"),
            content=strip_code_blocks(m.get("content", ""))
        ))

    return Conversation(id=conv_id, title=title, messages=messages)

def dedup_messages(conv: Conversation) -> Conversation:
    """Drop exact duplicate messages (same content), keeping the first occurrence."""
    seen = set()
    unique_messages = []
    for m in conv.messages:
        if m.content in seen:
            continue
        seen.add(m.content)
        unique_messages.append(m)

    return conv.model_copy(update={"messages": unique_messages})
