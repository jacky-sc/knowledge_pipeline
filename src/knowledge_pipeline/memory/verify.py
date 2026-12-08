from typing import List
from .models import VerifiedFact, Fact, Conversation

def verify_quotes(facts: List[Fact], conv: Conversation) -> List[VerifiedFact]:
    """Deterministic check: is the quoted text actually present in the cited message?"""
    verified = []
    for f in facts:
        is_supported = any(
            m.id == f.quote.message_id and f.quote.text and f.quote.text in m.content
            for m in conv.messages
        )

        verified.append(
            VerifiedFact(
                **f.model_dump(),
                verdict="SUPPORTED" if is_supported else "UNSUPPORTED",
                verification_method="deterministic",
            )
        )
    return verified
