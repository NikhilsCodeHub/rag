import hashlib
import re

_WHITESPACE_RE = re.compile(r"\s+")


def question_hash(question: str) -> str:
    """Deterministic cache key for a question.

    Normalizes the text (lowercase, collapse whitespace) then SHA-256 hashes
    it. Used by both the API Gateway (cache lookup) and the Summarizer (cache
    write) so both sides agree on the key. This is a text-exact cache — it will
    not match paraphrased questions (an embedding-based cache would, at the
    cost of loading the embedding model into the API gateway).
    """
    normalized = _WHITESPACE_RE.sub(" ", question.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
