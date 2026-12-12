import {
  INITIAL_CART,
  INITIAL_JOB,
  INITIAL_LOOKS,
  INITIAL_USER,
  MOCK_HEALTH,
  MOCK_PRODUCTS,
} from "../data/mockData";
import { sessionStore, StylistApiError, validatePhotoFile } from "./security";
import type {
  Cart,
  CartGroup,
  CartItem,
  HealthResponse,
  Job,
  Look,
  Sizes,
  StyleJobAccepted,
  User,
} from "../types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");
const API_MODE = (import.meta.env.VITE_API_MODE ?? "mock").trim().toLowerCase();

// https:// everywhere, plus plain http for a backend running on this machine.
const LOCAL_BACKEND_URL = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/.*)?$/;

const isAllowedBaseUrl = (url: string): boolean =>
  url.startsWith("https://") || LOCAL_BACKEND_URL.test(url);

export const isLiveApiConfigured = (): boolean =>
  API_MODE === "live" && isAllowedBaseUrl(API_BASE_URL);

/** Why the app is using mock data instead of the backend, or null when it's live. */
export function mockModeReason(): string | null {
  if (isLiveApiConfigured()) return null;
  if (!API_BASE_URL) return "No backend configured (VITE_API_BASE_URL is empty).";
  if (API_MODE !== "live") {
    return `VITE_API_BASE_URL is set, but VITE_API_MODE is "${API_MODE}" instead of "live".`;
  }
  return "VITE_API_BASE_URL must use https:// (or http://localhost for local development).";
}

function recomputeCart(items: CartItem[]): Cart {
  const byStore = new Map<string, CartItem[]>();
  for (const item of items) {
    const existing = byStore.get(item.product.store) ?? [];
    existing.push(item);
    byStore.set(item.product.store, existing);
  }
  const groups: CartGroup[] = Array.from(byStore.entries()).map(([store, groupItems]) => ({
    store,
    items: groupItems,
    subtotal: {
      amount_cents: groupItems.reduce((sum, i) => sum + i.product.price.amount_cents, 0),
      currency: "USD",
    },
  }));
  return {
    groups,
    total: {
      amount_cents: items.reduce((sum, i) => sum + i.product.price.amount_cents, 0),
      currency: "USD",
    },
  };
}

function sizeForCategory(sizes: Sizes, category: string): string | null {
  switch (category) {
    case "top":
    case "dress":
    case "outerwear":
      return sizes.top;
    case "bottom":
      return sizes.bottom;
    case "shoes":
      return sizes.shoes;
    case "accessory":
      return "One Size";
    default:
      return null;
  }
}

/**
 * In-memory mock store implementing every endpoint in docs/API.md v1.
 * Allows testing staged job polling, photo validation, save-to-cart, and cart updates.
 */
class MockBackendStore {
  private user: User = structuredClone(INITIAL_USER);
  private looks: Look[] = structuredClone(INITIAL_LOOKS);
  private cartItems: CartItem[] = INITIAL_CART.groups.flatMap((g) => structuredClone(g.items));
  private jobs = new Map<string, { job: Job; startedAt: number }>([
    [INITIAL_JOB.id, { job: structuredClone(INITIAL_JOB), startedAt: Date.now() - 60000 }],
  ]);

  getHealth(): HealthResponse {
    return MOCK_HEALTH;
  }

  getMe(): User {
    return structuredClone(this.user);
  }

  updateMe(patch: { sizes?: Partial<Sizes> }): User {
    if (patch.sizes) {
      this.user.sizes = { ...this.user.sizes, ...patch.sizes };
    }
    return structuredClone(this.user);
  }

  uploadPhoto(file: File): User {
    const invalid = validatePhotoFile(file);
    if (invalid) {
      const status = invalid.error.code === "photo_too_large" ? 413 : 415;
      throw new StylistApiError(status, invalid.error.code, invalid.error.message);
    }
    if (this.user.photo_url?.startsWith("blob:")) {
      URL.revokeObjectURL(this.user.photo_url);
    }
    const objectUrl = URL.createObjectURL(file);
    this.user.has_photo = true;
    this.user.photo_url = objectUrl;
    return structuredClone(this.user);
  }

  deletePhoto(): void {
    if (this.user.photo_url?.startsWith("blob:")) {
      URL.revokeObjectURL(this.user.photo_url);
    }
    this.user.has_photo = false;
    this.user.photo_url = null;
  }

  startStyleJob(text: string): StyleJobAccepted {
    const trimmed = text.trim();
    if (!trimmed) {
      throw new StylistApiError(400, "invalid_request", "Please describe the occasion or budget.");
    }
    for (const { job, startedAt } of this.jobs.values()) {
      if (job.status === "working" && Date.now() - startedAt < 5000) {
        throw new StylistApiError(409, "job_in_progress", "Still working on your last request!");
      }
    }

    const jobId = crypto.randomUUID();
    const now = new Date().toISOString();
    const isCozyHoliday = /christmas|holiday|cozy|100|winter/i.test(trimmed);
    const ackMessage = isCozyHoliday
      ? "On it! Finding cozy party looks under $100 🎄"
      : `On it! Scouting 3 curated looks for "${trimmed.slice(0, 48)}"...`;

    const generatedLooks: Look[] = isCozyHoliday
      ? [
          {
            id: crypto.randomUUID(),
            job_id: jobId,
            title: "Cozy cream knit + dark denim",
            items: [MOCK_PRODUCTS.cableKnit, MOCK_PRODUCTS.darkJeans],
            total: { amount_cents: 8998, currency: "USD" },
            tryon: { status: "pending", image_url: null },
            critic: { status: "pending" },
            saved: false,
            created_at: now,
          },
          {
            id: crypto.randomUUID(),
            job_id: jobId,
            title: "Merino turtleneck + dark denim",
            items: [MOCK_PRODUCTS.merinoTurtleneck, MOCK_PRODUCTS.darkJeans],
            total: { amount_cents: 8399, currency: "USD" },
            tryon: { status: "pending", image_url: null },
            critic: { status: "pending" },
            saved: false,
            created_at: now,
          },
        ]
      : [
          {
            id: crypto.randomUUID(),
            job_id: jobId,
            title: "Terracotta Satin Midi Look",
            items: [
              MOCK_PRODUCTS.satinSlip,
              MOCK_PRODUCTS.strappyGoldHeel,
              MOCK_PRODUCTS.raffiaClutch,
            ],
            total: { amount_cents: 24500, currency: "USD" },
            tryon: { status: "pending", image_url: null },
            critic: { status: "pending" },
            saved: false,
            created_at: now,
          },
          {
            id: crypto.randomUUID(),
            job_id: jobId,
            title: "Olive Sage Wrap Ensemble",
            items: [
              MOCK_PRODUCTS.oliveWrapDress,
              MOCK_PRODUCTS.goldEarrings,
              MOCK_PRODUCTS.wovenMule,
            ],
            total: { amount_cents: 23400, currency: "USD" },
            tryon: { status: "pending", image_url: null },
            critic: { status: "pending" },
            saved: false,
            created_at: now,
          },
        ];

    const job: Job = {
      id: jobId,
      status: "working",
      request_text: trimmed,
      message: ackMessage,
      created_at: now,
      looks: generatedLooks,
    };
    this.jobs.set(jobId, { job, startedAt: Date.now() });
    return { job_id: jobId, message: ackMessage };
  }

  getJob(jobId: string): Job {
    const entry = this.jobs.get(jobId);
    if (!entry) {
      throw new StylistApiError(404, "not_found", "Styling job not found.");
    }
    const elapsedMs = Date.now() - entry.startedAt;
    const { job } = entry;

    // Staged simulation matching docs/API.md: items first, then try-on + critic fill in
    if (job.status === "working") {
      const updatedLooks = job.looks.map((look, idx) => {
        const next = structuredClone(look);
        if (elapsedMs >= 1400 + idx * 900) {
          next.tryon = this.user.has_photo
            ? {
                status: "ready",
                image_url: idx === 0 ? "mock://tryon/holiday-knit" : "mock://tryon/napa-olive",
              }
            : { status: "skipped", image_url: null };
        }
        if (elapsedMs >= 2000 + idx * 900) {
          next.critic = {
            status: "ready",
            score: idx === 0 ? 9.2 : 8.8,
            scores: {
              occasion_fit: 9,
              color_harmony: 9,
              cohesion: 9,
              practicality: 9,
              polish: idx === 0 ? 10 : 8,
            },
            reason:
              idx === 0
                ? "Warm, festive, and under budget with effortless winter texture."
                : "Clean silhouette that dresses up easily with metallic jewelry.",
            one_fix: "Swap everyday flats for low-block ankle boots before heading out.",
          };
        }
        return next;
      });
      job.looks = updatedLooks;
      const allFinished = updatedLooks.every(
        (l) => l.tryon.status !== "pending" && l.critic.status !== "pending",
      );
      if (allFinished) {
        job.status = "done";
        for (const l of job.looks) {
          if (!this.looks.some((existing) => existing.id === l.id)) {
            this.looks.unshift(structuredClone(l));
          }
        }
      }
    }
    return structuredClone(job);
  }

  getLooks(savedOnly = false): { looks: Look[] } {
    const filtered = savedOnly ? this.looks.filter((l) => l.saved) : this.looks;
    return { looks: structuredClone(filtered.slice(0, 50)) };
  }

  saveLook(lookId: string): Look {
    const look = this.looks.find((l) => l.id === lookId);
    if (!look) {
      throw new StylistApiError(404, "not_found", "Look not found.");
    }
    look.saved = true;
    for (const product of look.items) {
      const alreadyInCart = this.cartItems.some(
        (c) => c.product.id === product.id && c.look_id === look.id,
      );
      if (!alreadyInCart) {
        this.cartItems.push({
          id: crypto.randomUUID(),
          product: structuredClone(product),
          size: sizeForCategory(this.user.sizes, product.category),
          look_id: look.id,
          added_at: new Date().toISOString(),
        });
      }
    }
    return structuredClone(look);
  }

  getCart(): Cart {
    return recomputeCart(this.cartItems);
  }

  addCartItem(payload: {
    product_id: string;
    size: string | null;
    look_id: string | null;
  }): CartItem {
    const product = Object.values(MOCK_PRODUCTS).find((p) => p.id === payload.product_id);
    if (!product) {
      throw new StylistApiError(404, "not_found", "Product not found.");
    }
    const item: CartItem = {
      id: crypto.randomUUID(),
      product: structuredClone(product),
      size: payload.size,
      look_id: payload.look_id,
      added_at: new Date().toISOString(),
    };
    this.cartItems.push(item);
    return structuredClone(item);
  }

  updateCartItemSize(cartItemId: string, size: string): Cart {
    const target = this.cartItems.find((i) => i.id === cartItemId);
    if (target) {
      target.size = size;
    }
    return recomputeCart(this.cartItems);
  }

  removeCartItem(cartItemId: string): void {
    this.cartItems = this.cartItems.filter((i) => i.id !== cartItemId);
  }
}

const mockStore = new MockBackendStore();

async function liveFetch<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Cache-Control", "no-store");
  const token = sessionStore.getToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });
  if (res.status === 204) {
    return undefined as T;
  }
  if (res.status === 401 && token && !retried) {
    // The session from an old link expired (or the dev backend restarted): drop it, retry once.
    sessionStore.clear();
    return liveFetch<T>(path, init, true);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const errCode = body?.error?.code ?? "internal_error";
    const errMessage = body?.error?.message ?? "Request failed. Please try again.";
    throw new StylistApiError(res.status, errCode, errMessage);
  }
  return body as T;
}

/**
 * Open the website as your iMessage self: exchange the `?link=` token from a texted
 * "see your cart" link for a session (POST /api/session). Same cart, photo and looks.
 */
export async function claimLinkFromUrl(): Promise<void> {
  const url = new URL(window.location.href);
  const linkToken = url.searchParams.get("link");
  if (!linkToken) return;
  url.searchParams.delete("link"); // keep the secret out of history, bookmarks and screenshots
  window.history.replaceState(null, "", url.toString());
  if (!isLiveApiConfigured()) return;
  try {
    const { session_token } = await liveFetch<{ session_token: string }>("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ link_token: linkToken }),
    });
    sessionStore.setToken(session_token);
  } catch {
    // Expired or invalid link: continue without it (the app shows its usual state).
  }
}

export const stylistApi = {
  async getHealth(): Promise<HealthResponse> {
    if (isLiveApiConfigured()) return liveFetch<HealthResponse>("/health");
    return mockStore.getHealth();
  },

  async getMe(): Promise<User> {
    if (isLiveApiConfigured()) return liveFetch<User>("/api/me");
    return mockStore.getMe();
  },

  async updateMe(patch: { sizes?: Partial<Sizes> }): Promise<User> {
    if (isLiveApiConfigured()) {
      return liveFetch<User>("/api/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
    }
    return mockStore.updateMe(patch);
  },

  async uploadPhoto(file: File): Promise<User> {
    const validationErr = validatePhotoFile(file);
    if (validationErr) {
      throw new StylistApiError(
        validationErr.error.code === "photo_too_large" ? 413 : 415,
        validationErr.error.code,
        validationErr.error.message,
      );
    }
    if (isLiveApiConfigured()) {
      const form = new FormData();
      form.append("photo", file);
      return liveFetch<User>("/api/photo", { method: "POST", body: form });
    }
    return mockStore.uploadPhoto(file);
  },

  async deletePhoto(): Promise<void> {
    if (isLiveApiConfigured()) {
      return liveFetch<void>("/api/photo", { method: "DELETE" });
    }
    mockStore.deletePhoto();
  },

  async startStyleJob(text: string): Promise<StyleJobAccepted> {
    if (isLiveApiConfigured()) {
      return liveFetch<StyleJobAccepted>("/api/style", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
    }
    return mockStore.startStyleJob(text);
  },

  async getJob(jobId: string): Promise<Job> {
    if (isLiveApiConfigured()) return liveFetch<Job>(`/api/jobs/${encodeURIComponent(jobId)}`);
    return mockStore.getJob(jobId);
  },

  async getLooks(savedOnly = false): Promise<{ looks: Look[] }> {
    if (isLiveApiConfigured()) {
      const suffix = savedOnly ? "?saved=true" : "";
      return liveFetch<{ looks: Look[] }>(`/api/looks${suffix}`);
    }
    return mockStore.getLooks(savedOnly);
  },

  async saveLook(lookId: string): Promise<Look> {
    if (isLiveApiConfigured()) {
      return liveFetch<Look>(`/api/looks/${encodeURIComponent(lookId)}/save`, {
        method: "POST",
      });
    }
    return mockStore.saveLook(lookId);
  },

  async getCart(): Promise<Cart> {
    if (isLiveApiConfigured()) return liveFetch<Cart>("/api/cart");
    return mockStore.getCart();
  },

  async addCartItem(payload: {
    product_id: string;
    size: string | null;
    look_id: string | null;
  }): Promise<CartItem> {
    if (isLiveApiConfigured()) {
      return liveFetch<CartItem>("/api/cart", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    return mockStore.addCartItem(payload);
  },

  /**
   * docs/API.md has no "change size" endpoint yet, so in live mode this re-adds the product
   * in the new size and then removes the old item, using two contract endpoints.
   * Add first, then remove: if the add fails, the user keeps their original item.
   * If PATCH /api/cart/{id} is added to the contract later, switch to it here.
   */
  async updateCartItemSize(cartItemId: string, size: string): Promise<Cart> {
    if (isLiveApiConfigured()) {
      const cart = await liveFetch<Cart>("/api/cart");
      const item = cart.groups.flatMap((g) => g.items).find((i) => i.id === cartItemId);
      if (!item) {
        throw new StylistApiError(404, "not_found", "That item is no longer in your cart.");
      }
      await liveFetch<CartItem>("/api/cart", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product_id: item.product.id, size, look_id: item.look_id }),
      });
      await liveFetch<void>(`/api/cart/${encodeURIComponent(cartItemId)}`, { method: "DELETE" });
      return liveFetch<Cart>("/api/cart");
    }
    return mockStore.updateCartItemSize(cartItemId, size);
  },

  async removeCartItem(cartItemId: string): Promise<void> {
    if (isLiveApiConfigured()) {
      return liveFetch<void>(`/api/cart/${encodeURIComponent(cartItemId)}`, {
        method: "DELETE",
      });
    }
    mockStore.removeCartItem(cartItemId);
  },
};
