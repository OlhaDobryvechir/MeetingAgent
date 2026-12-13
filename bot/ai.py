"""Universal AI connector.

An AI connection ("profile") is a JSON config stored in the database and edited in the admin UI.
Two engines cover any AI service or agent:

* "anthropic" - Claude through the official Anthropic Python SDK.
* "http"      - any HTTP/JSON API: you describe the request (URL, headers, JSON body) with
                placeholders, and where the reply text is in the JSON response (response_path).
                Presets fill this in for OpenAI-compatible APIs (OpenAI, Ollama, Groq, Mistral,
                OpenRouter, LM Studio, DeepSeek...), Google Gemini, or your own agent endpoint.

Placeholders usable in url, headers and body:
  {{system}}     contents of the AI rules file (AI_RULES_FILE)
  {{message}}    the comment text
  {{prompt}}     comment with context (commenter name, post id) as one text
  {{user_name}} {{user_id}} {{comment_id}} {{post_id}} {{page_name}}
  {{model}} {{api_key}} {{max_tokens}}
A JSON string that is exactly one placeholder is replaced by the raw value (so "{{max_tokens}}"
becomes a number). Secret values can reference environment variables as ${VAR_NAME}.

If the model answers exactly NO_REPLY (see ai-rules.txt), no message is sent.
"""
import copy
import json
import os
import re

import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_FILE = os.path.join(BASE_DIR, os.environ.get("AI_RULES_FILE", "ai-rules.txt"))
NO_REPLY = "NO_REPLY"

# Models that accept the Claude API's server-side refusal fallback.
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}

_OPENAI_BODY = {
    "model": "{{model}}",
    "messages": [
        {"role": "system", "content": "{{system}}"},
        {"role": "user", "content": "{{prompt}}"},
    ],
}

PRESETS = {
    "anthropic": {
        "label": "Anthropic Claude (official SDK)",
        "config": {
            "engine": "anthropic",
            "model": "claude-opus-5-5",
            "api_key": "${ANTHROPIC_API_KEY}",
            "effort": "low",
            "max_tokens": 16000,
            "fallback": True,
            "timeout": 60,
        },
    },
    "openai": {
        "label": "OpenAI / any OpenAI-compatible API",
        "config": {
            "engine": "http",
            "model": "gpt-4.1-mini",
            "api_key": "${OPENAI_API_KEY}",
            "url": "https://api.openai.com/v1/chat/completions",
            "headers": {"Authorization": "Bearer {{api_key}}", "Content-Type": "application/json"},
            "body": _OPENAI_BODY,
            "response_path": "choices.0.message.content",
            "timeout": 60,
        },
    },
    "gemini": {
        "label": "Google Gemini",
        "config": {
            "engine": "http",
            "model": "gemini-2.5-flash",
            "api_key": "${GEMINI_API_KEY}",
            "url": "https://generativelanguage.googleapis.com/v1beta/models/{{model}}:generateContent",
            "headers": {"x-goog-api-key": "{{api_key}}", "Content-Type": "application/json"},
            "body": {
                "system_instruction": {"parts": [{"text": "{{system}}"}]},
                "contents": [{"role": "user", "parts": [{"text": "{{prompt}}"}]}],
            },
            "response_path": "candidates.0.content.parts.0.text",
            "timeout": 60,
        },
    },
    "ollama": {
        "label": "Ollama (local, OpenAI-compatible)",
        "config": {
            "engine": "http",
            "model": "llama3.1",
            "api_key": "",
            "url": "http://localhost:11434/v1/chat/completions",
            "headers": {"Content-Type": "application/json"},
            "body": _OPENAI_BODY,
            "response_path": "choices.0.message.content",
            "timeout": 120,
        },
    },
    "custom": {
        "label": "Custom agent / webhook (your own JSON API)",
        "config": {
            "engine": "http",
            "model": "",
            "api_key": "${CUSTOM_AI_API_KEY}",
            "url": "https://your-agent.example.com/reply",
            "headers": {"Authorization": "Bearer {{api_key}}", "Content-Type": "application/json"},
            "body": {
                "rules": "{{system}}",
                "message": "{{message}}",
                "user": {"id": "{{user_id}}", "name": "{{user_name}}"},
                "context": {"comment_id": "{{comment_id}}", "post_id": "{{post_id}}", "page": "{{page_name}}"},
            },
            "response_path": "reply",
            "timeout": 60,
        },
    },
}


class AIError(Exception):
    pass


def read_rules() -> str:
    try:
        with open(RULES_FILE, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def write_rules(text: str) -> None:
    with open(RULES_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def resolve_secret(value: str) -> str:
    """'${VAR}' -> os.environ['VAR'] (also inside a longer string)."""
    return _ENV_REF.sub(lambda m: os.environ.get(m.group(1), ""), value or "")


_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def _fill(node, variables: dict):
    if isinstance(node, str):
        whole = _PLACEHOLDER.fullmatch(node.strip())
        if whole and whole.group(1) in variables:
            return variables[whole.group(1)]
        return _PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), m.group(0))), node)
    if isinstance(node, list):
        return [_fill(x, variables) for x in node]
    if isinstance(node, dict):
        return {k: _fill(v, variables) for k, v in node.items()}
    return node


def _dig(data, path: str):
    if not path:
        return data
    cur = data
    for part in path.split("."):
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                raise AIError(f"response_path: no element '{part}'")
        elif isinstance(cur, dict):
            if part not in cur:
                raise AIError(f"response_path: no key '{part}'")
            cur = cur[part]
        else:
            raise AIError(f"response_path: cannot go into '{part}'")
    return cur


def build_prompt(message: str, ctx: dict) -> str:
    lines = []
    if ctx.get("user_name"):
        lines.append(f"Commenter: {ctx['user_name']}")
    if ctx.get("page_name"):
        lines.append(f"Facebook page: {ctx['page_name']}")
    lines.append(f"Comment: {message}")
    return "\n".join(lines)


def _call_anthropic(cfg: dict, system: str, prompt: str) -> str:
    import anthropic

    api_key = resolve_secret(cfg.get("api_key", "")) or None  # None: SDK reads env / `ant auth login`
    client = anthropic.Anthropic(api_key=api_key, timeout=float(cfg.get("timeout") or 60), max_retries=2)
    model = cfg.get("model") or "claude-opus-5-5"
    kwargs = {
        "model": model,
        "max_tokens": int(cfg.get("max_tokens") or 16000),
        "messages": [{"role": "user", "content": prompt}],
    }
    if system.strip():
        kwargs["system"] = system
    if cfg.get("effort"):
        kwargs["output_config"] = {"effort": cfg["effort"]}
    try:
        if cfg.get("fallback", True) and model in FALLBACK_MODELS:
            resp = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            resp = client.messages.create(**kwargs)
    except anthropic.AuthenticationError:
        raise AIError("Anthropic: invalid or missing API key")
    except anthropic.RateLimitError:
        raise AIError("Anthropic: rate limited")
    except anthropic.APIStatusError as e:
        raise AIError(f"Anthropic API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise AIError("Anthropic: network error")
    if resp.stop_reason == "refusal":
        return NO_REPLY
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def _call_http(cfg: dict, variables: dict) -> str:
    url = _fill(cfg.get("url", ""), variables)
    if not url:
        raise AIError("url is not set")
    headers = {k: str(v) for k, v in _fill(cfg.get("headers") or {}, variables).items()}
    body = _fill(copy.deepcopy(cfg.get("body") or {}), variables)
    try:
        r = requests.post(url, headers=headers, json=body, timeout=float(cfg.get("timeout") or 60))
    except requests.RequestException as e:
        raise AIError(f"request failed: {e}")
    if r.status_code >= 400:
        raise AIError(f"HTTP {r.status_code}: {r.text[:500]}")
    path = cfg.get("response_path", "")
    if not path:
        return r.text.strip()
    try:
        data = r.json()
    except ValueError:
        raise AIError(f"response is not JSON: {r.text[:300]}")
    value = _dig(data, path)
    return (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)).strip()


def generate_reply(profile: dict, message: str, ctx: dict | None = None) -> str | None:
    """Ask the AI for a reply. Returns None if the AI decided not to answer (NO_REPLY or empty)."""
    ctx = ctx or {}
    cfg = profile["config"]
    system = read_rules()
    prompt = build_prompt(message, ctx)
    if cfg.get("engine") == "anthropic":
        text = _call_anthropic(cfg, system, prompt)
    elif cfg.get("engine") == "http":
        variables = {
            "system": system,
            "message": message,
            "prompt": prompt,
            "model": cfg.get("model", ""),
            "api_key": resolve_secret(cfg.get("api_key", "")),
            "max_tokens": int(cfg.get("max_tokens") or 1024),
            **{k: ctx.get(k, "") for k in ("user_name", "user_id", "comment_id", "post_id", "page_name")},
        }
        text = _call_http(cfg, variables)
    else:
        raise AIError(f"unknown engine: {cfg.get('engine')}")
    if not text or text.strip().upper() == NO_REPLY:
        return None
    return text


def public_config(cfg: dict) -> dict:
    """Config as shown in the UI: literal API keys are masked, ${VAR} references are shown."""
    out = dict(cfg)
    key = cfg.get("api_key", "")
    if key and not _ENV_REF.fullmatch(key):
        out["api_key"] = ""
        out["api_key_set"] = True
    return out
