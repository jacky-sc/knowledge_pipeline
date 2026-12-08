from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime, timezone
import uuid

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

class Message(BaseModel):
    id: str
    role: str
    content: str
    timestamp: Optional[datetime] = None

class Conversation(BaseModel):
    id: str
    title: str
    messages: List[Message]
    metadata: Dict[str, Any] = Field(default_factory=dict)

class Quote(BaseModel):
    message_id: str
    text: str
    start_char: Optional[int] = None
    end_char: Optional[int] = None

class Fact(BaseModel):
    id: str
    text: str
    quote: Quote
    kind: str  # e.g., "permanent", "ephemeral"
    confidence: float
    model: str
    prompt_hash: str
    observed_at: datetime = Field(default_factory=_utcnow)  # source message time
    valid_from: datetime = Field(default_factory=_utcnow)
    valid_until: Optional[datetime] = None
    superseded_by: Optional[str] = None
    status: str = "active"  # active | superseded | rejected
    timestamp: datetime = Field(default_factory=_utcnow)

class VerifiedFact(Fact):
    verdict: str  # QUOTE_FOUND | QUOTE_NOT_FOUND (provenance only, not accuracy)
    verification_method: str  # deterministic
    verification_timestamp: datetime = Field(default_factory=_utcnow)

class ExtractionRun(BaseModel):
    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    conversation_id: str
    model: str
    prompt_hash: str
    facts: List[Fact]
    timestamp: datetime = Field(default_factory=_utcnow)
