"""Flask backend for a Google Calendar month viewer/editor.

Uses OAuth credentials of a *Desktop app* client (installed-app flow).
On first run a browser window opens for consent; the token is cached in token.json.
"""
import calendar as pycal
import os
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events.readonly",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
]

app = Flask(__name__, static_folder="static", static_url_path="")

_creds = None
_creds_lock = threading.Lock()


def get_credentials() -> Credentials:
    """Load cached credentials, refresh them, or run the desktop OAuth flow."""
    global _creds
    with _creds_lock:
        if _creds and _creds.valid:
            return _creds
        creds = None
        if os.path.exists(TOKEN_FILE):
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        if not creds or not creds.valid:
            client_id = os.environ.get("GOOGLE_CLIENT_ID")
            client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")
            if not client_id or not client_secret:
                raise RuntimeError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not set (see .env)")
            client_config = {
                "installed": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": ["http://localhost"],
                }
            }
            flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
            creds = flow.run_local_server(port=0, open_browser=True)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
        _creds = creds
        return creds


def service():
    return build("calendar", "v3", credentials=get_credentials(), cache_discovery=False)


def calendar_timezone(svc, calendar_id: str) -> str:
    try:
        return svc.calendarList().get(calendarId=calendar_id).execute().get("timeZone", "UTC")
    except HttpError:
        return "UTC"


def error_response(e: Exception):
    if isinstance(e, HttpError):
        return jsonify(error=e.reason or str(e)), e.resp.status
    return jsonify(error=str(e)), 500


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/calendars")
def list_calendars():
    try:
        items, page = [], None
        svc = service()
        while True:
            resp = svc.calendarList().list(pageToken=page).execute()
            items += resp.get("items", [])
            page = resp.get("nextPageToken")
            if not page:
                break
        cals = [
            {
                "id": c["id"],
                "summary": c.get("summaryOverride") or c.get("summary", c["id"]),
                "primary": c.get("primary", False),
                "accessRole": c.get("accessRole"),
                "color": c.get("backgroundColor"),
                "timeZone": c.get("timeZone"),
            }
            for c in items
        ]
        cals.sort(key=lambda c: (not c["primary"], c["summary"].lower()))
        return jsonify(cals)
    except Exception as e:
        return error_response(e)


@app.get("/api/events")
def list_events():
    try:
        year = int(request.args["year"])
        month = int(request.args["month"])
        calendar_id = request.args.get("calendarId", "primary")
    except (KeyError, ValueError):
        return jsonify(error="year and month are required integers"), 400
    if not 1 <= month <= 12:
        return jsonify(error="month must be 1..12"), 400

    try:
        svc = service()
        tz_name = calendar_timezone(svc, calendar_id)
        tz = ZoneInfo(tz_name)
        days_in_month = pycal.monthrange(year, month)[1]
        first = date(year, month, 1)
        last = date(year, month, days_in_month)
        time_min = datetime(year, month, 1, tzinfo=tz)
        time_max = datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=tz)

        events, page = [], None
        while True:
            resp = svc.events().list(
                calendarId=calendar_id,
                timeMin=time_min.isoformat(),
                timeMax=time_max.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                timeZone=tz_name,
                maxResults=2500,
                pageToken=page,
            ).execute()
            events += resp.get("items", [])
            page = resp.get("nextPageToken")
            if not page:
                break

        days = {(first + timedelta(days=i)).isoformat(): [] for i in range(days_in_month)}
        for ev in events:
            start, end = ev.get("start", {}), ev.get("end", {})
            all_day = "date" in start
            if all_day:
                s = date.fromisoformat(start["date"])
                e = date.fromisoformat(end.get("date", start["date"])) - timedelta(days=1)  # end is exclusive
                start_time = end_time = None
            else:
                sdt = datetime.fromisoformat(start["dateTime"]).astimezone(tz)
                edt = datetime.fromisoformat(end.get("dateTime", start["dateTime"])).astimezone(tz)
                s = sdt.date()
                # an event ending exactly at midnight does not occupy the next day
                e = (edt - timedelta(microseconds=1)).date() if edt > sdt else s
                start_time, end_time = sdt.strftime("%H:%M"), edt.strftime("%H:%M")
            item = {
                "id": ev["id"],
                "summary": ev.get("summary", "(no title)"),
                "description": ev.get("description", ""),
                "allDay": all_day,
                "start": start_time,
                "end": end_time,
                "htmlLink": ev.get("htmlLink"),
                "recurring": "recurringEventId" in ev,
            }
            d = max(s, first)
            while d <= min(e, last):
                days[d.isoformat()].append(item)
                d += timedelta(days=1)

        return jsonify(year=year, month=month, timeZone=tz_name, days=days)
    except Exception as e:
        return error_response(e)


@app.post("/api/events")
def create_event():
    data = request.get_json(silent=True) or {}
    calendar_id = data.get("calendarId", "primary")
    summary = (data.get("summary") or "").strip()
    day = data.get("date")
    start_t, end_t = data.get("start"), data.get("end")
    if not summary or not day:
        return jsonify(error="summary and date are required"), 400
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return jsonify(error="date must be YYYY-MM-DD"), 400

    try:
        svc = service()
        body = {"summary": summary}
        if data.get("description"):
            body["description"] = data["description"]
        if start_t:
            tz_name = calendar_timezone(svc, calendar_id)
            sdt = datetime.combine(d, datetime.strptime(start_t, "%H:%M").time())
            if end_t:
                edt = datetime.combine(d, datetime.strptime(end_t, "%H:%M").time())
                if edt <= sdt:
                    edt += timedelta(days=1)
            else:
                edt = sdt + timedelta(hours=1)
            body["start"] = {"dateTime": sdt.isoformat(), "timeZone": tz_name}
            body["end"] = {"dateTime": edt.isoformat(), "timeZone": tz_name}
        else:
            body["start"] = {"date": d.isoformat()}
            body["end"] = {"date": (d + timedelta(days=1)).isoformat()}
        ev = svc.events().insert(calendarId=calendar_id, body=body).execute()
        return jsonify(id=ev["id"]), 201
    except ValueError:
        return jsonify(error="time must be HH:MM"), 400
    except Exception as e:
        return error_response(e)


@app.delete("/api/events/<event_id>")
def delete_event(event_id):
    calendar_id = request.args.get("calendarId", "primary")
    try:
        service().events().delete(calendarId=calendar_id, eventId=event_id).execute()
        return "", 204
    except Exception as e:
        return error_response(e)


if __name__ == "__main__":
    # Authorize up front so the browser consent happens before the server starts.
    get_credentials()
    port = int(os.environ.get("PORT", 5000))
    print(f"Open http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
