# litellm-proxy

LiteLLM proxy that routes Claude Code to the enterprise/proprietary Claude model.

Claude Code talks the **Anthropic Messages API**, so we use LiteLLM's **unified
endpoint** (`POST /v1/messages`) and point `ANTHROPIC_BASE_URL` at the proxy
**root** (no `/v1` suffix — Claude Code appends the path itself).

## Configure

Edit [`config.yaml`](config.yaml) and fill in the three `<...>` placeholders:

- `model: anthropic/<enterprise-...-model-id>` — the upstream model id.
- `api_base: https://<enterprise-claude-endpoint>` — the **upstream** endpoint
  LiteLLM calls (NOT the proxy URL Claude Code uses).

Provide secrets via env (compose/`.env` locally, Secrets Manager on AWS):

- `LITELLM_MASTER_KEY` — the key Claude Code sends (Bearer). Must equal the
  `ANTHROPIC_AUTH_TOKEN` the backend sets on each `claude` process.
- `ENTERPRISE_CLAUDE_API_KEY` — credential LiteLLM uses upstream.

## Gotchas (verified)

- Both `claude-main` **and** `claude-haiku` must exist in `model_list`, or
  Claude Code's background calls 404. If only one upstream model exists, point
  both at it.
- If the upstream `api_base` already ends in the messages path, set
  `LITELLM_ANTHROPIC_DISABLE_URL_SUFFIX=true` to avoid `/v1/messages/v1/messages`.
- If the upstream is Bedrock/Vertex-backed (not native Anthropic), set
  `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1` on the `claude` env.
- **Pin** the image away from `1.82.7` / `1.82.8` (malware).

## Smoke test

```bash
curl -sS http://localhost:4000/v1/messages \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
  -H "anthropic-version: 2023-06-01" \
  -H "content-type: application/json" \
  -d '{"model":"claude-main","max_tokens":16,"messages":[{"role":"user","content":"ping"}]}'
# repeat with "model":"claude-haiku"
```
Expect HTTP 200 + an Anthropic-shaped response. The backend runs this exact
check at `/readyz` and before spawning any session.
