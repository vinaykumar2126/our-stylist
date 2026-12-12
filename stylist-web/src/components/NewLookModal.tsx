import React, { useEffect, useState } from "react";
import { Loader2, Sparkles, X } from "lucide-react";
import { stylistApi } from "../lib/api";
import { sanitizeImageUrl } from "../lib/security";
import { formatMoney, type Job } from "../types/api";

interface NewLookModalProps {
  open: boolean;
  onClose: () => void;
  onJobCompleted: (job: Job) => void;
}

const PRESET_PROMPTS = [
  "Christmas party Saturday, cozy, under $100",
  "Outdoor sunset wedding in Napa this Saturday, $250 budget",
  "Cocktail gallery opening in SF, tailored minimalist, under $220",
];

export const NewLookModal: React.FC<NewLookModalProps> = ({
  open,
  onClose,
  onJobCompleted,
}) => {
  const [promptText, setPromptText] = useState(PRESET_PROMPTS[0]);
  const [job, setJob] = useState<Job | null>(null);
  const [ackMessage, setAckMessage] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open || !job || job.status !== "working") return;

    const timer = window.setInterval(() => {
      void stylistApi
        .getJob(job.id)
        .then((updated) => {
          setJob(updated);
          if (updated.status === "done") {
            window.clearInterval(timer);
          }
        })
        .catch((err) => {
          setErrorMsg(err instanceof Error ? err.message : "Failed to poll job status.");
          window.clearInterval(timer);
        });
    }, 1000); // UI demo polls quickly while matching GET /api/jobs/{id} staged progression

    return () => window.clearInterval(timer);
  }, [open, job]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const accepted = await stylistApi.startStyleJob(promptText);
      setAckMessage(accepted.message);
      const initialJob = await stylistApi.getJob(accepted.job_id);
      setJob(initialJob);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not start styling job.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="new-look-title">
      <div className="modal-card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: 12,
            marginBottom: 14,
          }}
        >
          <div>
            <p className="eyebrow">POST /api/style • Staged Async Pipeline</p>
            <h2 id="new-look-title" className="page-title" style={{ fontSize: 26 }}>
              Request New Event Looks
            </h2>
          </div>
          <button
            type="button"
            className="btn-secondary"
            aria-label="Close modal"
            onClick={onClose}
          >
            <X size={15} />
          </button>
        </div>

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <label htmlFor="style-request-input" className="field-label">
            Occasion, weather/vibe &amp; budget
          </label>
          <textarea
            id="style-request-input"
            rows={2}
            className="text-input"
            value={promptText}
            onChange={(e) => setPromptText(e.target.value)}
            placeholder="e.g. Christmas party Saturday, cozy, under $100"
          />

          <div className="pill-selector-group">
            {PRESET_PROMPTS.map((preset) => (
              <button
                key={preset}
                type="button"
                className="choice-pill"
                style={{ fontSize: 11 }}
                onClick={() => setPromptText(preset)}
              >
                {preset}
              </button>
            ))}
          </div>

          {errorMsg && (
            <div style={{ color: "var(--accent-burgundy)", fontSize: 13, fontWeight: 600 }}>
              {errorMsg}
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={submitting}>
              <Sparkles size={14} />
              <span>{submitting ? "Starting..." : "Style Me"}</span>
            </button>
          </div>
        </form>

        {ackMessage && (
          <div
            style={{
              marginTop: 18,
              padding: 14,
              borderRadius: 12,
              background: "var(--bg-linen)",
              border: "1px solid var(--border-warm)",
            }}
          >
            <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>
              Stylist: &ldquo;{ackMessage}&rdquo;
            </div>

            {job && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ fontSize: 12, color: "var(--text-secondary)", display: "flex", alignItems: "center", gap: 6 }}>
                  {job.status === "working" && <Loader2 size={13} />}
                  <span>
                    Job status: <strong>{job.status}</strong> ({job.looks.length} looks)
                  </span>
                </div>

                {job.looks.map((look) => (
                  <div
                    key={look.id}
                    style={{
                      background: "#ffffff",
                      border: "1px solid var(--border-warm)",
                      borderRadius: 10,
                      padding: "10px 12px",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 10,
                    }}
                  >
                    {look.tryon.status === "ready" && sanitizeImageUrl(look.tryon.image_url) && (
                      <img
                        className="tryon-thumb"
                        src={sanitizeImageUrl(look.tryon.image_url) ?? undefined}
                        alt={`You wearing ${look.title}`}
                      />
                    )}
                    <div style={{ flex: 1 }}>
                      <div style={{ fontSize: 13, fontWeight: 700 }}>{look.title}</div>
                      <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                        {formatMoney(look.total)} • Try-on: {look.tryon.status} • Critic:{" "}
                        {look.critic.status === "ready"
                          ? `${look.critic.score.toFixed(1)}/10`
                          : look.critic.status}
                      </div>
                    </div>
                  </div>
                ))}

                {job.status === "done" && (
                  <button
                    type="button"
                    className="btn-primary"
                    style={{ alignSelf: "flex-end", marginTop: 4 }}
                    onClick={() => {
                      onJobCompleted(job);
                      onClose();
                    }}
                  >
                    Load These Looks in Saved Looks
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
