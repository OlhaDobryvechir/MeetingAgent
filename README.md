# Google Calendar month view (Flask)

Flask backend + static frontend. Pick a calendar, year and month; each day is a card listing its events, with buttons to delete events and add new ones (all-day, or with a start/end time).

## Setup
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
Put your Desktop app OAuth credentials in `.env` (see `.env.example`).

## Run
```
python app.py
```
The first time you run it, a browser window opens so you can sign in to Google and grant access. The token is then saved to `token.json`. After that, open http://127.0.0.1:5000.

If the OAuth consent screen is in **Testing** mode, add your Google account under *Test users*.
Delete `token.json` to sign in again (for example, after changing scopes).
