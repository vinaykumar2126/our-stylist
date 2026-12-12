# Stylist API contract (v1)

The **single agreement** between any client (website, mobile app, iMessage bridge, tests) and the backend.
It is deliberately **platform-neutral**: plain HTTPS + JSON, a standard `Bearer` token, and signed image URLs.
Any frontend stack can use it: Lovable, React/Next.js, Vue, Swift, Kotlin, Flutter.

Clients build against the examples below as mock data; the backend returns exactly these shapes.

**Changing this file:** open a pull request and get a 👍 from the other side.
Adding a new optional field is safe. Renaming or removing a field, or changing its type, breaks clients, so agree first.

**Status:** draft, backend not live yet (target: Thu Dec 10). Until then, use the examples as mock data.
Once live, the backend also serves this contract in machine-readable **OpenAPI** form at `GET /openapi.json`
(interactive docs at `/docs`). Use it to generate a typed client for any language.

---

## 1. Basics

| Topic | Rule |
|---|---|
| Transport | HTTPS. JSON in and out, except photo upload (`multipart/form-data`). |
| Base URL | Comes from the client's configuration (env var, build setting...). Never hard-code it. |
| Auth | Every `/api/*` call sends `Authorization: Bearer <access token>` (see below). |
| IDs | UUID strings |
| Times | ISO 8601, UTC: `"2026-12-08T17:21:00Z"` |
| Money | `{"amount_cents": 4999, "currency": "USD"}`: **integer cents**, never decimals. Format for display on the client. |
| Images | The backend returns **signed URLs** that expire after ~1 hour. Display them as-is; never build storage URLs. If an image fails to load, re-fetch the resource to get a fresh URL. |
| CORS | Browser clients only: send us your app's domains so we can allow them. Native apps don't need this. |

### Auth
- Users sign in with **Supabase Auth (email magic link)**. Any platform works: Supabase has official SDKs for JavaScript, Swift, Kotlin and Flutter, and a plain HTTP API for anything else.
- Clients use only the **public** Supabase URL and anon key. The secret service key never leaves the backend.
- The client sends the user's Supabase **access token** as the `Bearer` token. The backend verifies it; the client never needs to know how.
- Clients **never read or write the database directly**. Everything goes through this API.
- The backend creates the user's profile automatically on their first authenticated call.

### Linking iMessage and the website (available now, dev stage)
iMessage users are identified by phone number. When they add to cart (or text "cart"), Stylist
texts a **personal link**: `{website}/?link=<link_token>` (expires after 7 days; never posted in
group chats). The client exchanges it for a session:

```
POST /api/session   {"link_token": "..."}   →   {"session_token": "..."}
```

Send `Authorization: Bearer <session_token>` on every call: the API then returns **that user's**
photo, looks and cart, the same as in their iMessage chat. Remove `?link=` from the URL after
claiming it. Invalid or expired link/session → `401 unauthorized` (drop the token and continue
without it). With no token, the dev backend serves a single local user. Supabase sign-in will
use the same `Bearer` header later.

### Errors
Every error has the same shape, with a `message` that is safe to show to the user:

```json
{ "error": { "code": "job_in_progress", "message": "Still working on your last request!" } }
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `invalid_request` | Missing or invalid fields |
| 401 | `unauthorized` | Missing or expired token: send the user to sign in |
| 404 | `not_found` | Unknown id, or it belongs to another user |
| 409 | `job_in_progress` | A styling request is already running for this user |
| 413 | `photo_too_large` | Upload over 25 MB |
| 415 | `invalid_image` | Not a JPEG, PNG, WebP or HEIC image |
| 422 | `photo_not_usable` | No person, several people, too close, or cropped. `message` says how to retake. |
| 500 | `internal_error` | Our bug. Show `message` and let the user retry. |
| 503 | `provider_unavailable` | An AI service is down. Show `message` and let the user retry. |
| 422 | `closet_incomplete` | Mix & match needs at least a top and a bottom (or a dress) in the closet |

Clients should branch on `code`, never on `message` text (messages may be reworded).

---

## 2. Endpoints

| Method + path | Auth | Purpose |
|---|---|---|
| `GET /health` | No | Is the backend up? |
| `POST /api/session` | No | Exchange a texted `?link=` token for a session token |
| `GET /api/me` | Yes | Profile: sizes, photo, style notes |
| `PATCH /api/me` | Yes | Update sizes |
| `POST /api/photo` | Yes | Upload or replace the full-body photo |
| `DELETE /api/photo` | Yes | Delete the photo |
| `POST /api/style` | Yes | Start a styling request |
| `GET /api/jobs/{id}` | Yes | Poll a request; looks appear one by one |
| `GET /api/looks` | Yes | My looks |
| `POST /api/looks/{id}/save` | Yes | Save a look **and add its items to the cart** |
| `GET /api/cart` | Yes | Cart, grouped by store, with totals |
| `POST /api/cart` | Yes | Add one product |
| `DELETE /api/cart/{id}` | Yes | Remove one cart item |
| `GET /api/closet` | Yes | Roast My Closet: the user's own pieces |
| `POST /api/closet` | Yes | Add one piece (one photo = one piece) |
| `PATCH /api/closet/{id}` | Yes | Correct a piece's name, category or colors |
| `DELETE /api/closet/{id}` | Yes | Remove a piece |
| `POST /api/closet/mix` | Yes | Start mix & match for an occasion (async) |
| `GET /api/closet/mix/{id}` | Yes | Poll mix & match results |
| `POST /api/roast` | Yes | Start a roast of an outfit photo (async) |
| `GET /api/roast/{id}` | Yes | Poll the roast |

### `GET /health`
```json
{ "status": "ok", "tryon": ["google_vto", "openai_flare"], "critic": ["nebius", "openai"] }
```

### `GET /api/me` → `User`
```json
{
  "id": "7f1c2d9e-4b1a-4c55-9d1e-2a6b0c8f1a01",
  "email": "alex@example.com",
  "sizes": { "top": "M", "bottom": "32x30", "shoes": "US 10" },
  "has_photo": true,
  "photo_url": "https://storage.example.com/signed/photo.jpg?token=abc",
  "style_profile": "Likes earthy colors and clean lines; avoids neon.",
  "created_at": "2026-12-08T17:21:00Z"
}
```
`photo_url` is `null` when `has_photo` is `false`. `style_profile` may be `null`.

### `PATCH /api/me` → `User`
Send only what changes; any size may be `null`.
```json
{ "sizes": { "top": "L", "bottom": "32x30", "shoes": "US 10" } }
```

### `POST /api/photo` → `User`
`multipart/form-data` with one field named `photo`: the **original** photo. Don't resize or compress it; the backend handles rotation and size.

Show this guidance before upload: *"Ask a friend to take it from a few steps back, using 2× zoom, arms relaxed, good light."*
On `422 photo_not_usable`, show the error `message` (it explains what to fix).

### `DELETE /api/photo` → `204 No Content`
Deletes the photo permanently. Afterwards `has_photo` is `false`.

### `POST /api/style` → `202 Accepted`
```json
{ "text": "Christmas party Saturday, cozy, under $100" }
```
```json
{ "job_id": "3b2a1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "message": "On it! Finding cozy party looks under $100 🎄" }
```
Show `message` straight away as the Stylist's reply. If the user has no photo, styling still works: looks come back with `tryon.status = "skipped"`.

### `GET /api/jobs/{id}` → `Job`
**Polling:** call every **2 seconds**; stop when `status` is `done` or `failed`; give up after **3 minutes** and offer a retry.
Looks arrive **in stages**: first the outfit (items + total), then the try-on photo and the Critic's verdict fill in. Re-render on each poll.

While working (outfits found, try-ons still running):
```json
{
  "id": "3b2a1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "status": "working",
  "request_text": "Christmas party Saturday, cozy, under $100",
  "message": "On it! Finding cozy party looks under $100 🎄",
  "created_at": "2026-12-08T17:21:00Z",
  "looks": [
    {
      "id": "9a8b7c6d-5e4f-4a3b-2c1d-0e9f8a7b6c5d",
      "job_id": "3b2a1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
      "title": "Cozy cream knit + dark denim",
      "items": [
        {
          "id": "11111111-2222-4333-8444-555555555555",
          "name": "Cable-Knit Crewneck Sweater",
          "store": "Example Store",
          "category": "top",
          "colors": ["cream"],
          "price": { "amount_cents": 4999, "currency": "USD" },
          "sizes": ["S", "M", "L", "XL"],
          "image_url": "https://cdn.example.com/sweater.jpg",
          "buy_url": "https://store.example.com/products/cable-knit-sweater"
        },
        {
          "id": "66666666-7777-4888-9999-000000000000",
          "name": "Slim Dark-Wash Jeans",
          "store": "Example Store",
          "category": "bottom",
          "colors": ["indigo"],
          "price": { "amount_cents": 3999, "currency": "USD" },
          "sizes": ["30x30", "32x30", "34x32"],
          "image_url": "https://cdn.example.com/jeans.jpg",
          "buy_url": "https://store.example.com/products/slim-dark-jeans"
        }
      ],
      "total": { "amount_cents": 8998, "currency": "USD" },
      "tryon": { "status": "pending", "image_url": null },
      "critic": { "status": "pending" },
      "saved": false,
      "created_at": "2026-12-08T17:21:04Z"
    }
  ]
}
```

The same look once finished (other fields unchanged):
```json
{
  "tryon": { "status": "ready", "image_url": "https://storage.example.com/signed/look1.png?token=xyz" },
  "critic": {
    "status": "ready",
    "score": 8.2,
    "scores": { "occasion_fit": 9, "color_harmony": 8, "cohesion": 8, "practicality": 8, "polish": 7 },
    "reason": "Warm, festive and relaxed: right for a cozy holiday party.",
    "one_fix": "Swap the sneakers for brown chelsea boots to dress it up."
  }
}
```

| Field | Values |
|---|---|
| `status` (job) | `working` → `done` or `failed` |
| `tryon.status` | `pending` → `ready` (has `image_url`), `failed`, or `skipped` (user has no photo) |
| `critic.status` | `pending` → `ready` (has scores) or `failed` |
| `product.category` | `top`, `bottom`, `dress`, `outerwear`, `shoes`, `accessory` |

A failed try-on or Critic does **not** fail the job: show the outfit anyway. `score` is 0–10 with one decimal; each value in `scores` is an integer from 1 to 10.

### `GET /api/looks` → `{ "looks": Look[] }`
Newest first, up to 50. Optional `?saved=true` for saved looks only. Each `Look` has the same shape as in jobs.

### `POST /api/looks/{id}/save` → `Look`
Marks the look as saved (`"saved": true`) **and** adds each item to the cart, using the user's size for that category (`size: null` if unknown, so the cart should let them pick one). Calling it twice is harmless.

### `GET /api/cart` → `Cart`
```json
{
  "groups": [
    {
      "store": "Example Store",
      "items": [
        {
          "id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
          "product": { "...": "same Product shape as in looks" },
          "size": "M",
          "look_id": "9a8b7c6d-5e4f-4a3b-2c1d-0e9f8a7b6c5d",
          "added_at": "2026-12-08T17:25:00Z"
        }
      ],
      "subtotal": { "amount_cents": 4999, "currency": "USD" }
    }
  ],
  "total": { "amount_cents": 4999, "currency": "USD" }
}
```

### `POST /api/cart` → `CartItem` (`201 Created`)
```json
{ "product_id": "11111111-2222-4333-8444-555555555555", "size": "M", "look_id": null }
```

### `DELETE /api/cart/{id}` → `204 No Content`

---

### Roast My Closet (the user's own clothes)
Same closet as iMessage ("add to closet", "mix and match for…", "roast my outfit").

#### `GET /api/closet` → `{ "items": ClosetItem[] }`
Oldest first (that's how iMessage numbers them).
```json
{
  "items": [
    {
      "id": "3f2a9c1b7d4e",
      "name": "White button-down shirt",
      "category": "top",
      "colors": ["white"],
      "formality": "smart casual",
      "image_url": "https://storage.example.com/signed/closet/3f2a.jpg?token=abc",
      "status": "ready",
      "added_at": "2026-12-12T09:10:00Z"
    }
  ]
}
```
`status`: `tagging` (being recognized; poll `GET /api/closet` every 2 s) → `ready`, or `failed`
(recognition didn't work: ask the user what it is and `PATCH` a `name`). While not `ready`,
`name`, `category` and `formality` are `null` and `colors` is empty.

#### `POST /api/closet` → `201 ClosetItem` (`status: "tagging"`)
`multipart/form-data` with one field `photo`: **one piece per photo** (laid flat or on a hanger).
Same file rules as `POST /api/photo` (`413`, `415`).

#### `PATCH /api/closet/{id}` → `ClosetItem`
Send only what changes. A `failed` piece needs a `name` we can understand ("black jeans") or a `category`.
```json
{ "name": "Black skinny jeans", "category": "bottom", "colors": ["black"] }
```

#### `DELETE /api/closet/{id}` → `204 No Content`

#### `POST /api/closet/mix` → `202 { "mix_id": "..." }`
```json
{ "occasion": "dinner date" }
```
`422 closet_incomplete` if the closet lacks a top + bottom (or a dress). Then poll
`GET /api/closet/mix/{id}` every 2 seconds until `status` is `done` or `failed` (typically 5–20 s):
```json
{
  "id": "9b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e",
  "status": "done",
  "occasion": "dinner date",
  "combos": [
    {
      "items": [
        {
          "id": "3f2a9c1b7d4e",
          "name": "White button-down shirt",
          "category": "top",
          "colors": ["white"],
          "formality": "smart casual",
          "image_url": "https://storage.example.com/signed/closet/3f2a.jpg?token=abc",
          "status": "ready",
          "added_at": "2026-12-12T09:10:00Z"
        }
      ],
      "reason": "The crisp white shirt with grey wool trousers feels polished yet relaxed.",
      "score": 8.9,
      "scores": { "occasion_fit": 9, "color_harmony": 9, "cohesion": 9, "practicality": 8, "polish": 9 }
    }
  ],
  "message": null
}
```
Combos only ever use the user's own pieces (no shopping). `score`/`scores` are `null` when simple
rules (not the stylist model) picked the outfit; show it without a score.

#### `POST /api/roast` → `202 { "roast_id": "..." }`
`multipart/form-data`: `photo` (the user wearing the outfit) and optional `occasion` (text).
Poll `GET /api/roast/{id}` until `done` or `failed`. The photo is **not kept** after the roast.
```json
{
  "id": "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d",
  "status": "done",
  "occasion": "office party",
  "score": 6.2,
  "scores": { "occasion_fit": 5, "color_harmony": 7, "cohesion": 6, "practicality": 7, "polish": 6 },
  "reason": "Those sneakers are clearly heading to the gym after; the blazer didn't get the memo.",
  "one_fix": "Swap the sneakers for brown loafers.",
  "message": null
}
```
The roast is playful but kind, and only ever about the clothes.

## 3. Not decided yet (don't build these until they're added here)

- **Unsaving or removing a look**: add if a client needs it.
- **Group voting** (Version 2).

---

## Appendix A: TypeScript types (optional, for web clients)

Convenience only; the contract is sections 1–2. Native clients can write equivalent models, or generate them from `/openapi.json` once the backend is live.

```ts
export type Money = { amount_cents: number; currency: string };

export type Sizes = { top: string | null; bottom: string | null; shoes: string | null };

export type User = {
  id: string;
  email: string | null;
  sizes: Sizes;
  has_photo: boolean;
  photo_url: string | null;
  style_profile: string | null;
  created_at: string;
};

export type Product = {
  id: string;
  name: string;
  store: string;
  category: "top" | "bottom" | "dress" | "outerwear" | "shoes" | "accessory";
  colors: string[];
  price: Money;
  sizes: string[];
  image_url: string;
  buy_url: string;
};

export type TryOn =
  | { status: "pending" | "failed" | "skipped"; image_url: null }
  | { status: "ready"; image_url: string };

export type CriticScores = {
  occasion_fit: number;
  color_harmony: number;
  cohesion: number;
  practicality: number;
  polish: number;
};

export type Critic =
  | { status: "pending" | "failed" }
  | { status: "ready"; score: number; scores: CriticScores; reason: string; one_fix: string };

export type Look = {
  id: string;
  job_id: string;
  title: string;
  items: Product[];
  total: Money;
  tryon: TryOn;
  critic: Critic;
  saved: boolean;
  created_at: string;
};

export type Job = {
  id: string;
  status: "working" | "done" | "failed";
  request_text: string;
  message: string;
  created_at: string;
  looks: Look[];
};

export type CartItem = {
  id: string;
  product: Product;
  size: string | null;
  look_id: string | null;
  added_at: string;
};

export type Cart = {
  groups: { store: string; items: CartItem[]; subtotal: Money }[];
  total: Money;
};

export type ApiError = { error: { code: string; message: string } };

// Roast My Closet
export type ClosetItem = {
  id: string;
  name: string | null;
  category: Product["category"] | null;
  colors: string[];
  formality: "casual" | "smart casual" | "formal" | null;
  image_url: string;
  status: "tagging" | "ready" | "failed";
  added_at: string;
};

export type Combo = {
  items: ClosetItem[];
  reason: string;
  score: number | null;
  scores: CriticScores | null;
};

export type Mix = {
  id: string;
  status: "working" | "done" | "failed";
  occasion: string;
  combos: Combo[];
  message: string | null;
};

export type Roast = {
  id: string;
  status: "working" | "done" | "failed";
  occasion: string | null;
  score: number | null;
  scores: CriticScores | null;
  reason: string | null;
  one_fix: string | null;
  message: string | null;
};

// Display helper: never do math on decimal prices.
export const formatMoney = (m: Money) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: m.currency }).format(
    m.amount_cents / 100,
  );
```
