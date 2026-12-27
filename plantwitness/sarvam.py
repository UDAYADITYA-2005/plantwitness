"""Every Sarvam call goes through this file: key loading, retries, embeddings."""
import json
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


class BadReply(Exception):
    """The model did not return usable JSON after several tries."""


class Sarvam:
    def __init__(self, key, transport=None):
        self.http = httpx.Client(transport=transport, timeout=90)
        self.key = key
        self.calls = []         # one entry per request sent, so a run can report what it used
        self.sdk = SarvamAI(api_subscription_key=key, httpx_client=self.http)

    def _retry(self, fn):
        for wait in WAITS:
            self.calls.append(1)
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
        """Sarvam-105B, reply forced into a JSON schema. Returns a dict, or raises BadReply.

        Reasoning is on by default and shares the token budget with the JSON, which can cut the JSON short.
        So it is switched off here. A schema does not protect against a cut-off reply, so each one is checked.
        """
        problem = ""
        for temperature in (0.0, 0.3, 0.6):
            r = self._retry(lambda: self.sdk.chat.completions(
                model="sarvam-105b",
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_schema", "json_schema": {"name": "accident", "schema": schema, "strict": True}},
                reasoning_effort=None, max_tokens=4000, temperature=temperature,
            ))
            text, why = r.choices[0].message.content or "", r.choices[0].finish_reason
            try:
                got = json.loads(text)
                if isinstance(got, dict):
                    return got
                problem = "the reply was not a JSON object"
            except ValueError as e:
                problem = f"{e}; finish_reason={why}; {len(text)} characters, {sum(c.isspace() for c in text)} of them blank"
        raise BadReply(problem)

    def transliterate(self, name, language):
        """A name written in English letters by its sound. The chat model sometimes gives a different real place instead."""
        return self._retry(lambda: self.sdk.text.transliterate(
            input=name, source_language_code=language, target_language_code="en-IN")).transliterated_text

    def translate(self, text, language):
        """Into English, by meaning. Up to 2,000 characters."""
        return self._retry(lambda: self.sdk.text.translate(
            input=text, source_language_code=language, target_language_code="en-IN", model="sarvam-translate:v1")).translated_text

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
