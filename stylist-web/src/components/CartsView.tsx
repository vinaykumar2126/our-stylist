import React from "react";
import { ExternalLink, ShoppingBag, Trash2 } from "lucide-react";
import { sanitizeExternalUrl } from "../lib/security";
import { formatMoneyExact, type Cart } from "../types/api";
import { GarmentThumbnail } from "./FashionArtwork";

interface CartsViewProps {
  cart: Cart;
  onChangeItemSize: (cartItemId: string, size: string) => void;
  onRemoveItem: (cartItemId: string) => void;
}

export const CartsView: React.FC<CartsViewProps> = ({
  cart,
  onChangeItemSize,
  onRemoveItem,
}) => {
  const totalCount = cart.groups.reduce((sum, g) => sum + g.items.length, 0);

  return (
    <div>
      <div className="event-header-row">
        <div>
          <p className="eyebrow">Shoppable Carts • Grouped by Store</p>
          <h1 className="page-title">Your Stylist Cart</h1>
          <p className="page-subtitle">
            {totalCount} {totalCount === 1 ? "item" : "items"} synced from Saved Looks &amp; Linq
            iMessage reactions.
          </p>
        </div>

        <div className="header-actions-group">
          <span className="budget-pill">
            Grand Total: <strong>{formatMoneyExact(cart.total)}</strong>
          </span>
        </div>
      </div>

      {cart.groups.length === 0 ? (
        <div className="card-panel" style={{ textAlign: "center", padding: 48 }}>
          <ShoppingBag size={28} color="var(--text-muted)" />
          <h2 style={{ fontFamily: "var(--font-serif)", marginBottom: 6 }}>Your cart is empty</h2>
          <p className="page-subtitle">
            Save a look from Saved Looks or add an item to group retailer links here.
          </p>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 18 }}>
          {cart.groups.map((group) => (
            <section key={group.store} className="card-panel">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  paddingBottom: 12,
                  marginBottom: 14,
                  borderBottom: "1px solid var(--border-subtle)",
                }}
              >
                <div>
                  <span className="retailer-label" style={{ marginBottom: 0 }}>
                    {group.store}
                  </span>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                    {group.items.length} {group.items.length === 1 ? "item" : "items"}
                  </div>
                </div>
                <strong style={{ fontSize: 16 }}>{formatMoneyExact(group.subtotal)}</strong>
              </div>

              <div style={{ display: "grid", gap: 12 }}>
                {group.items.map((item) => {
                  const safeUrl = sanitizeExternalUrl(item.product.buy_url);
                  return (
                    <div
                      key={item.id}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 14,
                        flexWrap: "wrap",
                        padding: "10px 12px",
                        borderRadius: 12,
                        border: "1px solid var(--border-warm)",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                        <GarmentThumbnail
                          category={item.product.category}
                          colors={item.product.colors}
                        />
                        <div>
                          <div style={{ fontSize: 14, fontWeight: 600 }}>{item.product.name}</div>
                          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                            {formatMoneyExact(item.product.price)} • {item.product.category}
                          </div>
                        </div>
                      </div>

                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                          Size{" "}
                          <select
                            className="text-input"
                            style={{ width: "auto", padding: "6px 10px", marginLeft: 4 }}
                            value={item.size ?? ""}
                            onChange={(e) => onChangeItemSize(item.id, e.target.value)}
                          >
                            <option value="" disabled>
                              Pick size
                            </option>
                            {item.product.sizes.map((sz) => (
                              <option key={sz} value={sz}>
                                {sz}
                              </option>
                            ))}
                          </select>
                        </label>

                        {safeUrl && (
                          <a
                            href={safeUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="btn-secondary"
                          >
                            <span>Checkout</span>
                            <ExternalLink size={12} />
                          </a>
                        )}

                        <button
                          type="button"
                          className="btn-secondary"
                          aria-label={`Remove ${item.product.name}`}
                          onClick={() => onRemoveItem(item.id)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
};
