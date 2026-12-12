import type { ApiError } from "../types/api";

const MAX_PHOTO_BYTES = 25 * 1024 * 1024; // docs/API.md: 413 photo_too_large over 25 MB
const ALLOWED_IMAGE_MIME_TYPES = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
  "image/heic",
  "image/heif",
]);

/**
 * Masks phone numbers for UI badges and logs (e.g. +14155551234 -> ***-***-1234).
 */
export function maskPhone(phone: string): string {
  const digits = phone.replace(/\D/g, "");
  if (digits.length < 4) {
    return "***-***-****";
  }
  return `***-***-${digits.slice(-4)}`;
}

/**
 * Masks email addresses in UI surfaces.
 */
export function maskEmail(email: string | null): string {
  if (!email || !email.includes("@")) return "Not linked";
  const [local, domain] = email.split("@");
  if (!local || !domain) return "***";
  const visible = local.slice(0, 1);
  return `${visible}***@${domain}`;
}

/**
 * Validates external links before rendering hrefs; blocks javascript:/data: injection.
 */
export function sanitizeExternalUrl(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === "https:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Validates image URLs from the API (try-on photos) before rendering <img src>.
 * Allows https:, plus http: only for a local development backend; blocks everything else
 * (javascript:, data:, mock:// placeholders...).
 */
export function sanitizeImageUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl) return null;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === "https:") return parsed.toString();
    const isLocal = parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1";
    if (parsed.protocol === "http:" && isLocal) return parsed.toString();
    return null;
  } catch {
    return null;
  }
}

/**
 * Validates photo upload files client-side before sending multipart/form-data to POST /api/photo.
 * Mirrors docs/API.md error codes 413 / 415.
 */
export function validatePhotoFile(file: File): ApiError | null {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  const allowedExts = new Set(["jpg", "jpeg", "png", "webp", "heic", "heif"]);
  const mimeOk = file.type ? ALLOWED_IMAGE_MIME_TYPES.has(file.type.toLowerCase()) : allowedExts.has(ext);
  if (!mimeOk) {
    return {
      error: {
        code: "invalid_image",
        message: "Please choose a JPEG, PNG, WebP, or HEIC photo.",
      },
    };
  }
  if (file.size > MAX_PHOTO_BYTES) {
    return {
      error: {
        code: "photo_too_large",
        message: "Photo must be 25 MB or smaller.",
      },
    };
  }
  return null;
}

const SESSION_KEY = "stylist.session";

/**
 * Holds the Bearer session token from an iMessage "see your cart" link (POST /api/session).
 * Kept in sessionStorage so a refresh keeps you signed in; it's scoped to this tab and cleared
 * when the tab closes (never localStorage). Dev-stage auth: Supabase Auth replaces this later.
 * TODO(security): in production prefer an HttpOnly SameSite=Lax session cookie.
 */
class TabSessionStore {
  private accessToken: string | null = readStoredToken();

  getToken(): string | null {
    return this.accessToken;
  }

  setToken(token: string | null): void {
    this.accessToken = token;
    try {
      if (token) window.sessionStorage.setItem(SESSION_KEY, token);
      else window.sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // Storage can be unavailable (private mode): the token still works for this page view.
    }
  }

  clear(): void {
    this.setToken(null);
  }
}

function readStoredToken(): string | null {
  try {
    return window.sessionStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
}

export const sessionStore = new TabSessionStore();

export class StylistApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "StylistApiError";
    this.status = status;
    this.code = code;
  }
}
