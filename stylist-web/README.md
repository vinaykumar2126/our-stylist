# stylist-web

Frontend web client for **Stylist**, built in React + TypeScript + Vite against the platform-neutral contract in [`docs/API.md`](../docs/API.md).

## Screens & Flows

- **Saved Looks & Shoppable Carts**: 3-look comparison grid (`At the Event` / `Virtual Try-On` toggles), Nebius Critic scores & 5-axis rubric breakdown, group poll Tapback voting, multi-agent pipeline indicator, and retailer-grouped `Shop This Look` sidebar.
- **Carts**: Full store-grouped cart (`GET /api/cart`, size selection, `DELETE /api/cart/{id}`, integer-cent `formatMoneyExact`).
- **Events & Channels**: Interactive preview of `1:1 iMessage`, `Group Chat Friends Vote` (`@Stylist tally`), and `iOS Lock Screen` proactive notifications.
- **SMS & Alerts**: Outbound Linq iMessage/SMS log monitor + interactive Shipping-Deadline and Weather-Shift triggers.
- **Onboarding**: 3-step Dressing Room Profile wizard (`Profile & Phone`, `Fitting Room Photo` with `POST /api/photo` validation, `Shopping Apps & Carts`) + live synchronized iMessage preview.
- **+ New Event Look**: Modal exercising `POST /api/style` and staged `GET /api/jobs/{id}` polling.

## Running locally

```bash
cd stylist-web
npm install
npm run dev
```

Runs on `http://127.0.0.1:5173` in mock mode by default (`VITE_API_MODE=mock`). To connect to a live HTTPS backend once deployed, copy `.env.example` to `.env` and set `VITE_API_BASE_URL` and `VITE_API_MODE=live`.
