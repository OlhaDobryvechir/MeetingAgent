# Custom AI agent settings

Any other AI service or your own agent (n8n, Make, LangChain service, a cloud function…) can answer comments, if it has an HTTP endpoint that
takes JSON and returns JSON (or plain text). Use the preset **“Custom agent / webhook”** (engine **http**).

## What the bot sends
`POST <URL>` with the headers and JSON body from the connection form. Default body:
```json
{
  "rules": "<contents of ai-rules.txt>",
  "message": "<comment text>",
  "user": {"id": "<commenter id>", "name": "<commenter name>"},
  "context": {"comment_id": "...", "post_id": "...", "page": "<page name>"}
}
```
Change it freely; available placeholders: `{{system}}`, `{{message}}`, `{{prompt}}`, `{{user_name}}`, `{{user_id}}`, `{{comment_id}}`,
`{{post_id}}`, `{{page_name}}`, `{{model}}`, `{{api_key}}`, `{{max_tokens}}`.

## What it must return
Within the timeout, a 2xx response. Default reply path `reply`, so for example:
```json
{"reply": "Hi Bob! Thanks for your comment…"}
```
Set **Reply path** to where the text is (dots and list indexes: `data.choices.0.text`), or empty if the response body is the plain text.
Return `NO_REPLY` as the text to send nothing.

## Secrets
Put the agent’s key into `.env` (`CUSTOM_AI_API_KEY=...`, or any name) and write `${CUSTOM_AI_API_KEY}` in the API key field; it is used where
`{{api_key}}` appears (default: `Authorization: Bearer {{api_key}}`).
