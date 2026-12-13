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

## Facebook comment bot (Admin → Facebook bot, `/facebook/`)
When someone comments on a post of your Facebook page, the bot answers them with a **private reply in Messenger**:
1. Meta calls `POST /webhooks` (public; signature checked with `META_APP_SECRET`; `GET /webhooks` answers Meta's verification with `WEBHOOK_VERIFY_TOKEN`).
2. The comment is checked against the **rules table** (included words, any/all, excluded words, response), top to bottom; the first match's response is sent.
3. If no rule matches and the AI fallback is on, the selected **AI connection** writes the reply, with `ai-rules.txt` as its instructions (`NO_REPLY` = send nothing).
4. Each comment is handled once (Meta retries are ignored) and is listed under *Recent comments*.

Modes: **Off**, **Dry run** (default: decide and log, send nothing), **Live**.

AI connections are configured in the UI: engine `anthropic` (Claude via the official SDK) or `http` (any JSON API with a request template and a reply path).
Presets: Anthropic, OpenAI-compatible (OpenAI, Groq, Mistral, OpenRouter, LM Studio...), Gemini, Ollama, custom agent. API keys can be written as `${ENV_VAR}` to read them from `.env`.

Data (rules, AI connections, connected page token, comment log) is in `data/bot.db` (SQLite, not in git). Code: `bot/` (`routes.py`, `facebook.py`, `matcher.py`, `ai.py`, `storage.py`) and `static/facebook/`.

Setup on other systems:
- `facebook-settings.md`: Meta app, permissions, webhook, App Review
- `ngrok-settings.md`: public HTTPS URL for local testing
- `anthropic-settings.md`, `openai-settings.md`, `google-gemini-settings.md`, `custom-ai-agent-settings.md`: AI providers
