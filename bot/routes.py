"""Flask routes: public Meta webhook, Facebook Login (connect page), and the admin API of the bot."""
import hashlib
import hmac
import json
import logging
import secrets
from urllib.parse import quote

from flask import Blueprint, jsonify, redirect, request, session, url_for

from . import ai, facebook as fb, storage

log = logging.getLogger("webhooks")
bp = Blueprint("bot", __name__)


@bp.before_request
def require_json_for_api_writes():
    # Same-site cookie + JSON-only writes: a cross-site form cannot call these endpoints.
    if request.path.startswith("/api/") and request.method in ("POST", "PUT", "DELETE") and not request.is_json:
        return jsonify(error="Content-Type must be application/json"), 415
    return None


# ---------------- Meta webhook (public) ----------------

@bp.get("/webhooks")
def webhooks_verify():
    """Verification request sent by Meta when the webhook callback is registered."""
    mode = request.args.get("hub.mode", "")
    token = request.args.get("hub.verify_token", "")
    challenge = request.args.get("hub.challenge", "")
    if mode == "subscribe" and fb.WEBHOOK_VERIFY_TOKEN and hmac.compare_digest(
            token.encode(), fb.WEBHOOK_VERIFY_TOKEN.encode()):
        return challenge, 200, {"Content-Type": "text/plain"}
    return "Verification failed", 403


@bp.post("/webhooks")
def webhooks_event():
    """Event notification from Meta, signed with the app secret. Comments are processed in the background."""
    body = request.get_data()  # raw bytes, needed for the signature check
    if fb.META_APP_SECRET:
        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(fb.META_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature.encode(), expected.encode()):
            log.warning("Webhook rejected: invalid X-Hub-Signature-256")
            return "Invalid signature", 403
    else:
        log.warning("META_APP_SECRET is not set: webhook signature is NOT verified")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        return "Bad JSON", 400
    queued = fb.handle_webhook(payload)
    log.info("Webhook event: object=%s, comments queued=%d", payload.get("object"), queued)
    return "EVENT_RECEIVED", 200  # answer fast, or Meta retries


# ---------------- Facebook Login: connect a page (admin only) ----------------

def _redirect_uri() -> str:
    if fb.PUBLIC_BASE_URL:
        return fb.PUBLIC_BASE_URL + "/facebook/callback"
    return url_for("bot.facebook_callback", _external=True)


@bp.get("/facebook/connect")
def facebook_connect():
    if not fb.META_APP_ID or not fb.META_APP_SECRET:
        return redirect("/facebook/?error=" + quote("META_APP_ID and META_APP_SECRET must be set in .env"))
    state = secrets.token_urlsafe(24)
    session["fb_oauth_state"] = state
    return redirect(fb.oauth_dialog_url(_redirect_uri(), state))


@bp.get("/facebook/callback")
def facebook_callback():
    expected = session.pop("fb_oauth_state", None)
    if request.args.get("error"):
        msg = request.args.get("error_description") or request.args.get("error")
        return redirect("/facebook/?error=" + quote(msg))
    if not expected or not hmac.compare_digest(expected, request.args.get("state", "")):
        return redirect("/facebook/?error=" + quote("Invalid OAuth state, try again"))
    try:
        user_token = fb.exchange_code(request.args.get("code", ""), _redirect_uri())
        me = fb.graph_get("me", fields="name", access_token=user_token)
        pages = [p for p in fb.list_user_pages(user_token) if p.get("access_token")]
    except fb.GraphError as e:
        return redirect("/facebook/?error=" + quote(str(e)))
    # Page tokens stay on the server (DB), never in the cookie.
    storage.set_setting("fb_user_name", me.get("name", ""))
    storage.set_setting("fb_pages_pending", json.dumps(
        [{"id": p["id"], "name": p["name"], "token": p["access_token"], "tasks": p.get("tasks", [])} for p in pages]))
    if len(pages) == 1:
        try:
            _select_page(pages[0]["id"])
        except fb.GraphError as e:
            return redirect("/facebook/?error=" + quote(f"Page selected, but subscribing failed: {e}"))
        return redirect("/facebook/?connected=1")
    return redirect("/facebook/?choose=1")


def _select_page(page_id: str) -> dict:
    pending = json.loads(storage.get_setting("fb_pages_pending", "[]"))
    page = next((p for p in pending if p["id"] == page_id), None)
    if not page:
        raise LookupError("Page not found; connect with Facebook again")
    storage.set_setting("fb_page_id", page["id"])
    storage.set_setting("fb_page_name", page["name"])
    storage.set_setting("fb_page_token", page["token"])
    fb.subscribe_page(page)
    return page


# ---------------- admin API: Facebook ----------------

@bp.get("/api/facebook/status")
def facebook_status():
    page = fb.current_page()
    st = {
        "graphVersion": fb.GRAPH_VERSION,
        "appId": fb.META_APP_ID,
        "appIdSet": bool(fb.META_APP_ID),
        "appSecretSet": bool(fb.META_APP_SECRET),
        "verifyTokenSet": bool(fb.WEBHOOK_VERIFY_TOKEN),
        "publicBaseUrl": fb.PUBLIC_BASE_URL,
        "callbackUrl": (fb.PUBLIC_BASE_URL or request.host_url.rstrip("/")) + "/webhooks",
        "redirectUri": _redirect_uri(),
        "scopes": fb.OAUTH_SCOPES,
        "userName": storage.get_setting("fb_user_name", ""),
        "page": {"id": page["id"], "name": page["name"], "source": page["source"]} if page else None,
        "pendingPages": [{"id": p["id"], "name": p["name"], "tasks": p.get("tasks", [])}
                         for p in json.loads(storage.get_setting("fb_pages_pending", "[]"))],
        "pageSubscribed": None,
        "appWebhook": None,
        "errors": [],
    }
    if page:
        try:
            subs = fb.page_subscriptions(page)
            mine = next((s for s in subs if str(s.get("id")) == fb.META_APP_ID), None) if fb.META_APP_ID else None
            st["pageSubscribed"] = bool(mine and "feed" in mine.get("subscribed_fields", []))
        except fb.GraphError as e:
            st["errors"].append(f"Page subscription check: {e}")
    if st["appIdSet"] and st["appSecretSet"]:
        try:
            pg = next((s for s in fb.app_webhook_subscriptions() if s.get("object") == "page"), None)
            st["appWebhook"] = {
                "callbackUrl": pg.get("callback_url"),
                "active": pg.get("active"),
                "fields": [f.get("name") for f in pg.get("fields", [])],
            } if pg else None
        except fb.GraphError as e:
            st["errors"].append(f"App webhook check: {e}")
    return jsonify(st)


@bp.post("/api/facebook/page")
def facebook_select_page():
    try:
        page = _select_page(str((request.get_json() or {}).get("pageId", "")))
    except LookupError as e:
        return jsonify(error=str(e)), 404
    except fb.GraphError as e:
        return jsonify(error=f"Page saved, but subscribing it to webhooks failed: {e}"), 502
    return jsonify(id=page["id"], name=page["name"])


@bp.post("/api/facebook/subscribe")
def facebook_subscribe():
    page = fb.current_page()
    if not page:
        return jsonify(error="No page connected"), 400
    try:
        return jsonify(fb.subscribe_page(page))
    except fb.GraphError as e:
        return jsonify(error=str(e)), 502


@bp.post("/api/facebook/register-webhook")
def facebook_register_webhook():
    if not fb.PUBLIC_BASE_URL.startswith("https://"):
        return jsonify(error="Set PUBLIC_BASE_URL in .env to your public https:// address first"), 400
    if not (fb.META_APP_ID and fb.META_APP_SECRET and fb.WEBHOOK_VERIFY_TOKEN):
        return jsonify(error="META_APP_ID, META_APP_SECRET and WEBHOOK_VERIFY_TOKEN must be set in .env"), 400
    try:
        return jsonify(fb.register_app_webhook(fb.PUBLIC_BASE_URL + "/webhooks"))
    except fb.GraphError as e:
        return jsonify(error=str(e)), 502


@bp.post("/api/facebook/disconnect")
def facebook_disconnect():
    page = fb.current_page()
    if page and page["source"] == "oauth" and (request.get_json() or {}).get("unsubscribe"):
        try:
            fb.unsubscribe_page(page)
        except fb.GraphError as e:
            log.warning("Unsubscribe failed: %s", e)
    for k in ("fb_page_id", "fb_page_name", "fb_page_token", "fb_pages_pending", "fb_user_name"):
        storage.set_setting(k, None)
    return jsonify(ok=True)


# ---------------- admin API: bot settings, rules, log ----------------

@bp.get("/api/bot/settings")
def get_settings():
    return jsonify(mode=fb.bot_mode(), aiEnabled=storage.get_setting("ai_enabled", "0") == "1",
                   aiProfileId=storage.get_setting("ai_profile_id"))


@bp.put("/api/bot/settings")
def put_settings():
    data = request.get_json() or {}
    if "mode" in data:
        if data["mode"] not in ("off", "dry-run", "live"):
            return jsonify(error="mode must be off, dry-run or live"), 400
        storage.set_setting("bot_mode", data["mode"])
    if "aiEnabled" in data:
        storage.set_setting("ai_enabled", "1" if data["aiEnabled"] else "0")
    if "aiProfileId" in data:
        pid = data["aiProfileId"]
        if pid and not storage.get_profile(pid):
            return jsonify(error="Unknown AI connection"), 404
        storage.set_setting("ai_profile_id", pid or None)
    return get_settings()


@bp.get("/api/bot/rules")
def get_rules():
    return jsonify(storage.list_rules())


@bp.post("/api/bot/rules")
def post_rule():
    try:
        return jsonify(storage.create_rule(request.get_json() or {})), 201
    except ValueError as e:
        return jsonify(error=str(e)), 400


@bp.put("/api/bot/rules/<int:rule_id>")
def put_rule(rule_id):
    try:
        rule = storage.update_rule(rule_id, request.get_json() or {})
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(rule) if rule else (jsonify(error="Not found"), 404)


@bp.delete("/api/bot/rules/<int:rule_id>")
def del_rule(rule_id):
    return ("", 204) if storage.delete_rule(rule_id) else (jsonify(error="Not found"), 404)


@bp.post("/api/bot/rules/reorder")
def reorder_rules():
    ids = (request.get_json() or {}).get("ids", [])
    storage.reorder_rules([int(i) for i in ids])
    return jsonify(storage.list_rules())


@bp.post("/api/bot/test")
def test_message():
    """Dry run of the decision for a sample comment: which rule matches, or what the AI answers."""
    data = request.get_json() or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify(error="message is required"), 400
    page = fb.current_page()
    ctx = {"user_name": data.get("userName") or "Test User", "user_id": "test", "comment_id": "test",
           "post_id": "test", "page_name": page["name"] if page else ""}
    return jsonify(fb.decide_reply(message, ctx))


@bp.get("/api/bot/log")
def get_log():
    return jsonify(storage.recent_comments(int(request.args.get("limit", 50))))


# ---------------- admin API: AI connections ----------------

def _profile_out(p: dict) -> dict:
    return {"id": p["id"], "name": p["name"], "config": ai.public_config(p["config"])}


@bp.get("/api/bot/ai")
def get_ai():
    return jsonify(
        profiles=[_profile_out(p) for p in storage.list_profiles()],
        presets={k: v for k, v in ai.PRESETS.items()},
        rulesFile=ai.RULES_FILE,
    )


@bp.post("/api/bot/ai/profiles")
def save_ai_profile():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    cfg = data.get("config") or {}
    if not name:
        return jsonify(error="name is required"), 400
    if cfg.get("engine") not in ("anthropic", "http"):
        return jsonify(error="engine must be anthropic or http"), 400
    for key in ("headers", "body"):
        if isinstance(cfg.get(key), str):
            try:
                cfg[key] = json.loads(cfg[key] or "{}")
            except ValueError as e:
                return jsonify(error=f"{key} is not valid JSON: {e}"), 400
    cfg.pop("api_key_set", None)
    pid = data.get("id")
    if pid and not cfg.get("api_key"):
        old = storage.get_profile(pid)
        if old and not data.get("clearApiKey"):
            cfg["api_key"] = old["config"].get("api_key", "")  # blank field = keep the stored key
    return jsonify(_profile_out(storage.save_profile(pid, name, cfg)))


@bp.delete("/api/bot/ai/profiles/<int:profile_id>")
def delete_ai_profile(profile_id):
    if storage.get_setting("ai_profile_id") == str(profile_id):
        storage.set_setting("ai_profile_id", None)
    return ("", 204) if storage.delete_profile(profile_id) else (jsonify(error="Not found"), 404)


@bp.post("/api/bot/ai/profiles/<int:profile_id>/test")
def test_ai_profile(profile_id):
    p = storage.get_profile(profile_id)
    if not p:
        return jsonify(error="Not found"), 404
    data = request.get_json() or {}
    try:
        reply = ai.generate_reply(p, data.get("message") or "Hello! How much does it cost?",
                                  {"user_name": data.get("userName") or "Test User"})
    except ai.AIError as e:
        return jsonify(error=str(e)), 502
    return jsonify(reply=reply, noReply=reply is None)


@bp.get("/api/bot/ai/rules")
def get_ai_rules():
    return jsonify(text=ai.read_rules(), file=ai.RULES_FILE)


@bp.put("/api/bot/ai/rules")
def put_ai_rules():
    ai.write_rules((request.get_json() or {}).get("text", ""))
    return jsonify(ok=True)
