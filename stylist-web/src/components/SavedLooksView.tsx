import React, { useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Crown,
  ExternalLink,
  Heart,
  ShoppingBag,
  Sparkles,
  Users,
} from "lucide-react";
import { sanitizeExternalUrl } from "../lib/security";
import {
  formatMoney,
  formatMoneyExact,
  type Cart,
  type EventContext,
  type Look,
  type LookMeta,
  type Product,
} from "../types/api";
import { GarmentThumbnail, LookArtwork } from "./FashionArtwork";
import { sanitizeImageUrl } from "../lib/security";

interface SavedLooksViewProps {
  eventContext: EventContext;
  looks: Look[];
  lookMeta: Record<string, LookMeta>;
  cart: Cart;
  customPhotoUrl: string | null;
  onSelectVote: (lookId: string) => void;
  onTallyPoll: () => void;
  onSaveLookToCart: (lookId: string) => Promise<void>;
  onAddSingleItemToCart: (product: Product, lookId: string) => Promise<void>;
  onNavigateToCart: () => void;
}

export const SavedLooksView: React.FC<SavedLooksViewProps> = ({
  eventContext,
  looks,
  lookMeta,
  cart,
  customPhotoUrl,
  onSelectVote,
  onTallyPoll,
  onSaveLookToCart,
  onAddSingleItemToCart,
  onNavigateToCart,
}) => {
  const winnerLook = useMemo(
    () => looks.find((l) => lookMeta[l.id]?.isWinner) ?? looks[0],
    [looks, lookMeta],
  );

  const [selectedLookId, setSelectedLookId] = useState<string>(winnerLook?.id ?? "");
  const [viewModeByLook, setViewModeByLook] = useState<Record<string, "scene" | "tryon">>({});
  const [expandedRubricId, setExpandedRubricId] = useState<string | null>(null);
  const [checkoutModalOpen, setCheckoutModalOpen] = useState(false);
  const [savingLookId, setSavingLookId] = useState<string | null>(null);

  const activeLook = looks.find((l) => l.id === selectedLookId) ?? winnerLook;
  const activeMeta = activeLook ? lookMeta[activeLook.id] : undefined;

  const cartProductIds = useMemo(() => {
    const ids = new Set<string>();
    for (const group of cart.groups) {
      for (const item of group.items) {
        ids.add(item.product.id);
      }
    }
    return ids;
  }, [cart]);

  const groupedActiveItems = useMemo(() => {
    if (!activeLook) return [];
    const byStore = new Map<string, Product[]>();
    for (const item of activeLook.items) {
      const list = byStore.get(item.store) ?? [];
      list.push(item);
      byStore.set(item.store, list);
    }
    return Array.from(byStore.entries());
  }, [activeLook]);

  const handleSave = async (lookId: string) => {
    setSavingLookId(lookId);
    try {
      await onSaveLookToCart(lookId);
    } finally {
      setSavingLookId(null);
    }
  };

  return (
    <div className="looks-layout">
      <div>
        <div className="event-header-row">
          <div>
            <p className="eyebrow">{eventContext.eyebrow}</p>
            <h1 className="page-title">{eventContext.title}</h1>
            <p className="page-subtitle">
              {eventContext.scheduleLabel} • {eventContext.voteSummary}
            </p>
          </div>

          <div className="header-actions-group">
            <span className="budget-pill">
              Budget: {formatMoney({ amount_cents: eventContext.budgetCents, currency: "USD" })}
            </span>
            <button type="button" className="btn-dark" onClick={onTallyPoll}>
              <Users size={14} />
              <span>Tally Group Poll</span>
            </button>
          </div>
        </div>

        <div className="looks-grid">
          {looks.map((look, index) => {
            const meta = lookMeta[look.id];
            const isWinner = Boolean(meta?.isWinner);
            const isSelected = activeLook?.id === look.id;
            const hasRealPhoto = look.tryon.status === "ready" && !!sanitizeImageUrl(look.tryon.image_url);
            const viewMode =
              viewModeByLook[look.id] ?? (isWinner && !hasRealPhoto ? "scene" : "tryon");
            const criticScore = look.critic.status === "ready" ? look.critic.score.toFixed(1) : "—";
            const isRubricExpanded = expandedRubricId === look.id;

            return (
              <article
                key={look.id}
                className={`look-card ${isWinner ? "winner" : ""} ${isSelected ? "selected" : ""}`}
                onClick={() => setSelectedLookId(look.id)}
              >
                <div className="look-media-box">
                  <LookArtwork
                    variant={
                      meta?.illustration ??
                      (index === 0
                        ? "napa-ivory"
                        : index === 1
                          ? "napa-terracotta"
                          : "napa-olive")
                    }
                    mode={viewMode}
                    customPhotoUrl={customPhotoUrl}
                    tryon={look.tryon}
                    title={look.title}
                  />

                  {isWinner && (
                    <span className="look-badge-top-left">
                      <Crown size={11} />
                      Friends Vote Winner
                    </span>
                  )}

                  <span className="look-score-pill">
                    <Sparkles size={10} style={{ marginRight: 4, verticalAlign: "middle" }} />
                    {criticScore}/10
                  </span>
                </div>

                <div
                  className="mode-toggle-row"
                  onClick={(e) => e.stopPropagation()}
                  role="group"
                  aria-label={`View mode for ${look.title}`}
                >
                  <button
                    type="button"
                    className={`mode-toggle-btn ${viewMode === "scene" ? "active" : ""}`}
                    onClick={() =>
                      setViewModeByLook((prev) => ({ ...prev, [look.id]: "scene" }))
                    }
                  >
                    At the Event
                  </button>
                  <button
                    type="button"
                    className={`mode-toggle-btn ${viewMode === "tryon" ? "active" : ""}`}
                    onClick={() =>
                      setViewModeByLook((prev) => ({ ...prev, [look.id]: "tryon" }))
                    }
                  >
                    Virtual Try-On
                  </button>
                </div>

                <div className="look-title-row">
                  <h2 className="look-title">{look.title}</h2>
                  <button
                    type="button"
                    className="vote-pill"
                    title="Tapback Heart Vote"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectVote(look.id);
                    }}
                  >
                    <Heart size={11} fill="currentColor" />
                    <span>{meta?.votes ?? 1}</span>
                  </button>
                </div>

                <div className="look-meta-line">
                  {formatMoney(look.total)} •{" "}
                  {meta?.storeSummary ??
                    Array.from(new Set(look.items.map((i) => i.store))).join(" + ")}
                </div>

                <p className="look-reason">
                  {look.critic.status === "ready"
                    ? look.critic.reason
                    : "Nebius Critic evaluating occasion fit and color harmony..."}
                </p>

                <div className="chip-row">
                  <span className={`score-chip ${isWinner ? "highlight" : ""}`}>
                    {isWinner
                      ? `Palette ${meta?.paletteScore.toFixed(1) ?? "9.6"}`
                      : `Fit ${meta?.fitScore.toFixed(1) ?? "9.0"}`}
                  </span>
                  <span className={`score-chip ${isWinner ? "highlight" : ""}`}>
                    Venue {meta?.venueScore.toFixed(1) ?? "9.0"}
                  </span>
                  <span className="score-chip">{look.items.length} pcs</span>
                </div>

                {look.critic.status === "ready" && (
                  <div onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      className="btn-secondary"
                      style={{ width: "100%", justifyContent: "space-between", fontSize: 11 }}
                      onClick={() =>
                        setExpandedRubricId((prev) => (prev === look.id ? null : look.id))
                      }
                    >
                      <span>Critic Rubric &amp; One Fix</span>
                      {isRubricExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                    </button>

                    {isRubricExpanded && (
                      <div
                        style={{
                          marginTop: 8,
                          padding: 10,
                          borderRadius: 8,
                          background: "var(--bg-linen)",
                          fontSize: 11.5,
                          lineHeight: 1.45,
                        }}
                      >
                        <div>
                          <strong>One Fix:</strong> {look.critic.one_fix}
                        </div>
                        <div
                          style={{
                            marginTop: 6,
                            display: "grid",
                            gridTemplateColumns: "1fr 1fr",
                            gap: 4,
                            color: "var(--text-secondary)",
                          }}
                        >
                          <span>Occasion (35%): {look.critic.scores.occasion_fit}/10</span>
                          <span>Palette (20%): {look.critic.scores.color_harmony}/10</span>
                          <span>Cohesion (20%): {look.critic.scores.cohesion}/10</span>
                          <span>Practicality (15%): {look.critic.scores.practicality}/10</span>
                          <span>Polish (10%): {look.critic.scores.polish}/10</span>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>

        <div className="pipeline-bar">
          <span className="pipeline-label">Multi-Agent Pipeline</span>
          <div className="pipeline-steps">
            <span className="pipeline-pill">
              {activeMeta?.pipelineSteps.shopper ?? "OpenAI Shopper + Scene"}
            </span>
            <span aria-hidden="true">→</span>
            <span className="pipeline-pill">
              {activeMeta?.pipelineSteps.tryon ?? "Google Virtual Try-On"}
            </span>
            <span aria-hidden="true">→</span>
            <span className="pipeline-pill ink">
              {activeMeta?.pipelineSteps.critic ??
                (activeLook?.critic.status === "ready"
                  ? `Nebius Critic ${activeLook.critic.score.toFixed(1)}/10`
                  : "Nebius Critic")}
            </span>
          </div>
        </div>
      </div>

      {/* Right Sidebar: Shop This Look */}
      {activeLook && (
        <aside className="shop-sidebar" aria-label="Shop This Look">
          <div className="shop-header">
            <div>
              <h2 className="shop-title">Shop This Look</h2>
              <p className="page-subtitle" style={{ fontSize: 12, marginTop: 2 }}>
                {activeLook.title} ({groupedActiveItems.length}{" "}
                {groupedActiveItems.length === 1 ? "retailer" : "retailers"})
              </p>
            </div>
            <span className="shop-price">{formatMoney(activeLook.total)}</span>
          </div>

          {groupedActiveItems.map(([store, items]) => (
            <div key={store} className="retailer-group">
              <div className="retailer-label">{store}</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {items.map((item) => {
                  const inCart = cartProductIds.has(item.id);
                  const safeBuyUrl = sanitizeExternalUrl(item.buy_url);
                  return (
                    <div key={item.id} className="retailer-item-card">
                      <div className="retailer-item-top">
                        <GarmentThumbnail category={item.category} colors={item.colors} />
                        <div className="retailer-item-info">
                          <p className="retailer-item-name">{item.name}</p>
                          <div className="retailer-item-sub">
                            <strong>{formatMoney(item.price)}</strong>
                            {inCart && (
                              <span className="in-cart-badge">
                                <Check size={10} style={{ marginRight: 2, verticalAlign: "middle" }} />
                                In Your Cart
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      <div style={{ display: "flex", gap: 6 }}>
                        {!inCart && (
                          <button
                            type="button"
                            className="btn-secondary"
                            style={{ flex: 1 }}
                            onClick={() => onAddSingleItemToCart(item, activeLook.id)}
                          >
                            <ShoppingBag size={12} />
                            <span>Add</span>
                          </button>
                        )}
                        {safeBuyUrl ? (
                          <a
                            href={safeBuyUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="btn-secondary"
                            style={{ flex: 1 }}
                          >
                            <span>Checkout on Retailer</span>
                            <ExternalLink size={12} />
                          </a>
                        ) : (
                          <span className="btn-secondary" style={{ flex: 1, opacity: 0.6 }}>
                            Link Unavailable
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}

          <div className="shop-summary-footer">
            <div className="subtotal-row">
              <span>
                Subtotal (
                {activeLook.total.amount_cents <= eventContext.budgetCents
                  ? `Under ${formatMoney({ amount_cents: eventContext.budgetCents, currency: "USD" })} budget`
                  : "Above budget"}
                )
              </span>
              <strong>{formatMoneyExact(activeLook.total)}</strong>
            </div>

            <button
              type="button"
              className="btn-secondary"
              disabled={savingLookId === activeLook.id}
              onClick={() => handleSave(activeLook.id)}
            >
              <Heart size={13} />
              <span>
                {activeLook.saved ? "Saved & Synced to Cart" : "Save Look & Add All to Cart"}
              </span>
            </button>

            <button
              type="button"
              className="btn-primary"
              style={{ width: "100%", padding: "11px 16px" }}
              onClick={() => setCheckoutModalOpen(true)}
            >
              Checkout All Items ({formatMoney(activeLook.total)})
            </button>
          </div>
        </aside>
      )}

      {checkoutModalOpen && activeLook && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="checkout-title">
          <div className="modal-card" style={{ maxWidth: 480 }}>
            <p className="eyebrow">Multi-Retailer Handoff</p>
            <h2 id="checkout-title" className="page-title" style={{ fontSize: 26 }}>
              Ready to checkout {activeLook.title}
            </h2>
            <p className="page-subtitle" style={{ marginBottom: 16 }}>
              Each item opens securely on the retailer&apos;s storefront. Saving ensures all pieces
              and your sizes stay synced in Carts.
            </p>

            <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 18 }}>
              {activeLook.items.map((item) => {
                const safeBuyUrl = sanitizeExternalUrl(item.buy_url);
                return (
                  <div
                    key={item.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "10px 12px",
                      borderRadius: 10,
                      border: "1px solid var(--border-warm)",
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 600 }}>{item.name}</div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                        {item.store} • {formatMoney(item.price)}
                      </div>
                    </div>
                    {safeBuyUrl && (
                      <a
                        href={safeBuyUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn-secondary"
                      >
                        Open {item.store}
                        <ExternalLink size={12} />
                      </a>
                    )}
                  </div>
                );
              })}
            </div>

            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setCheckoutModalOpen(false)}
              >
                Close
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={async () => {
                  await handleSave(activeLook.id);
                  setCheckoutModalOpen(false);
                  onNavigateToCart();
                }}
              >
                Save &amp; View Full Cart
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
