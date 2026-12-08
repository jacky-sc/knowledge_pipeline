from typing import List
from .models import VerifiedFact, Fact, Conversation

def verify_quotes(facts: List[Fact], conv: Conversation) -> List[VerifiedFact]:
    """Deterministic provenance check only.

    Answers one question: is the quoted text a verbatim substring of the
    cited message? NOT an accuracy, entailment, or relevance judgment -
    a fact whose quote is found still needs human (or entailment-pass)
    review before being treated as true.
    """
    verified = []
    for f in facts:
        quote_found = any(
            m.id == f.quote.message_id and f.quote.text and f.quote.text in m.content
            for m in conv.messages
        )

        verified.append(
            VerifiedFact(
                **f.model_dump(),
                verdict="QUOTE_FOUND" if quote_found else "QUOTE_NOT_FOUND",
                verification_method="deterministic",
            )
        )
    return verified
