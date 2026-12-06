# Google Calendar month view (Flask)

Flask backend + static frontend. Pick a calendar, year and month; each day is a card listing its events, with buttons to delete events and add new ones (all-day, or with a start/end time).

## Setup
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
Put your Desktop app OAuth credentials in `.env` (see `.env.example`), along with the admin login (`ADMIN_USER`, `ADMIN_PASSWORD`) and a random `SECRET_KEY` for the session cookie.

## Run
```
python app.py
```
Open http://127.0.0.1:5000, log in, and pick **Calendar** from the admin menu. The first time you open the calendar, a browser window opens so you can sign in to Google and grant access; the token is then saved to `token.json`. `admin.html`, `/calendar/` and `/api/*` are only reachable after login.

If the OAuth consent screen is in **Testing** mode, add your Google account under *Test users*.
Delete `token.json` to sign in again (for example, after changing scopes).

## Meta webhooks (`/webhooks`)
Endpoint for [Graph API webhooks](https://developers.facebook.com/docs/graph-api/webhooks/getting-started). It is public (no login).
- `GET /webhooks` answers Meta's verification request: if `hub.mode=subscribe` and `hub.verify_token` equals `WEBHOOK_VERIFY_TOKEN`, it returns `hub.challenge`; otherwise 403.
- `POST /webhooks` receives event notifications, checks the `X-Hub-Signature-256` header against `META_APP_SECRET` (App Dashboard → Settings → Basic → App Secret), logs the payload and returns 200.

In the App Dashboard, set the Callback URL to `https://<your-domain>/webhooks` and the Verify Token to the value of `WEBHOOK_VERIFY_TOKEN`. Meta requires HTTPS with a valid (not self-signed) certificate, so put the app behind a reverse proxy with TLS, or a tunnel such as ngrok, for testing.
