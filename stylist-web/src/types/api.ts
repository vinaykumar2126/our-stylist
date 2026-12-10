/**
 * Platform-neutral Stylist API v1 contract types (mirrors docs/API.md Appendix A)
 * plus UI & V2 preview models (mocked until backend V2 endpoints are added).
 */

export type Money = {
  amount_cents: number;
  currency: string;
};

export type Sizes = {
  top: string | null;
  bottom: string | null;
  shoes: string | null;
};

export type User = {
  id: string;
  email: string | null;
  sizes: Sizes;
  has_photo: boolean;
  photo_url: string | null;
  style_profile: string | null;
  created_at: string;
};

export type ProductCategory =
  | "top"
  | "bottom"
  | "dress"
  | "outerwear"
  | "shoes"
  | "accessory";

export type Product = {
  id: string;
  name: string;
  store: string;
  category: ProductCategory;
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
  | {
      status: "ready";
      score: number;
      scores: CriticScores;
      reason: string;
      one_fix: string;
    };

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

export type CartGroup = {
  store: string;
  items: CartItem[];
  subtotal: Money;
};

export type Cart = {
  groups: CartGroup[];
  total: Money;
};

export type ApiErrorCode =
  | "invalid_request"
  | "unauthorized"
  | "not_found"
  | "job_in_progress"
  | "photo_too_large"
  | "invalid_image"
  | "photo_not_usable"
  | "internal_error"
  | "provider_unavailable";

export type ApiError = {
  error: {
    code: ApiErrorCode | string;
    message: string;
  };
};

export type HealthResponse = {
  status: "ok";
  tryon: string[];
  critic: string[];
};

export type StyleJobAccepted = {
  job_id: string;
  message: string;
};

// Display helper from docs/API.md: never do math on decimal prices.
export const formatMoney = (m: Money): string =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: m.currency,
    maximumFractionDigits: m.amount_cents % 100 === 0 ? 0 : 2,
  }).format(m.amount_cents / 100);

export const formatMoneyExact = (m: Money): string =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: m.currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(m.amount_cents / 100);

// --- UI & Version 2 Preview Extensions (mocked locally) ---

export type NavTab =
  | "saved-looks"
  | "carts"
  | "events"
  | "sms-alerts"
  | "onboarding";

export type LookIllustrationVariant =
  | "napa-ivory"
  | "napa-terracotta"
  | "napa-olive"
  | "holiday-knit";

export type LookMeta = {
  lookId: string;
  subtitle: string;
  storeSummary: string;
  illustration: LookIllustrationVariant;
  votes: number;
  isWinner: boolean;
  paletteScore: number;
  venueScore: number;
  fitScore: number;
  sceneCaption: string;
  pipelineSteps: {
    shopper: string;
    tryon: string;
    critic: string;
  };
};

export type EventContext = {
  id: string;
  eyebrow: string;
  title: string;
  scheduleLabel: string;
  voteSummary: string;
  budgetCents: number;
  groupName: string;
  jobId: string;
};

export type SmsDispatchLog = {
  id: string;
  time: string;
  channelType: string;
  recipientMasked: string;
  messageBody: string;
  status: "Delivered" | "0.6s ack" | "Queued";
};

export type AlertTrigger = {
  id: string;
  kind: "shipping" | "weather";
  badgeLabel: string;
  title: string;
  body: string;
  targetLine: string;
  ctaLabel: string;
  temperatureBadge?: string;
  productThumbnailId?: string;
};

export type OnboardingProfile = {
  fullName: string;
  phoneE164: string;
  petiteOrTall: "Standard" | "Petite" | "Tall";
  budgetCents: number;
  vibes: string[];
  availableRetailers: string[];
  connectedRetailers: string[];
  phoneConnected: boolean;
};
