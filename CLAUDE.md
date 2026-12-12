@STYLIST_BRIEF.md

## API contract
`docs/API.md` is the platform-neutral contract between any frontend and the backend (decided with
the user: Supabase email magic-link auth, clients talk only to the API, never the database).
Backend routes and Pydantic models must match it; contract changes go through a PR both sides approve.

## Commands (run from stylist-backend/; `make` lists them all)
- Install: `make install` (= `uv sync`)
- Lint + tests, same as CI: `make check`
- Auto-fix style: `make format`
- Run the API: `make api` (http://localhost:8000/docs); frontend against it: `make web-live`
- Try-on comparison: `make compare` / `make compare-google` / `make compare-openai` (real APIs, cost money)
