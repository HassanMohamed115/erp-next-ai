# Prime AI

AI assistant inside ERPNext Desk. It acts with the logged-in user's own permissions, and changes a
record only after that user approves the proposal.

## Set up

1. The assistant runs on Claude Sonnet 5.6. Create an Anthropic API key and put it in the server config, never in
   the browser or in Git:
   - local Docker: `ANTHROPIC_API_KEY=...` in `docker-dev/.env`, then `docker compose up -d`
   - server: `anthropic_api_key` in `site_config.json`
2. The assistant is on after installation, for System Managers only. Open **AI Settings** to add roles, review the
   record types, or turn it off.

On a server, add `"workers": {"ai": {"timeout": 900}}` to `common_site_config.json` and run a worker for
the `ai` queue. Without it, requests use the `long` queue.

**Updating a server that used OpenAI**: add `anthropic_api_key` before the update, or set `prime_ai_model` to
`openai` to stay on it. Run `bench migrate` as usual.

## Switching the model

Set `prime_ai_model` in `site_config.json` (local Docker: `PRIME_AI_MODEL` in `.env`, then
`docker compose up -d`). Only the key of the model in use is needed.

| Value | Model | Key |
|---|---|---|
| `claude-sonnet` (default) | Claude Sonnet 5.6 | `anthropic_api_key` |
| `claude-opus` | Claude Opus 5.6: stronger, twice the price, needs 30-day data retention at Anthropic | `anthropic_api_key` |
| `openai` | GPT-6.2 Sol | `openai_api_key` |

The next request uses the new model, in existing chats as well. The earlier messages of a continued chat are
then sent to the new provider. **AI Usage Log** shows which model answered. If the assistant says it is not set
up correctly, **Error Log** names the missing key or the wrong value.

## How a change is saved

1. The AI calls `propose_create` or `propose_update`. These only build a preview; they cannot save.
2. The user sees a card with every value, old and new, and what approving will cause.
3. **Approve** runs the stored proposal once, with the user's permissions checked again. **Edit** opens the
   normal form pre-filled. **Reject** closes it. Proposals expire, and only the same user can decide.

Every proposal and decision is kept in **AI Action**; every model call and its cost in **AI Usage Log**.

## Common changes

- **Another record type**: add a row in AI Settings. If its form has rules that exist only in a client
  script, repeat them in `rules.py`, because the assistant saves on the server.
- **Another model**: add it to `prime_ai/model_config.py`, including its prices. No screen shows or changes it.
- **Another AI company**: install its LangChain package and add a function next to `claude` and `openai` in
  `agent/providers.py`. Check how it reports refusals, cut-off answers and token counts.
- **A tool's description or arguments**: older Claude chats then lose the private reasoning behind earlier answers.
  The messages themselves stay.

## With Prime UI

This app owns the assistant: one full page at `/app/ai-assistant` and its button in the top bar. It works on
its own. When `prime_ui` is installed, that app makes the page the home screen, adds a sidebar link and restyles
the `.prime-ai` classes. The page redraws its text on the `pui:language` event. Neither app requires the other.

The page knows which record or list the user came from, so "this invoice" works after leaving the invoice.

## Code map

| Path | Purpose |
|---|---|
| `model_config.py` | The models to choose from, the default, and their prices |
| `policy.py` | What the assistant may touch: blocked types, allowed lists, budget |
| `tools/` | The only functions the AI can call |
| `rules.py` | Form rules and side effects of this company's record types |
| `actions.py` | Approval of proposals: locking, expiry, saving once |
| `agent/` | Conversation loop and the model connection. The only folder that may import LangChain |
| `api.py` | Endpoints used by the assistant page |
| `tests/` | Run with `bench --site <test site> run-tests --app prime_ai`. Use a throwaway site: the tests save records |
