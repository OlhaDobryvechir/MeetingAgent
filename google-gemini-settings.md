# Google Gemini settings

Used by an AI connection created from the preset **“Google Gemini”** (engine **http**).

1. Open <https://aistudio.google.com/apikey> → **Create API key** (pick or create a Google Cloud project).
2. `.env`: `GEMINI_API_KEY=...`, restart the server. The connection’s API key field is `${GEMINI_API_KEY}`.
3. Set **Model** to a Gemini model available to your key (the model name is part of the URL through `{{model}}`).
4. For production volume, enable billing on the project in Google AI Studio.

The key is sent in the `x-goog-api-key` header; the reply path is `candidates.0.content.parts.0.text`.
