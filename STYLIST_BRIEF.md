# Stylist — Project Brief for the Coding Assistant

> Paste this whole file into your coding assistant at the start of a session, or save it in the repo root as `AGENTS.md` / `CLAUDE.md` so it's read automatically.

---

## 1. The scenario (read this first)

I'm competing in **Merry Shipmas**, an AI hackathon run by NERDCONF in San Francisco.

- **In-person kickoff:** Saturday, Dec 12, 2026, 10:00–18:00 (Frontier Tower, SF)
- **Online build period:** until **Saturday, Dec 19, 2026, 11:59 PM PT** (submission deadline)
- **The challenge:** build something with AI, ship it, and **get real first users within 7 days**
- **Sponsors:** OpenAI, Nebius, Lovable, Linq, Fetch.ai (also Shelled AI, Luxor)
- **Prizes:** 1st $1,000 and 2nd $500 in Nebius Token Factory credits; every builder gets $100 in OpenAI API credits

**I want to win.** Judges will care most about:
1. **Real users** using it (people styled, outfits created, people who came back)
2. A **live demo that works** without failing
3. **Sponsor tools used for real jobs**, not added for show
4. A clear story of why this is different

**Today is Mon Dec 7.** I have a prep week (Dec 7–11) to get each piece working once, then the build week (Dec 12–19).

---

## 2. The product

**Stylist is an AI stylist you text.** You tell it the occasion; it picks outfits, shows you wearing them (try-on photo of *you*), explains whether each look works, and gives buy links with a total price.

- Main channel: **iMessage** (via Linq). Backup channel: **website** (built in Lovable).
- Same Stylist, same memory on both channels.
- **Differentiator — community:** friends vote on looks in a group chat (Version 2). Personal agents like Meta's Muse know *you*; Stylist knows *your people*.
- Pitch line: *"A personal stylist you text. It knows the occasion, shops for you, and shows you there."*

---

## 3. Version 1 — build ONLY this first

**Rule: nothing from Version 2 starts until a friend can text Stylist and get a try-on photo back.**

### User flow (Version 1)
1. New user texts Stylist → gets onboarding: *"Text me a full-body photo once, and I'll keep it ready for any event."* (If photos can't be received over Linq, reply with a link to a one-time upload page on the website.)
2. User texts: *"Christmas party Saturday, cozy, under $100"*
3. **< 2 seconds:** *"On it! Finding cozy party looks under $100 🎄"*
4. **Within seconds:** 3 outfit ideas as text, with item names, prices, buy links, and **total price** per outfit
5. **As each finishes:** try-on photo of the user in each outfit + the Critic's one-line verdict and one fix
6. User texts *"save this"* / reacts ❤️ → look saved to **My looks** and items added to their **cart**

### Architecture (Version 1)

```
 iMessage ──► Linq ──(webhook)──┐
                                ├──► Python backend (FastAPI + OpenAI Agents SDK)
 Website ──► Lovable ──(API)────┘         │
  (landing, photo upload, my looks)       │  Stylist agent + 3 tools:
                                          ├── search_catalog → products table
                                          ├── try_on         → image model (swappable)
                                          └── judge_outfit   → Critic (swappable, with fallback)
                                          │
                                   Database (shared by website + backend)
                                   users/profile · products · looks · cart_items · jobs
```

---

## 4. Tech stack

| Layer | Tool | Notes |
|---|---|---|
| Frontend (already started) | **Lovable** | Landing page, photo upload + sizes, "My looks", cart, backup web chat. Hosted by Lovable. |
| Database + file storage | **Lovable's built-in backend** | Shared by website and Python backend. Confirm how the Python backend connects (connection string / API keys) before building on it. Body photos in **private** storage. |
| Backend | **Python 3.11+, FastAPI, OpenAI Agents SDK**, Docker | Runs on a **Nebius CPU VM** (fallback: Render/Railway). |
| Agent brains | **OpenAI models** via the Agents SDK | Stylist uses a capable model; cheaper/faster model where possible. |
| Try-on | **Swappable** — test both: **OpenAI GPT Image 2.5 (Sunburst / Flare)** and **Google Vertex AI Virtual Try-On** | Fallback: FASHN API. Pick the winner after today's head-to-head. |
| Critic | **Nebius Token Factory vision model** (OpenAI-compatible API) | Automatic fallback to an OpenAI vision model. |
| iMessage | **Linq API + webhooks** | Free Hobbyist tier = up to 20 contacts. Overflow users → website. |

**Do not guess any API's endpoints, parameters, or model names.** Check each provider's current docs and confirm with me before writing integration code.

---

## 5. Key design decisions (non-negotiable)

### 5.1 Async pipeline
- `POST /webhooks/linq` must **return 200 immediately**. Ignore duplicate message IDs (webhook retries).
- Start the styling job in the background (`asyncio.create_task` is enough for the hackathon; no Redis/Celery).
- Background job order: send "On it!" → Stylist builds style brief → `search_catalog` → **send outfit text + links + total price** → `try_on` + `judge_outfit` for all outfits **in parallel** → **send each look as it finishes** (`asyncio.as_completed`).
- Guards: timeout on every external call; skip an outfit that fails; never crash the job; one job per user at a time ("Still working on your last request!").

### 5.2 Plug-and-play providers (REQUIRED architecture)
This is a real product in the making, and models change every few months. **Every external service sits behind an abstraction.** Business logic (agents, jobs, routes) never imports a provider SDK directly — it only calls our interfaces.

**The pattern: interface → adapters → registry → config**
- **Interface** (`base.py`): a Python `Protocol` (or ABC) plus Pydantic request/result models. This is the contract.
- **Adapter** (one file per provider): translates our standard request into that provider's API and its answer back into our standard result. Nothing provider-specific leaks out.
- **Registry** (`registry.py`): maps a provider name to its adapter.
- **Config** (`config.yaml` + env vars): chooses the order (first = main, the rest = fallbacks), timeouts and model names. **Swapping or adding a provider = one new adapter file + one config line. No other code changes.**

**Abstractions to build:**

| Interface | Method | Adapters now | Later |
|---|---|---|---|
| `TryOnProvider` | `run(TryOnRequest) -> TryOnResult` | `openai_sunburst`, `openai_flare`, `google_vto` | `fashn`, aggregator models (fal, Replicate, OpenRouter) |
| `CriticProvider` | `judge(CriticRequest) -> CriticResult` | `nebius`, `openai` | any vision model |
| `MessagingChannel` | `send_text()`, `send_image()`, `parse_incoming()` | `linq`, `web` | WhatsApp, Twilio |
| `ProductSource` | `search(ProductQuery) -> list[Product]` | `catalog` (our DB) | live search, store APIs |
| LLM for agents | Agents SDK model setting | OpenAI | others via LiteLLM |

**Try-on contract (example):**
```python
class TryOnRequest(BaseModel):
    person_image: str              # URL or storage path
    garments: list[str]            # one or more garment images
    scene: str | None = None       # optional, e.g. "evening wedding, string lights"

class TryOnResult(BaseModel):
    image: str
    provider: str
    seconds: float
    cost_usd: float | None = None

class TryOnProvider(Protocol):
    name: str
    capabilities: set[str]         # e.g. {"multi_garment", "scene", "mask"}
    async def run(self, req: TryOnRequest) -> TryOnResult: ...
```

**Capabilities:** each adapter declares what it can do. The caller adapts: no `multi_garment` → call once per garment; no `scene` → run a separate scene step afterwards (or skip it).

**Shared behavior (written once, in a router, not in each adapter):**
- **Fallback chain:** try providers in configured order, with a timeout each; on error or invalid output, try the next; if all fail, degrade gracefully (send outfits without try-on or without scores — never crash the job).
- **Logging:** record provider name, time, cost and success/failure on every call; store the provider name on every look and score.
- **Cost tracking** per provider and per request.
- **Errors:** adapters raise our own error types (`ProviderTimeout`, `ProviderRejected`, `ProviderError`), never raw SDK errors.

**Testing harness (`scripts/compare_providers.py`):**
- A fixed test set: 10–20 person photos (with consent) × a few outfits, stored in `eval/`.
- One command runs every registered provider on the whole set and saves outputs.
- Scores: time, cost, failure rate, plus the Critic's "same person? same garment?" check.
- Writes a results table (CSV + a simple HTML side-by-side page for human picks).

**Privacy per provider:** before sending users' photos to a provider, check its data-retention and training policy; record it in the adapter's docstring.

**Scope for this week:** the interfaces, registry, config, router, the adapters listed under "now", and the comparison harness. More adapters, A/B testing and cost dashboards come after the hackathon.

**Critic specifics:** ordered config list (base URL, model, API key env var), same prompt for every provider, output validated against the schema in 5.3.

### 5.3 Critic output (validated with Pydantic)
```json
{"scores": {"occasion_fit": 0, "color_harmony": 0, "cohesion": 0, "practicality": 0, "polish": 0},
 "score": 0, "reason": "one specific, friendly sentence", "one_fix": "one concrete swap", "person_changed": false}
```
- Weights: occasion_fit 35%, color_harmony 20%, cohesion 20%, practicality 15%, polish 10%. **Compute the total in code.**
- Score anchors: 9–10 wear as is; 7–8 strong with one tweak; 5–6 misses something; 3–4 wrong for occasion; 1–2 clashes.
- **Never comment on the person's body, weight, skin, age or attractiveness** — only the clothes.
- Low temperature (~0.2). Same prompt for every provider. Log `judged_by`.

### 5.4 Product catalog (not live web search)
- 50–100 real products from 1–2 stores with **clean product photos** (garment on plain background). Prefer Shopify-based stores (cart links possible later).
- Shopper = `search_catalog(occasion, budget, sizes, colors, category)` over the products table.
- A model alone cannot find products; never let it invent products, prices or links.

### 5.5 Memory
- **Long-term:** a short **style profile** per user (sizes, style words, colors loved/avoided, budget) loaded into the Stylist's context on every request.
- **Short-term:** Agents SDK sessions per user.
- Keep the profile short; latest preference wins.

### 5.6 Privacy
- Body photos private; text **"delete my photo"** deletes it. No photos or personal data in logs. No secrets in code (use env vars).

---

## 6. Data model (Version 1)

| Table | Key fields |
|---|---|
| `users` | id, phone, created_at, sizes (top/bottom/shoes), style_profile (text), photo_path |
| `products` | id, name, store, category, colors[], occasion_tags[], price, sizes[], image_url, buy_url, checked_at |
| `jobs` | id, user_id, channel, request_text, status, created_at |
| `looks` | id, user_id, job_id, product_ids[], total_price, tryon_image_path, critic_json, saved (bool) |
| `cart_items` | id, user_id, product_id, size, look_id, added_at |
| `processed_messages` | message_id (for webhook de-duplication) |

---

## 7. API (backend)

| Method + path | Purpose |
|---|---|
| `POST /webhooks/linq` | Incoming iMessage; returns 200 at once; starts job |
| `POST /api/style` | Web chat request → returns `job_id` |
| `GET /api/jobs/{id}` | Job status + looks so far (or the web app reads `looks` rows directly) |
| `POST /api/photo` | Upload/replace full-body photo (validate: one full-body person) |
| `DELETE /api/photo` | Delete photo |
| `GET /api/looks`, `POST /api/looks/{id}/save` | My looks |
| `GET /api/cart`, `POST /api/cart`, `DELETE /api/cart/{id}` | Cart with total, grouped by store |
| `GET /health` | Health + which Critic/try-on providers respond |

---

## 8. Suggested repo layout

```
stylist-backend/
  app/
    main.py              # FastAPI app, routes
    webhooks.py          # Linq webhook + de-dup
    jobs.py              # background styling job (async pipeline)
    agents/
      stylist.py         # Stylist agent + instructions
      tools.py           # search_catalog, try_on, judge_outfit tool wrappers
    providers/
      errors.py          # ProviderTimeout, ProviderRejected, ProviderError
      router.py          # shared fallback chain, timeouts, logging, cost tracking
      tryon/
        base.py          # TryOnRequest, TryOnResult, TryOnProvider
        registry.py
        openai_sunburst.py
        openai_flare.py
        google_vto.py
      critic/
        base.py          # CriticRequest, CriticResult (schema 5.3), CriticProvider
        registry.py
        nebius.py
        openai.py
      messaging/
        base.py          # MessagingChannel
        linq.py
        web.py
      products/
        base.py          # ProductQuery, Product, ProductSource
        catalog.py
    db.py                # database access
    config.py            # loads config.yaml + env vars
  config.yaml            # provider order, timeouts, model names
  eval/                  # fixed test set for provider comparison
  scripts/
    load_catalog.py      # import products CSV
    compare_providers.py # runs every provider on eval/ and writes results
  tests/                 # incl. a test that every adapter satisfies its interface
  Dockerfile
  .env.example
```

**Env vars (`.env.example`, never commit real values):** `OPENAI_API_KEY`, `NEBIUS_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_APPLICATION_CREDENTIALS`, `LINQ_API_KEY`, `LINQ_WEBHOOK_SECRET`, `DATABASE_URL`, `STORAGE_*`, `TRYON_PROVIDER`, `CRITIC_PROVIDERS`.

---

## 9. Day-by-day plan with "done" checks

### Prep week
| Day | Task | Done when |
|---|---|---|
| **Mon Dec 7** | Try-on abstraction (interface, registry, config, router) + adapters for **GPT Image 2.5 Sunburst**, **Flare** and **Google VTO**; `scripts/compare_providers.py` on my photo + 2–3 garments | Side-by-side images saved with time and cost; I pick the main provider in `config.yaml` |
| Tue Dec 8 | Critic: Nebius vision call + OpenAI fallback, Pydantic schema, rubric prompt; test on 10 known outfits | Scores make sense (e.g. tuxedo at beach party scores low) |
| Wed Dec 9 | Linq: account, number, webhook → backend replies "hi"; test receiving a photo and a reaction | I text it and get a reply |
| Thu Dec 10 | FastAPI skeleton + Stylist agent + `search_catalog`; connect Lovable web chat to `/api/style` (fix CORS) | Typing in the web app returns real outfit ideas |
| Fri Dec 11 | Build the catalog (50–100 items, tagged incl. holiday occasions); line up 10–20 test users | Catalog loaded; testers ready |

### Build week
| Day | Focus | Done when |
|---|---|---|
| **Sat Dec 12** (in person) | Full Version 1 loop end to end over iMessage | Text → outfits → try-on photos with critique |
| Dec 13–14 | Polish: onboarding, save/cart, My looks page, error handling | A non-technical friend uses it without help |
| **Tue Dec 15** | **Ship to first users** | Real people using it; collect feedback and quotes |
| Dec 16–17 | Version 2 features, in order (below) | Group voting live |
| Fri Dec 18 | Stability, metrics, demo mode (saved images fallback) | Numbers dashboard; demo can't fail |
| **Sat Dec 19** | Demo video, submit by **11:59 PM PT** | Submitted |

---

## 10. Version 2 (in this order, only after Version 1 works)
1. **Group chat voting** — user adds Stylist to a group chat; it posts 3 looks; friends react; Linq reaction events = votes; winner announced with buy link
2. **Roast My Closet** — user sends a photo of their own outfit; Critic rates it for an occasion (playful, kind, clothes only)
3. **Holiday modes** — Ugly Sweater Party, NYE on a budget, cold-weather layering (instructions + catalog tags)
4. **Style profile learning** — update profile from saves and "not me" replies; "What do you know about my style?"
5. **Scene photo** — top pick placed at the event (if the try-on model can do try-on + scene in one call, use that)

## 11. Parking lot — do NOT build now
Whole-group event styling, full My Closet, borrowing from friends, fit notes, Fetch.ai / ASI:One agent, reminder texts, weather, affiliate links, job queues, payments.

---

## 12. How I want you (the coding assistant) to work
- **Small steps.** One working piece at a time; run it before moving on.
- **Check current docs** for every external API (OpenAI, Nebius, Google, Linq, Lovable) — don't rely on memory for endpoints or model names. Ask me if unsure.
- **Follow the plug-and-play abstraction in 5.2 everywhere.** Business logic never imports a provider SDK; adding a provider = one adapter file + one config line. If you're about to call a provider directly from an agent, job or route, stop and put it behind the interface.
- **Explain briefly** what you built and how to run it; I'm learning as I go.
- **No secrets in code.** Use `.env` and `.env.example`.
- **Add simple tests** for the Critic schema, catalog search, and webhook de-duplication.
- **Ask before** adding heavy dependencies or infrastructure (Redis, queues, new databases).
- If something from Version 2 or the parking lot comes up, note it and keep going on Version 1.

## 13. First task for today
1. Create the try-on abstraction from 5.2: `providers/errors.py`, `providers/router.py`, `providers/tryon/base.py`, `registry.py`, and `config.yaml`.
2. Write three adapters: `openai_sunburst.py`, `openai_flare.py`, `google_vto.py`, each declaring its capabilities.
3. Write `scripts/compare_providers.py`: takes one person photo and 2–3 garment images from `eval/`, runs them through every registered try-on provider, saves each output with time and cost, and writes a comparison table plus a side-by-side HTML page.
4. Add a test that every adapter satisfies the `TryOnProvider` interface.

Check each provider's current docs first and tell me which API keys and setup steps I need before writing integration code.
