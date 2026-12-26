"""Every Sarvam call goes through this file: key loading, retries, embeddings."""
import os
import sys
import time
from pathlib import Path

import httpx
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

ROOT = Path(__file__).resolve().parent.parent
RETRY = (429, 500, 502, 503)
WAITS = (2, 5, 15, 30, None)


def load_key():
    """SARVAM_API_KEY from the environment, or from .env.local (kept out of git)."""
    if os.environ.get("SARVAM_API_KEY"):
        return os.environ["SARVAM_API_KEY"]
    f = ROOT / ".env.local"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "SARVAM_API_KEY" and v.strip():
                return v.strip().strip("\"'")
    return None


class Sarvam:
    def __init__(self, key, transport=None):
        self.http = httpx.Client(transport=transport, timeout=90)
        self.key = key
        self.sdk = SarvamAI(api_subscription_key=key, httpx_client=self.http)

    @staticmethod
    def _retry(fn):
        for wait in WAITS:
            try:
                return fn()
            except (ApiError, httpx.HTTPStatusError) as e:
                status = e.status_code if isinstance(e, ApiError) else e.response.status_code
                if status not in RETRY or wait is None:
                    raise
                print(f"  API returned {status}, waiting {wait}s", file=sys.stderr)
                time.sleep(wait)

    def decide(self, state, questions):
        """Prism: typed questions in, probabilities out."""
        return self._retry(lambda: self.sdk.decisions.create(model="sarvam-prism", state=state, questions=questions)).answers

    def chat_json(self, system, user, schema):
        """Sarvam-105B, reply forced into a JSON schema. Returns the raw JSON string."""
        r = self._retry(lambda: self.sdk.chat.completions(
            model="sarvam-105b",
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": "accident", "schema": schema, "strict": True}},
        ))
        text = r.choices[0].message.content
        if not text:
            raise RuntimeError(f"No answer text (finish_reason={r.choices[0].finish_reason}). Reasoning may have used the token budget.")
        return text

    def embed(self, texts):
        """768-number vectors, already unit length, so a dot product is the cosine similarity."""
        def go():
            r = self.http.post("https://api.sarvam.ai/v2/embeddings",
                               headers={"api-subscription-key": self.key},
                               json={"model": "embeddinggemma-2",
                                     "input": ["task: sentence similarity | query: " + t for t in texts]})
            r.raise_for_status()
            return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        return self._retry(go)


def connect():
    key = load_key()
    if not key:
        sys.exit("Put SARVAM_API_KEY=your_key in .env.local first (or add --mock to test without a key).")
    return Sarvam(key)
