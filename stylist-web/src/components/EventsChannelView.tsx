import React from "react";
import { Bell, CheckCircle2, Heart, MessageCircle, Sparkles } from "lucide-react";
import { formatMoney, type EventContext, type Look, type LookMeta, type SmsDispatchLog } from "../types/api";
import { LookArtwork } from "./FashionArtwork";

interface EventsChannelViewProps {
  eventContext: EventContext;
  looks: Look[];
  lookMeta: Record<string, LookMeta>;
  logs: SmsDispatchLog[];
  onVoteLook: (lookId: string) => void;
  onTallyPoll: () => void;
  onOpenSavedLooks: () => void;
}

export const EventsChannelView: React.FC<EventsChannelViewProps> = ({
  eventContext,
  looks,
  lookMeta,
  logs,
  onVoteLook,
  onTallyPoll,
  onOpenSavedLooks,
}) => {
  const winnerLook = looks.find((l) => lookMeta[l.id]?.isWinner) ?? looks[1] ?? looks[0];
  const proactiveLogs = logs.filter((l) => l.channelType.startsWith("Proactive")).slice(0, 2);

  return (
    <div>
      <div className="event-header-row">
        <div>
          <p className="eyebrow">Multi-Channel Experience • Linq + Group Voting + Proactive</p>
          <h1 className="page-title">Events &amp; iMessage Channels</h1>
          <p className="page-subtitle">
            Same Stylist brain across 1:1 iMessage, group chat Tapback polls, and proactive iOS
            notifications.
          </p>
        </div>

        <button type="button" className="btn-primary" onClick={onOpenSavedLooks}>
          Open {eventContext.title} Looks
        </button>
      </div>

      <div className="phones-grid">
        {/* Phone 1: 1:1 Individual */}
        <article className="phone-frame">
          <div className="phone-header">
            <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600 }}>
              1. iMessage — 1:1 Individual
            </span>
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 2 }}>
              <span
                style={{
                  width: 24,
                  height: 24,
                  borderRadius: "50%",
                  background: "var(--bg-ink)",
                  color: "#fff",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontFamily: "var(--font-serif)",
                  fontSize: 12,
                }}
              >
                S
              </span>
              <strong style={{ fontSize: 13 }}>Stylist</strong>
              <CheckCircle2 size={13} color="#0a84ff" />
            </div>
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Linq • iMessage</span>
          </div>

          <div
            style={{
              padding: 14,
              display: "flex",
              flexDirection: "column",
              gap: 10,
              flex: 1,
            }}
          >
            <div className="imessage-bubble-user">
              Outdoor sunset wedding in Napa this Saturday,{" "}
              {formatMoney({ amount_cents: eventContext.budgetCents, currency: "USD" })} budget
            </div>

            <div className="imessage-bubble-stylist">
              On it! Scouting 3 looks around your Zara cart &amp; trying them on...
            </div>
            <span style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
              0.6s ack • OpenAI Shopper + VTO
            </span>

            {winnerLook && (
              <div
                style={{
                  border: "1px solid var(--border-warm)",
                  borderRadius: 14,
                  overflow: "hidden",
                }}
              >
                <div style={{ height: 170, position: "relative" }}>
                  <LookArtwork variant="napa-terracotta" mode="tryon" />
                  <span className="look-score-pill">
                    <Sparkles size={10} style={{ marginRight: 3 }} />
                    {winnerLook.critic.status === "ready"
                      ? `${winnerLook.critic.score.toFixed(1)}/10`
                      : "9.4/10"}
                  </span>
                </div>
                <div style={{ padding: 10, fontSize: 12 }}>
                  <strong>Google Virtual Try-On • Look 2</strong>
                  <div style={{ color: "var(--accent-burgundy)", fontWeight: 600, marginTop: 2 }}>
                    Palette 9.6 • Venue 9.4
                  </div>
                  <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                    Nebius Critic:{" "}
                    {winnerLook.critic.status === "ready"
                      ? winnerLook.critic.reason
                      : "Warm dusk tone flatters golden hour."}
                  </div>
                </div>
              </div>
            )}
          </div>
        </article>

        {/* Phone 2: Group Chat Friends Vote */}
        <article className="phone-frame">
          <div className="phone-header">
            <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600 }}>
              2. iMessage — Group Chat Friends Vote
            </span>
            <strong style={{ fontSize: 13.5, marginTop: 2 }}>{eventContext.groupName}</strong>
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>4 people + @Stylist</span>
          </div>

          <div
            style={{
              padding: 14,
              display: "flex",
              flexDirection: "column",
              gap: 9,
              flex: 1,
            }}
          >
            <div className="imessage-bubble-stylist" style={{ fontSize: 12 }}>
              <strong>Maya:</strong> Wait are we doing cocktail or garden chic for Napa?
            </div>
            <div className="imessage-bubble-user" style={{ fontSize: 12 }}>
              @Stylist drop 3 Napa wedding looks under $250 so we can vote
            </div>

            <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600 }}>
              @Stylist • Tapback ♥ or click below to vote
            </div>

            {looks.slice(0, 3).map((look, idx) => {
              const meta = lookMeta[look.id];
              const isWin = Boolean(meta?.isWinner);
              return (
                <div
                  key={look.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    padding: "8px 10px",
                    borderRadius: 12,
                    border: isWin
                      ? "1.5px solid var(--accent-burgundy)"
                      : "1px solid var(--border-warm)",
                    background: isWin ? "var(--accent-burgundy-soft)" : "#fff",
                  }}
                >
                  <div>
                    <div style={{ fontSize: 10.5, fontWeight: 700, color: "var(--text-muted)" }}>
                      LOOK {idx + 1} • {formatMoney(look.total)}
                    </div>
                    <div style={{ fontSize: 12.5, fontWeight: 700 }}>
                      {meta?.subtitle ?? look.title}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                      Critic {look.critic.status === "ready" ? look.critic.score.toFixed(1) : "—"}/10
                    </div>
                  </div>
                  <button
                    type="button"
                    className="vote-pill"
                    onClick={() => onVoteLook(look.id)}
                  >
                    <Heart size={11} fill="currentColor" />
                    <span>{meta?.votes ?? 1}</span>
                  </button>
                </div>
              );
            })}

            <button
              type="button"
              className="btn-dark"
              style={{ alignSelf: "flex-end" }}
              onClick={onTallyPoll}
            >
              <MessageCircle size={13} />
              <span>@Stylist tally</span>
            </button>

            {winnerLook && (
              <div
                style={{
                  background: "var(--accent-burgundy)",
                  color: "#fff",
                  borderRadius: 10,
                  padding: "8px 12px",
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: 12,
                  fontWeight: 700,
                }}
              >
                <span>
                  ★ {winnerLook.title} Wins ({lookMeta[winnerLook.id]?.votes ?? 3} Votes)
                </span>
                <span>{formatMoney(winnerLook.total)}</span>
              </div>
            )}
          </div>
        </article>

        {/* Phone 3: iOS Lock Screen — Proactive Stylist */}
        <article className="phone-frame lockscreen">
          <div style={{ padding: "18px 18px 10px", textAlign: "center" }}>
            <div style={{ fontSize: 12, opacity: 0.75 }}>Thursday, December 10</div>
            <div
              style={{
                fontFamily: "var(--font-serif)",
                fontSize: 52,
                fontWeight: 700,
                lineHeight: 1.05,
                margin: "4px 0 8px",
              }}
            >
              9:41
            </div>
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                fontSize: 11,
                padding: "4px 12px",
                borderRadius: 999,
                background: "rgba(255,255,255,0.1)",
                color: "#f8b4c0",
              }}
            >
              <Bell size={11} />
              Proactive Stylist • It Texts You First
            </span>
          </div>

          <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 12 }}>
            {proactiveLogs.length > 0 ? (
              proactiveLogs.map((log) => (
                <div
                  key={log.id}
                  style={{
                    background: "rgba(255, 255, 255, 0.1)",
                    border: "1px solid rgba(255, 255, 255, 0.16)",
                    borderRadius: 14,
                    padding: 12,
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: 11,
                      opacity: 0.75,
                      marginBottom: 4,
                    }}
                  >
                    <strong>Stylist • iMessage</strong>
                    <span>{log.time}</span>
                  </div>
                  <div style={{ fontSize: 12.5, lineHeight: 1.4 }}>{log.messageBody}</div>
                </div>
              ))
            ) : (
              <div
                style={{
                  background: "rgba(255, 255, 255, 0.08)",
                  borderRadius: 14,
                  padding: 12,
                  fontSize: 12.5,
                }}
              >
                Trigger a shipping or weather alert in SMS &amp; Alerts to preview it here.
              </div>
            )}

            <div
              style={{
                background: "rgba(255, 255, 255, 0.1)",
                border: "1px solid rgba(255, 255, 255, 0.16)",
                borderRadius: 14,
                padding: 12,
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: 11,
                  opacity: 0.75,
                  marginBottom: 4,
                }}
              >
                <strong>Stylist • iMessage</strong>
                <span>18m ago</span>
              </div>
              <div style={{ fontSize: 12.5, lineHeight: 1.4 }}>
                Party tomorrow in SF, it&apos;ll be 45°F — bring the coat.
              </div>
              <div style={{ fontSize: 11, opacity: 0.7, marginTop: 6 }}>
                45°F • San Francisco • Calendar Synced
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>
  );
};
