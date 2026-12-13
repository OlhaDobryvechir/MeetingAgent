"""Facebook Graph API: page connection (OAuth), webhook subscriptions, comment processing,
and Messenger private replies to comments."""
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import requests

from . import ai, matcher, storage

log = logging.getLogger("facebook")

def _env(name: str, default: str = "") -> str:
    """Read a setting; mock values from .env.example ('your-...') count as not set."""
    v = os.environ.get(name, default).strip()
    return "" if v.startswith("your-") or "://your-" in v else v


GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v23.0")
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
META_APP_ID = _env("META_APP_ID")
META_APP_SECRET = _env("META_APP_SECRET")
WEBHOOK_VERIFY_TOKEN = _env("WEBHOOK_VERIFY_TOKEN")
PUBLIC_BASE_URL = _env("PUBLIC_BASE_URL").rstrip("/")
OAUTH_SCOPES = os.environ.get(
    "FB_OAUTH_SCOPES",
    "pages_show_list,pages_manage_metadata,pages_read_engagement,pages_read_user_content,pages_messaging",
)
WEBHOOK_FIELDS = "feed"
MESSAGE_LIMIT = 2000  # Messenger text limit

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="fb-comment")


class GraphError(Exception):
    pass


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        raise GraphError(f"HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code >= 400 or (isinstance(data, dict) and "error" in data):
        err = data.get("error", {}) if isinstance(data, dict) else {}
        raise GraphError(f"{err.get('message', r.text[:300])} (code {err.get('code')}, HTTP {r.status_code})")
    return data


def graph_get(path: str, **params) -> dict:
    return _check(requests.get(f"{GRAPH}/{path.lstrip('/')}", params=params, timeout=20))


def graph_post(path: str, params: dict | None = None, json: dict | None = None) -> dict:
    return _check(requests.post(f"{GRAPH}/{path.lstrip('/')}", params=params, json=json, timeout=20))


def graph_delete(path: str, **params) -> dict:
    return _check(requests.delete(f"{GRAPH}/{path.lstrip('/')}", params=params, timeout=20))


def app_token() -> str:
    return f"{META_APP_ID}|{META_APP_SECRET}"


# ---------- connected page ----------

def current_page() -> dict | None:
    """The page the bot works for: chosen in the admin UI, else FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN from .env."""
    pid = storage.get_setting("fb_page_id")
    token = storage.get_setting("fb_page_token")
    if pid and token:
        return {"id": pid, "name": storage.get_setting("fb_page_name", ""), "token": token, "source": "oauth"}
    pid, token = _env("FB_PAGE_ID"), _env("FB_PAGE_ACCESS_TOKEN")
    if pid and token:
        return {"id": pid, "name": os.environ.get("FB_PAGE_NAME", ""), "token": token, "source": "env"}
    return None


# ---------- OAuth (Facebook Login) ----------

def oauth_dialog_url(redirect_uri: str, state: str) -> str:
    q = urlencode({
        "client_id": META_APP_ID,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": OAUTH_SCOPES,
        "response_type": "code",
    })
    return f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth?{q}"


def exchange_code(code: str, redirect_uri: str) -> str:
    """code -> short-lived user token -> long-lived user token (page tokens derived from it don't expire)."""
    short = graph_get("oauth/access_token", client_id=META_APP_ID, client_secret=META_APP_SECRET,
                      redirect_uri=redirect_uri, code=code)["access_token"]
    long = graph_get("oauth/access_token", grant_type="fb_exchange_token", client_id=META_APP_ID,
                     client_secret=META_APP_SECRET, fb_exchange_token=short)
    return long["access_token"]


def list_user_pages(user_token: str) -> list[dict]:
    pages, params = [], {"fields": "id,name,access_token,tasks", "limit": 100, "access_token": user_token}
    data = graph_get("me/accounts", **params)
    while True:
        pages += data.get("data", [])
        nxt = data.get("paging", {}).get("next")
        if not nxt:
            break
        data = _check(requests.get(nxt, timeout=20))
    return pages


def subscribe_page(page: dict) -> dict:
    """Install the app on the page and subscribe it to feed (comments) webhooks."""
    return graph_post(f"{page['id']}/subscribed_apps",
                      params={"subscribed_fields": WEBHOOK_FIELDS, "access_token": page["token"]})


def unsubscribe_page(page: dict) -> dict:
    return graph_delete(f"{page['id']}/subscribed_apps", access_token=page["token"])


def page_subscriptions(page: dict) -> list[dict]:
    return graph_get(f"{page['id']}/subscribed_apps", access_token=page["token"]).get("data", [])


def register_app_webhook(callback_url: str) -> dict:
    """App-level webhook: object=page, fields=feed, callback URL and verify token.
    Meta immediately calls GET callback_url to verify it, so the server must be reachable there."""
    return graph_post(f"{META_APP_ID}/subscriptions", params={
        "object": "page",
        "callback_url": callback_url,
        "fields": WEBHOOK_FIELDS,
        "verify_token": WEBHOOK_VERIFY_TOKEN,
        "include_values": "true",
        "access_token": app_token(),
    })


def app_webhook_subscriptions() -> list[dict]:
    return graph_get(f"{META_APP_ID}/subscriptions", access_token=app_token()).get("data", [])


# ---------- Messenger ----------

def send_private_reply(page: dict, comment_id: str, text: str) -> dict:
    """Private reply: opens a Messenger conversation with the commenter (once per comment, within 7 days)."""
    return graph_post(f"{page['id']}/messages", params={"access_token": page["token"]}, json={
        "recipient": {"comment_id": comment_id},
        "message": {"text": text[:MESSAGE_LIMIT]},
    })


# ---------- comment processing ----------

def bot_mode() -> str:
    return storage.get_setting("bot_mode", "dry-run")  # off | dry-run | live


def decide_reply(message: str, ctx: dict) -> dict:
    """Rules table first, then the AI. Returns {source, rule_id, reply, error}."""
    rule = matcher.find_rule(storage.list_rules(enabled_only=True), message)
    if rule:
        reply = rule["response"].replace("{name}", ctx.get("user_name") or "").replace(
            "{first_name}", (ctx.get("user_name") or "").split(" ")[0])
        return {"source": "rule", "rule_id": rule["id"], "reply": reply, "error": None}
    if storage.get_setting("ai_enabled", "0") != "1":
        return {"source": "none", "rule_id": None, "reply": None, "error": "no rule matched; AI is disabled"}
    profile = storage.get_profile(storage.get_setting("ai_profile_id"))
    if not profile:
        return {"source": "none", "rule_id": None, "reply": None, "error": "no rule matched; no AI connection selected"}
    try:
        reply = ai.generate_reply(profile, message, ctx)
    except ai.AIError as e:
        return {"source": "ai", "rule_id": None, "reply": None, "error": f"AI ({profile['name']}): {e}"}
    if reply is None:
        return {"source": "ai", "rule_id": None, "reply": None, "error": "AI chose not to reply (NO_REPLY)"}
    return {"source": "ai", "rule_id": None, "reply": reply, "error": None}


def process_comment(page_id: str, value: dict) -> None:
    comment_id = value.get("comment_id")
    message = (value.get("message") or "").strip()
    sender = value.get("from") or {}
    try:
        page = current_page()
        if not page or page["id"] != page_id:
            log.info("Comment %s on page %s ignored: not the connected page", comment_id, page_id)
            return
        if sender.get("id") == page_id:
            return  # the page's own comment / reply
        if not storage.claim_comment(comment_id, page_id=page_id, post_id=value.get("post_id"),
                                     from_id=sender.get("id"), from_name=sender.get("name"), message=message):
            return  # duplicate delivery
        mode = bot_mode()
        if mode == "off":
            storage.finish_comment(comment_id, status="skipped", detail="bot is off")
            return
        if not message:
            storage.finish_comment(comment_id, status="skipped", detail="comment has no text")
            return
        ctx = {"user_name": sender.get("name", ""), "user_id": sender.get("id", ""), "comment_id": comment_id,
               "post_id": value.get("post_id", ""), "page_name": page.get("name", "")}
        d = decide_reply(message, ctx)
        if not d["reply"]:
            failed = d["source"] == "ai" and "NO_REPLY" not in (d["error"] or "")
            storage.finish_comment(comment_id, source=d["source"], status="error" if failed else "skipped",
                                   detail=d["error"])
            return
        if mode != "live":
            storage.finish_comment(comment_id, source=d["source"], rule_id=d["rule_id"], reply=d["reply"],
                                   status="dry-run", detail="not sent: bot is in dry-run mode")
            return
        send_private_reply(page, comment_id, d["reply"])
        storage.finish_comment(comment_id, source=d["source"], rule_id=d["rule_id"], reply=d["reply"], status="sent")
        log.info("Private reply sent for comment %s (%s)", comment_id, d["source"])
    except Exception as e:  # noqa: BLE001 - background worker: record every failure
        log.exception("Processing comment %s failed", comment_id)
        try:
            storage.finish_comment(comment_id, status="error", detail=str(e))
        except Exception:
            pass


def handle_webhook(payload: dict) -> int:
    """Queue every new comment in a Page webhook payload. Returns how many were queued."""
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return 0
    queued = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value") or {}
            if change.get("field") == "feed" and v.get("item") == "comment" and v.get("verb") == "add" \
                    and v.get("comment_id"):
                _executor.submit(process_comment, str(entry.get("id")), v)
                queued += 1
    return queued
