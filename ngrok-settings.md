# ngrok settings (public HTTPS for local testing)

Meta sends webhooks only to a public **https** URL with a valid certificate. While the server runs on your PC, expose it with a tunnel.
In production, use your own domain behind a reverse proxy with TLS instead, and skip this file.

1. Sign up at <https://dashboard.ngrok.com/signup> and install ngrok (`winget install ngrok.ngrok`).
2. Copy your authtoken from **Getting Started → Your Authtoken** and run once:
   `ngrok config add-authtoken <token>`
3. Claim your free static domain: **Domains** (Universal Gateway → Domains) → it looks like `something.ngrok-free.app`.
   With a static domain, the URL stays the same and you don’t need to re-register the webhook every time.
4. Start the app (`python app.py`), then:
   `ngrok http --url=something.ngrok-free.app 5000`
5. `.env`: `PUBLIC_BASE_URL=https://something.ngrok-free.app`, restart the app.
6. Open the admin UI **through that URL** (`https://something.ngrok-free.app`), so that the login cookie and the Facebook redirect use the same address,
   then go on with `facebook-settings.md` step 4.
