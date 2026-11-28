"""Authenticated, bounded free-router calls; private receipts contain actual replies."""
from public_runtime import runtime_path
import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from store import Journal, atomic, canonical

BASE_URL = "http://127.0.0.1:3001/v1"
CLIENT = Path(runtime_path('REEL_ROUTER_CLIENT'))
INVENTORY = Path(runtime_path('REEL_ROUTER_INVENTORY'))
PROFILES = {"auto:reelstudio", *["auto:reelstudio-" + x for x in ("writing", "code", "vision", "av")]}
CANDIDATES = {
    "planner": ["qwen3.8-27b", "auto:reelstudio-writing", "auto:reelstudio"],
    "writing": ["qwen3.8-27b", "reflection-beam-1.0", "nemotron-3-ultra-550b"],
    "code": ["qwen3.8-27b", "nemotron-3-ultra-550b", "auto:reelstudio-code"],
    "review": ["gemini-3.6-flash", "gemini-3.5-flash-lite", "nemotron-3-ultra-550b", "qwen3.8-27b", "auto:reelstudio-writing"],
    "vision": ["nemotron-3.5-super-vl", "gemini-3.6-flash", "auto:reelstudio-vision"],
    "av": ["gemini-3.5-flash-lite", "gemini-3.6-flash", "auto:reelstudio-av"],
}
MODELS = PROFILES | {m for values in CANDIDATES.values() for m in values}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Router redirects are forbidden")


def parsed_reply(record):
    if record.get("kind") != "model" or record.get("finish_reason") != "stop":
        raise ValueError("A complete recorded model response is required")
    text = record["content"].strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object from reviewer")
    return value


def media_digests(messages):
    result = []
    for message in messages:
        parts = message.get("content")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if "video_url" in part:
                raise ValueError("Use MIME-preserving image_url for this router's video adapter")
            url = (part.get("image_url") or {}).get("url", "")
            if url.startswith("data:") and ";base64," in url:
                prefix, encoded = url.split(";base64,", 1)
                data = base64.b64decode(encoded, validate=True)
                result.append({"mime": prefix[5:], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return result


class FreeRouterClient:
    def __init__(self, state_dir, config_path=CLIENT, opener=None, inventory_path=INVENTORY, clock=time.time):
        self.journal = Journal(state_dir)
        self.config_path = Path(config_path)
        self.inventory_path = Path(inventory_path)
        self.opener = opener or urllib.request.build_opener(NoRedirect)
        self.clock = clock

    def request(self, role, messages, artifact_hashes=None, family="writing", max_tokens=2400, model=None, timeout=75, exclude_routes=(), policy_sha256=None):
        cfg = json.loads(self.config_path.read_text())
        if cfg.get("baseURL") != BASE_URL or cfg.get("model", cfg.get("profile")) != "auto:reelstudio":
            raise ValueError("The authorized local free-router configuration is required")
        key = cfg.get("apiKey")
        if not isinstance(key, str) or not key:
            raise ValueError("Missing local router authorization")
        if family not in CANDIDATES or (model and model not in CANDIDATES[family]):
            raise ValueError("Unapproved free route")
        permitted = {(r["platform"], r["model"]) for r in json.loads(self.inventory_path.read_text())["routes"]}
        media = media_digests(messages)
        cooldown_file = self.journal.path / "cooldowns.json"
        cooldowns = json.loads(cooldown_file.read_text()) if cooldown_file.exists() else {}
        errors = []
        for selected in ([model] if model else CANDIDATES[family]):
            if cooldowns.get(selected, 0) > self.clock():
                continue
            payload = {"model": selected, "stream": False, "max_tokens": min(int(max_tokens), 9000), "messages": messages}
            # Free Groq routes reject oversized per-request reservations; use a capable free alternative.
            prompt_chars=sum(len(str(m.get('content',''))) for m in messages if isinstance(m.get('content'),str))
            if selected.startswith('qwen') and prompt_chars//4+int(max_tokens)>5500:
                continue
            payload["reasoning_effort"] = "low"
            started = time.monotonic()
            result = None
            request = urllib.request.Request(BASE_URL + "/chat/completions", data=canonical(payload), headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
            try:
                with self.opener.open(request, timeout=min(timeout, 120)) as response:
                    result = json.load(response)
                route = result.get("_routed_via", {})
                if (route.get("platform"), route.get("model")) not in permitted:
                    raise ValueError("Unverified or unauthorized actual model route")
                if (route.get('platform'),route.get('model')) in exclude_routes:
                    raise ValueError('Creator route cannot act as independent reviewer')
                choice = (result.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content", "")
                if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                    raise ValueError("incomplete_model_output")
                usage = result.get("usage") or {}
                if float(usage.get("cost") or 0) > 0:
                    raise ValueError("Unexpected nonzero route cost; approval prohibited")
                record = self.journal.put({"kind": "model", "role": role, "requested_model": selected, "actual_route": route, "usage": usage, "finish_reason": choice["finish_reason"], "content": content, "response_sha256": hashlib.sha256(canonical(result)).hexdigest(), "input_sha256": hashlib.sha256(canonical(payload)).hexdigest(), "artifact_hashes": artifact_hashes or {}, "media": media, "seconds": round(time.monotonic() - started, 3), "at": self.clock(),"policy_sha256":policy_sha256})
                return record
            except urllib.error.HTTPError as exc:
                # Provider bodies can echo credentials. Store classification, never raw bodies.
                delay = 60
                try:
                    delay = max(1, min(3600, float(exc.headers.get("Retry-After", "60"))))
                except (TypeError, ValueError):
                    pass
                cooldowns[selected] = self.clock() + delay
                # Classify upstream failures without preserving any raw provider text.
                body=exc.read(65536).decode(errors='replace').lower()
                category='unknown'
                for label,terms in [('context_budget',['context_length','too large','request too large','tokens per minute']),('daily_quota',['per day','daily','rpd','tpd']),('account_auth',['signup','sign up','api key','unauthorized','authentication']),('media_schema',['unsupported','mime','image_url','invalid argument']),('upstream_capacity',['overload','capacity','high demand'])]:
                    if any(term in body for term in terms):category=label;break
                error = {"model": selected, "status": exc.code, "error": "router_http_error",'category':category,'retry_after_seconds':delay}
            except Exception as exc:
                cooldowns[selected] = self.clock() + 30
                error = {"model": selected, "error": type(exc).__name__}
                if isinstance(exc,ValueError) and str(exc) in ["incomplete_model_output","Unverified or unauthorized actual model route","Unexpected nonzero route cost; approval prohibited",'Creator route cannot act as independent reviewer']:error["reason"]=str(exc)
                if "result" in locals() and isinstance(result,dict):
                    c=(result.get("choices") or [{}])[0];error.update(finish_reason=c.get("finish_reason"),actual_route=result.get("_routed_via"),usage=result.get("usage"))
            errors.append(error)
            self.journal.put({"kind": "model_failure", "role": role, **error, "at": self.clock()})
            atomic(cooldown_file, cooldowns)
        raise RuntimeError("MODEL_BLOCKED: suitable free routes unavailable; " + json.dumps(errors))


def attach(path, mime):
    return {"type": "image_url", "image_url": {"url": "data:" + mime + ";base64," + base64.b64encode(Path(path).read_bytes()).decode()}}

