# AGENTS.md — rules for AI coding agents (Codex, ChatGPT, Claude, etc.)

Read `STYLIST_BRIEF.md` first: it describes the product, the architecture and the plan.
The backend lives in `stylist-backend/` (Python 3.12, managed with `uv`).
**`docs/API.md` is the contract between clients and the backend.** Backend routes and response
models must match it exactly; change it only via a PR that both frontend and backend agree on.

## Commands (run from `stylist-backend/`; `make` lists them all)
- Install: `make install` (= `uv sync`)
- Lint + tests, same as CI: `make check` (must pass before opening a PR)
- Auto-fix style: `make format`
- Run the API: `make api` (http://localhost:8000/docs); frontend against it: `make web-live`
- Never run `make compare*` or `make eval-critic*` in tests or CI: those call real, paid APIs.

## Hard rules
1. **Tests are offline.** Never call a real provider API (OpenAI, Google, Nebius, Linq) in tests.
   Fake the SDK client instead; see `tests/test_tryon_adapters.py` for the pattern.
2. **No secrets.** Never put API keys in code, tests, config.yaml or commits. Keys live in
   `stylist-backend/.env` (gitignored). Only `.env.example` (empty values) is committed.
3. **No photos of people.** Never commit, upload or generate test fixtures from real people's
   photos. `eval/people/`, `eval/garments/` and `eval/results/` are gitignored. In tests,
   create images in code with Pillow (e.g. `Image.new("RGB", (40, 80))`).
4. **Plug-and-play providers.** Business logic never imports a provider SDK. Every external
   service sits behind an interface (`typing.Protocol` in `base.py`) with one adapter file per
   provider, registered in `registry.py` and ordered in `config.yaml`. Adapters raise our errors
   (`ProviderTimeout`, `ProviderRejected`, `ProviderError`), never raw SDK errors.
5. **Don't guess APIs.** Check the provider's current docs (or the installed SDK source) for
   endpoints, parameters and model names. Note the date you checked in the adapter docstring.
6. **Images are normalized once at ingest** (`app/images.py`), not inside adapters.
7. **Small PRs.** One change per pull request, with a short description of what and why.
   `main` is protected: all changes go through pull requests.
8. **Ask before adding heavy dependencies or infrastructure** (Redis, queues, new databases).

## Gotchas
- The OpenAI SDK uses `httpx2`, not `httpx` (matters when constructing errors in tests).
- `asyncio_mode = "auto"` is on: async test functions need no decorator.
