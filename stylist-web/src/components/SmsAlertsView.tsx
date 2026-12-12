import React from "react";
import { CloudSnow, PackageCheck, Radio } from "lucide-react";
import { MOCK_PRODUCTS } from "../data/mockData";
import type { AlertTrigger, SmsDispatchLog } from "../types/api";
import { GarmentThumbnail } from "./FashionArtwork";

interface SmsAlertsViewProps {
  triggers: AlertTrigger[];
  logs: SmsDispatchLog[];
  onTriggerAlert: (trigger: AlertTrigger) => void;
}

export const SmsAlertsView: React.FC<SmsAlertsViewProps> = ({
  triggers,
  logs,
  onTriggerAlert,
}) => {
  return (
    <div>
      <div className="event-header-row">
        <div>
          <p className="eyebrow">Linq iMessage + Supabase Realtime</p>
          <h1 className="page-title">Live SMS &amp; Proactive Alerts</h1>
          <p className="page-subtitle">
            Monitor outbound iMessage/SMS dispatches and trigger proactive shipping-deadline or
            weather-shift reminders.
          </p>
        </div>

        <span className="status-pill">
          <Radio size={13} color="var(--accent-sage)" />
          <span>Webhook: Linq v2 • Active</span>
        </span>
      </div>

      <div className="alerts-grid-2">
        {triggers.map((trigger) => {
          const thumbProduct = trigger.productThumbnailId
            ? MOCK_PRODUCTS[trigger.productThumbnailId]
            : undefined;

          return (
            <div key={trigger.id} className="trigger-card">
              <div style={{ display: "flex", justifyContent: "space-between", gap: 14 }}>
                <div>
                  <span className={`trigger-badge ${trigger.kind}`}>
                    {trigger.kind === "shipping" ? (
                      <PackageCheck size={12} />
                    ) : (
                      <CloudSnow size={12} />
                    )}
                    {trigger.badgeLabel}
                  </span>

                  <h2
                    style={{
                      fontFamily: "var(--font-serif)",
                      fontSize: 21,
                      margin: "10px 0 6px",
                    }}
                  >
                    {trigger.title}
                  </h2>

                  <p style={{ margin: 0, fontSize: 13.5, color: "var(--text-secondary)" }}>
                    &ldquo;{trigger.body}&rdquo;
                  </p>
                </div>

                {thumbProduct && (
                  <GarmentThumbnail
                    category={thumbProduct.category}
                    colors={thumbProduct.colors}
                  />
                )}

                {trigger.temperatureBadge && (
                  <div
                    style={{
                      background: "var(--bg-ink)",
                      color: "#ffffff",
                      borderRadius: 10,
                      width: 46,
                      height: 46,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontSize: 13,
                      fontWeight: 700,
                      flexShrink: 0,
                    }}
                  >
                    {trigger.temperatureBadge}
                  </div>
                )}
              </div>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                  paddingTop: 12,
                  borderTop: "1px solid var(--border-subtle)",
                }}
              >
                <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  Target: {trigger.targetLine}
                </span>

                <button
                  type="button"
                  className={trigger.kind === "shipping" ? "btn-primary" : "btn-secondary"}
                  onClick={() => onTriggerAlert(trigger)}
                >
                  {trigger.ctaLabel}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      <section className="logs-table-wrap">
        <div
          style={{
            padding: "16px 18px",
            borderBottom: "1px solid var(--border-warm)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
          <div>
            <h2 style={{ fontFamily: "var(--font-serif)", fontSize: 20, margin: 0 }}>
              Outbound iMessage &amp; SMS Logs
            </h2>
            <p className="page-subtitle" style={{ fontSize: 12, marginTop: 3 }}>
              Synced with Supabase outfit_sessions &amp; group_votes (PII masked in UI)
            </p>
          </div>
          <span className="budget-pill">{logs.length} dispatches</span>
        </div>

        <table className="logs-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Channel / Type</th>
              <th>Recipient</th>
              <th>Message Body</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {logs.map((log) => (
              <tr key={log.id}>
                <td style={{ whiteSpace: "nowrap", color: "var(--text-muted)" }}>{log.time}</td>
                <td style={{ whiteSpace: "nowrap", fontWeight: 600 }}>{log.channelType}</td>
                <td style={{ whiteSpace: "nowrap", color: "var(--text-secondary)" }}>
                  {log.recipientMasked}
                </td>
                <td>{log.messageBody}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <span
                    className="in-cart-badge"
                    style={
                      log.status === "0.6s ack"
                        ? { background: "var(--bg-linen)", color: "var(--text-primary)" }
                        : undefined
                    }
                  >
                    {log.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
};
