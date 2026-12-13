# OpenAI (and OpenAI-compatible APIs) settings

Used by an AI connection created from the preset **“OpenAI / any OpenAI-compatible API”** (engine **http**).

## OpenAI
1. <https://platform.openai.com/> → **Billing**: add credits.
2. **API keys** → **Create new secret key**.
3. `.env`: `OPENAI_API_KEY=sk-...`, restart the server. The connection’s API key field is `${OPENAI_API_KEY}`.
4. Set **Model** to a model your account can use.

## Other OpenAI-compatible services
Same preset; change **URL**, **Model** and the key variable (add it to `.env` and write `${NAME}` in the API key field):
| Service | URL |
|---|---|
| Groq | `https://api.groq.com/openai/v1/chat/completions` |
| Mistral | `https://api.mistral.ai/v1/chat/completions` |
| OpenRouter | `https://openrouter.ai/api/v1/chat/completions` |
| DeepSeek | `https://api.deepseek.com/chat/completions` |
| LM Studio (local) | `http://localhost:1234/v1/chat/completions` |
| Ollama (local) | `http://localhost:11434/v1/chat/completions`, see the “Ollama” preset; install from <https://ollama.com> and run `ollama pull <model>` |

The reply path stays `choices.0.message.content`.
