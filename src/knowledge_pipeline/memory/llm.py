import os
import sqlite3
import json
import hashlib
from typing import Optional, Dict, Any, List
import httpx

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class LLMClient:
    """Minimal chat client with a SQLite response cache.

    - mock_mode=True: deterministic fake response, used by tests. Nothing
      is written to the cache in mock mode.
    - Otherwise: POSTs to an Ollama-compatible `/api/chat` endpoint. Only
      successful real responses are cached; failures raise.

    For Ollama Cloud or any other hosted Ollama endpoint, set base_url to the
    appropriate https:// host. No special 'cloud' handling is needed because
    the protocol is identical.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        cache_path: str = ".brain_cache.db",
        mock_mode: bool = False,
        timeout: Optional[float] = None,
    ):
        self.api_key = api_key or os.getenv("OLLAMA_API_KEY")
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/api/chat")).rstrip("/")
        self.mock_mode = mock_mode
        self.timeout = timeout if timeout is not None else float(os.getenv("OLLAMA_TIMEOUT", "120.0"))
        self.conn = sqlite3.connect(cache_path)
        self._init_cache()

    def _init_cache(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS llm_cache ("
            "key TEXT PRIMARY KEY, response TEXT, model TEXT, "
            "timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)"
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def _cache_key(self, model: str, prompt: str, input_text: str) -> str:
        content = f"{model}|{prompt}|{input_text}"
        return hashlib.sha256(content.encode()).hexdigest()

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _ollama_payload(self, model: str, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        return {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": "json",
        }

    def _extract_content(self, response_json: dict) -> str:
        # Ollama /api/chat returns { message: { role, content } }
        msg = response_json.get("message") or {}
        content = msg.get("content")
        if content:
            return str(content)
        # OpenAI-compatible fallback { choices: [{ message: { content } }] }
        choices = response_json.get("choices")
        if choices and isinstance(choices, list):
            c = choices[0].get("message", {}).get("content") if isinstance(choices[0], dict) else None
            if c:
                return str(c)
        raise RuntimeError(
            f"LLM response had no message content. Top-level keys: {sorted(response_json)}"
        )

    def chat(self, model: str, prompt: str, input_text: str) -> str:
        if self.mock_mode:
            return self._mock_response(input_text)

        cache_key = self._cache_key(model, prompt, input_text)
        row = self.conn.execute(
            "SELECT response FROM llm_cache WHERE key = ?", (cache_key,)
        ).fetchone()
        if row:
            return row[0]

        messages = [
            {"role": "system", "content": "You extract facts from conversations. Output only JSON."},
            {"role": "user", "content": prompt},
            {"role": "user", "content": input_text},
        ]
        payload = self._ollama_payload(model, messages)

        resp = httpx.post(
            self.base_url,
            json=payload,
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        content = self._extract_content(resp.json())

        self.conn.execute(
            "INSERT OR REPLACE INTO llm_cache (key, response, model) VALUES (?, ?, ?)",
            (cache_key, content, model),
        )
        self.conn.commit()
        return content

    def _mock_response(self, input_text: str) -> str:
        import re

        # Find the first user message content (after "[id] user:" label).
        match = re.search(r"\[([^\]]+)\] user:\n    (.+?)(?=\n\[|$)", input_text, re.DOTALL)
        if match:
            msg_id, content = match.group(1), match.group(2).replace("\n    ", "\n").strip()
        else:
            msg_id, content = "m1", input_text.strip()
        snippet = content[:20]

        return json.dumps([
            {
                "text": f"The user said: {snippet}...",
                "quote": {"message_id": msg_id, "text": snippet},
                "kind": "permanent",
                "confidence": 0.95,
            }
        ])
