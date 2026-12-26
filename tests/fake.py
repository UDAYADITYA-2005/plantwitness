"""A pretend Sarvam API for testing the code without a key. Says nothing about accuracy."""
import json
import httpx
from plantwitness.sarvam import Sarvam


def fake_api(rows, flip_kind=(), flip_pair=(), broken_replies=0):
    broken = [broken_replies]
    by_text = {r["text"][:6000]: r for r in rows}

    def handler(req):
        body = json.loads(req.content)
        path = req.url.path
        if path.endswith("/systemone"):
            assert set(body) == {"model", "state", "questions"}
            if "kind" in body["questions"]:
                r = by_text[body["state"]["article"]]
                label = (r["label"] or "workplace_accident") if r["id"] not in flip_kind else ("other_accident" if r["label"] != "other_accident" else "workplace_accident")
                probs = {k: 0.9 if k == label else 0.05 for k in body["questions"]["kind"]["criteria"]}
                ans = {"kind": {"type": "choice", "choice": label, "confidence": 0.85, "probabilities": probs}}
            else:
                a, b = (by_text[body["state"][k]["text"]] for k in ("report_a", "report_b"))
                same = bool(a["event_id"]) and a["event_id"] == b["event_id"]
                if (a["id"], b["id"]) in flip_pair:
                    same = not same
                ans = {"same_event": {"type": "noul", "noul": 0.95 if same else 0.05}}
            return httpx.Response(200, json={"model": "sarvam-prism", "answers": ans, "usage": {"input_tokens": 1, "output_tokens": 0}})
        if path.endswith("/embeddings"):
            events = sorted({r["event_id"] or r["id"] for r in rows})
            data = []
            for i, t in enumerate(body["input"]):
                r = next(r for r in rows if r["text"][:200] in t)
                v = [0.0] * 768; v[events.index(r["event_id"] or r["id"])] = 1.0
                data.append({"index": i, "embedding": v})
            return httpx.Response(200, json={"data": data})
        if path.endswith("/chat/completions"):
            text = body["messages"][1]["content"].split("Article:\n", 1)[1]
            fields = body["response_format"]["json_schema"]["schema"]["required"]
            assert "reasoning_effort" in body and body["reasoning_effort"] is None and body["max_tokens"] >= 2000
            out = {k: {"value": "", "evidence": ""} for k in fields}
            out["people"] = []
            out["town"] = {"value": "placeholder", "evidence": text[:20]}
            out["factory_name"] = {"value": "Invented Works", "evidence": "a phrase that is not in the article"}
            reply = json.dumps({k: out[k] for k in fields})
            if broken[0]:
                broken[0] -= 1
                reply = reply[:60] + "\n" * 900        # cut off, as seen in the first live run
            return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 1, "model": "sarvam-105b", "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": reply}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        return httpx.Response(404, json={"error": path})
    return Sarvam("fake", transport=httpx.MockTransport(handler))
