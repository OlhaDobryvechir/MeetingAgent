# Anthropic (Claude) settings

Used by an AI connection with engine **anthropic** (Admin → Facebook bot → 4. AI fallback → preset “Anthropic Claude”).

## API key
The bot runs on a server, so it needs an API key:
1. Sign in to the Claude Console: <https://platform.claude.com/> (separate from a claude.ai account).
2. **Billing**: add credits.
3. **API keys** → **Create key**. Copy it.
4. Put it into `.env`: `ANTHROPIC_API_KEY=sk-ant-...` and restart the server.
   The connection’s *API key* field is `${ANTHROPIC_API_KEY}` by default, so the key is read from `.env`. You can also paste the key into the field;
   it is then stored in `data/bot.db` and never shown again in the UI.

For local testing without a key, you can sign in with the `ant` CLI instead: run `ant auth login`, then empty the *API key* field of the connection
**and** remove `ANTHROPIC_API_KEY` from `.env` (a set variable, even the mock value, wins over the sign-in).

## Connection settings
| Field | Default | Notes |
|---|---|---|
| Model | `claude-opus-5-5` | Other models: `claude-sonnet-5-5`, `claude-haiku-5-5` (cheaper and faster, good for short replies) |
| Effort | `low` | How much the model thinks. `low` fits short replies; raise it if answers need more reasoning |
| Max tokens | `16000` | Upper limit only; replies are short because of the rules in `ai-rules.txt` |
| Server-side refusal fallback | on | If the model declines a request, the Claude API retries it on a fallback model. Turn it off if you call Claude through a proxy or a cloud platform that does not support it |

Use **Test** next to the connection to check the key and the model.
