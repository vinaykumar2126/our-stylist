import React, { useRef, useState } from "react";
import { ArrowRight, Check, Plus, Trash2, Upload, X } from "lucide-react";
import { maskPhone } from "../lib/security";
import { formatMoney, type OnboardingProfile, type User } from "../types/api";
import { LookArtwork } from "./FashionArtwork";

interface OnboardingViewProps {
  user: User;
  profile: OnboardingProfile;
  onUpdateProfile: (patch: Partial<OnboardingProfile>) => void;
  onUpdateSizes: (sizes: { top?: string | null; bottom?: string | null; shoes?: string | null }) => Promise<void>;
  onUploadPhoto: (file: File) => Promise<void>;
  onDeletePhoto: () => Promise<void>;
  onCompleteOnboarding: () => void;
}

const VIBE_OPTIONS = ["Tailored", "Minimalist", "Cocktail", "Streetwear", "Coastal"];
const DEFAULT_RETAILERS = new Set(["Zara", "Nordstrom", "ASOS", "Reformation", "COS", "Mango"]);
const SUGGESTED_RETAILERS = ["Aritzia", "Revolve", "SSENSE", "Uniqlo", "Shopbop", "Sezane"];

export const OnboardingView: React.FC<OnboardingViewProps> = ({
  user,
  profile,
  onUpdateProfile,
  onUpdateSizes,
  onUploadPhoto,
  onDeletePhoto,
  onCompleteOnboarding,
}) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [newRetailerName, setNewRetailerName] = useState("");
  const [retailerError, setRetailerError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const toggleVibe = (vibe: string) => {
    const exists = profile.vibes.includes(vibe);
    const next = exists ? profile.vibes.filter((v) => v !== vibe) : [...profile.vibes, vibe];
    onUpdateProfile({ vibes: next });
  };

  const toggleRetailer = (retailer: string) => {
    const exists = profile.connectedRetailers.includes(retailer);
    const next = exists
      ? profile.connectedRetailers.filter((r) => r !== retailer)
      : [...profile.connectedRetailers, retailer];
    onUpdateProfile({ connectedRetailers: next });
  };

  const addRetailer = (rawName: string) => {
    const cleaned = rawName.trim().replace(/\s+/g, " ");
    if (cleaned.length < 2 || cleaned.length > 40) {
      setRetailerError("Enter a shopping app name between 2 and 40 characters.");
      return;
    }
    const duplicate = profile.availableRetailers.find(
      (r) => r.toLowerCase() === cleaned.toLowerCase(),
    );
    if (duplicate) {
      setRetailerError(`${duplicate} is already in your shopping apps list.`);
      if (!profile.connectedRetailers.includes(duplicate)) {
        onUpdateProfile({
          connectedRetailers: [...profile.connectedRetailers, duplicate],
        });
      }
      return;
    }
    setRetailerError(null);
    onUpdateProfile({
      availableRetailers: [...profile.availableRetailers, cleaned],
      connectedRetailers: [...profile.connectedRetailers, cleaned],
    });
    setNewRetailerName("");
  };

  const removeCustomRetailer = (retailer: string) => {
    onUpdateProfile({
      availableRetailers: profile.availableRetailers.filter((r) => r !== retailer),
      connectedRetailers: profile.connectedRetailers.filter((r) => r !== retailer),
    });
  };

  const cycleFitLength = () => {
    const order: OnboardingProfile["petiteOrTall"][] = ["Standard", "Petite", "Tall"];
    const next = order[(order.indexOf(profile.petiteOrTall) + 1) % order.length];
    onUpdateProfile({ petiteOrTall: next });
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setPhotoError(null);
    setUploading(true);
    try {
      await onUploadPhoto(file);
    } catch (err) {
      setPhotoError(err instanceof Error ? err.message : "Could not validate photo.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  return (
    <div className="onboarding-shell">
      <div className="event-header-row" style={{ marginBottom: 16 }}>
        <div>
          <p className="eyebrow">Dressing Room Setup</p>
          <h1 className="page-title" style={{ fontSize: 30 }}>
            Onboarding &amp; Fitting Room Profile
          </h1>
        </div>
      </div>

      <div className="onboarding-grid">
        {/* Left: 3-Step Wizard */}
        <section className="card-panel">
          <div className="stepper-bar" role="tablist" aria-label="Onboarding Steps">
            <button
              type="button"
              role="tab"
              aria-selected={step === 1}
              className={`step-pill ${step === 1 ? "active" : ""}`}
              onClick={() => setStep(1)}
            >
              1. Profile &amp; Phone
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={step === 2}
              className={`step-pill ${step === 2 ? "active" : ""}`}
              onClick={() => setStep(2)}
            >
              2. Fitting Room Photo
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={step === 3}
              className={`step-pill ${step === 3 ? "active" : ""}`}
              onClick={() => setStep(3)}
            >
              3. Shopping Apps &amp; Carts
            </button>
          </div>

          {step === 1 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              <div>
                <h2 style={{ fontFamily: "var(--font-serif)", fontSize: 26, margin: "0 0 6px" }}>
                  Your Dressing Room Profile
                </h2>
                <p className="page-subtitle" style={{ marginTop: 0 }}>
                  Connect your iPhone number so Stylist can text you curated looks and virtual
                  try-ons.
                </p>
              </div>

              <div className="form-grid-2">
                <div>
                  <label htmlFor="onboarding-name" className="field-label">
                    Full name
                  </label>
                  <input
                    id="onboarding-name"
                    type="text"
                    className="text-input"
                    value={profile.fullName}
                    onChange={(e) => onUpdateProfile({ fullName: e.target.value })}
                  />
                </div>

                <div>
                  <label htmlFor="onboarding-phone" className="field-label">
                    Phone (E.164)
                  </label>
                  <input
                    id="onboarding-phone"
                    type="tel"
                    className="text-input"
                    value={profile.phoneE164}
                    onChange={(e) => onUpdateProfile({ phoneE164: e.target.value })}
                  />
                  <p className="helper-green">
                    Prefilled from ?phone= SMS • Masked as {maskPhone(profile.phoneE164)}
                  </p>
                </div>
              </div>

              <div>
                <span className="field-label">Standard Fit &amp; Sizing</span>
                <div className="pill-selector-group">
                  <button
                    type="button"
                    className="choice-pill active"
                    onClick={() => {
                      const sizes = ["XS", "S", "M", "L", "XL"];
                      const next =
                        sizes[(sizes.indexOf(user.sizes.top ?? "M") + 1) % sizes.length];
                      void onUpdateSizes({ top: next });
                    }}
                  >
                    Top {user.sizes.top ?? "M"}
                  </button>
                  <button
                    type="button"
                    className="choice-pill active"
                    onClick={() => {
                      const sizes = ["XS", "S", "M", "L", "30x30", "32x30"];
                      const next =
                        sizes[(sizes.indexOf(user.sizes.bottom ?? "M") + 1) % sizes.length];
                      void onUpdateSizes({ bottom: next });
                    }}
                  >
                    Bottom {user.sizes.bottom ?? "M"}
                  </button>
                  <button
                    type="button"
                    className="choice-pill active"
                    onClick={() => {
                      const sizes = ["7", "8", "9", "10", "11"];
                      const next =
                        sizes[(sizes.indexOf(user.sizes.shoes ?? "9") + 1) % sizes.length];
                      void onUpdateSizes({ shoes: next });
                    }}
                  >
                    Shoe {user.sizes.shoes ?? "9"}
                  </button>
                  <button type="button" className="choice-pill" onClick={cycleFitLength}>
                    {profile.petiteOrTall === "Standard"
                      ? "+ Petite / Tall"
                      : `Fit: ${profile.petiteOrTall}`}
                  </button>
                </div>
              </div>

              <div className="budget-box">
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                  <strong>Typical Event Look Budget</strong>
                  <strong style={{ color: "var(--accent-burgundy)" }}>
                    {formatMoney({ amount_cents: profile.budgetCents, currency: "USD" })}
                  </strong>
                </div>
                <input
                  type="range"
                  min={7500}
                  max={80000}
                  step={2500}
                  value={profile.budgetCents}
                  onChange={(e) => onUpdateProfile({ budgetCents: Number(e.target.value) })}
                  className="budget-slider"
                  aria-label="Typical Event Look Budget"
                />
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    fontSize: 11,
                    color: "var(--text-muted)",
                  }}
                >
                  <span>$75</span>
                  <span>$400</span>
                  <span>$800</span>
                </div>
              </div>

              <div>
                <span className="field-label">Style Vibes</span>
                <div className="pill-selector-group">
                  {VIBE_OPTIONS.map((vibe) => (
                    <button
                      key={vibe}
                      type="button"
                      className={`choice-pill ${profile.vibes.includes(vibe) ? "active" : ""}`}
                      onClick={() => toggleVibe(vibe)}
                    >
                      {vibe}
                    </button>
                  ))}
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 6 }}>
                <button type="button" className="btn-primary" onClick={() => setStep(2)}>
                  <span>Continue to Fitting Room Photo</span>
                  <ArrowRight size={15} />
                </button>
              </div>
            </div>
          )}

          {step === 2 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              <div>
                <h2 style={{ fontFamily: "var(--font-serif)", fontSize: 26, margin: "0 0 6px" }}>
                  Full-Body Fitting Room Photo
                </h2>
                <p className="page-subtitle" style={{ marginTop: 0 }}>
                  Stored in private storage and returned only via short-lived signed URLs. Text
                  &ldquo;delete my photo&rdquo; anytime to purge.
                </p>
              </div>

              <div
                style={{
                  background: "var(--bg-linen)",
                  border: "1px dashed var(--border-warm)",
                  borderRadius: 12,
                  padding: 18,
                  fontSize: 13,
                  lineHeight: 1.5,
                }}
              >
                <strong>Best results tip:</strong> Ask a friend to take it from a few steps back,
                using 2× zoom, arms relaxed, good light.
                <div style={{ marginTop: 12, display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".jpg,.jpeg,.png,.webp,.heic,image/jpeg,image/png,image/webp,image/heic"
                    onChange={handleFileChange}
                    style={{ display: "none" }}
                  />
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload size={14} />
                    <span>{user.has_photo ? "Replace Photo" : "Upload Full-Body Photo"}</span>
                  </button>

                  {user.has_photo && (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => void onDeletePhoto()}
                    >
                      <Trash2 size={14} />
                      <span>Delete Photo</span>
                    </button>
                  )}
                </div>
                {photoError && (
                  <p style={{ color: "var(--accent-burgundy)", marginTop: 10, fontWeight: 600 }}>
                    {photoError}
                  </p>
                )}
              </div>

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 14,
                  padding: 12,
                  borderRadius: 12,
                  border: "1px solid var(--border-warm)",
                }}
              >
                <div style={{ width: 72, height: 90, borderRadius: 8, overflow: "hidden" }}>
                  <LookArtwork
                    variant="napa-terracotta"
                    mode="tryon"
                    customPhotoUrl={user.photo_url}
                  />
                </div>
                <div>
                  <div style={{ fontSize: 13.5, fontWeight: 700 }}>
                    {!user.has_photo
                      ? "No photo stored (try-on will be skipped)"
                      : user.photo_url?.startsWith("blob:")
                        ? "Custom fitting room photo uploaded (mock mode)"
                        : user.photo_url
                          ? "Your full-body photo is saved and ready for try-on"
                          : "Sample editorial silhouette active (mock mode)"}
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                    Endpoint contract: <code>POST /api/photo</code> (multipart/form-data, ≤25 MB)
                  </div>
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", marginTop: 6 }}>
                <button type="button" className="btn-secondary" onClick={() => setStep(1)}>
                  ← Back
                </button>
                <button type="button" className="btn-primary" onClick={() => setStep(3)}>
                  <span>Continue to Shopping Apps &amp; Carts</span>
                  <ArrowRight size={15} />
                </button>
              </div>
            </div>
          )}

          {step === 3 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              <div>
                <h2 style={{ fontFamily: "var(--font-serif)", fontSize: 26, margin: "0 0 6px" }}>
                  Shopping Apps &amp; Carts
                </h2>
                <p className="page-subtitle" style={{ marginTop: 0 }}>
                  Choose the curated retailers Stylist prioritizes when assembling outfits under{" "}
                  {formatMoney({ amount_cents: profile.budgetCents, currency: "USD" })}.
                </p>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                {profile.availableRetailers.map((retailer) => {
                  const active = profile.connectedRetailers.includes(retailer);
                  const isCustom = !DEFAULT_RETAILERS.has(retailer);
                  return (
                    <div
                      key={retailer}
                      className="retailer-item-card"
                      style={{
                        borderColor: active ? "var(--accent-burgundy)" : "var(--border-warm)",
                        background: active ? "var(--accent-burgundy-soft)" : "var(--bg-surface)",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 8,
                        }}
                      >
                        <button
                          type="button"
                          onClick={() => toggleRetailer(retailer)}
                          style={{
                            flex: 1,
                            background: "transparent",
                            border: "none",
                            padding: 0,
                            textAlign: "left",
                            cursor: "pointer",
                            color: "inherit",
                            display: "flex",
                            flexDirection: "column",
                            gap: 4,
                          }}
                        >
                          <div
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              width: "100%",
                            }}
                          >
                            <strong style={{ fontSize: 13.5 }}>{retailer}</strong>
                            {active && <Check size={14} color="var(--accent-burgundy)" />}
                          </div>
                          <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                            {active ? "Synced for shoppable carts" : "Click to connect"}
                          </span>
                        </button>

                        {isCustom && (
                          <button
                            type="button"
                            aria-label={`Remove ${retailer}`}
                            title={`Remove ${retailer}`}
                            onClick={() => removeCustomRetailer(retailer)}
                            style={{
                              background: "transparent",
                              border: "none",
                              color: "var(--text-muted)",
                              cursor: "pointer",
                              padding: 4,
                              display: "inline-flex",
                              alignSelf: "flex-start",
                            }}
                          >
                            <X size={13} />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div
                style={{
                  background: "var(--bg-linen)",
                  border: "1px solid var(--border-warm)",
                  borderRadius: 12,
                  padding: 14,
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                <label htmlFor="add-shopping-app-input" className="field-label" style={{ marginBottom: 0 }}>
                  Add more shopping apps
                </label>
                <div style={{ display: "flex", gap: 8 }}>
                  <input
                    id="add-shopping-app-input"
                    type="text"
                    className="text-input"
                    value={newRetailerName}
                    maxLength={40}
                    placeholder="e.g. Aritzia, Everlane, Revolve..."
                    onChange={(e) => {
                      setNewRetailerName(e.target.value);
                      if (retailerError) setRetailerError(null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addRetailer(newRetailerName);
                      }
                    }}
                  />
                  <button
                    type="button"
                    className="btn-dark"
                    style={{ whiteSpace: "nowrap" }}
                    onClick={() => addRetailer(newRetailerName)}
                  >
                    <Plus size={14} />
                    <span>Add App</span>
                  </button>
                </div>

                {retailerError && (
                  <p style={{ margin: 0, fontSize: 12, fontWeight: 600, color: "var(--accent-burgundy)" }}>
                    {retailerError}
                  </p>
                )}

                {SUGGESTED_RETAILERS.some(
                  (s) => !profile.availableRetailers.some((r) => r.toLowerCase() === s.toLowerCase()),
                ) && (
                  <div className="pill-selector-group">
                    {SUGGESTED_RETAILERS.filter(
                      (s) =>
                        !profile.availableRetailers.some((r) => r.toLowerCase() === s.toLowerCase()),
                    ).map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        className="choice-pill"
                        style={{ fontSize: 11.5, padding: "5px 11px" }}
                        onClick={() => addRetailer(suggestion)}
                      >
                        + {suggestion}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", marginTop: 6 }}>
                <button type="button" className="btn-secondary" onClick={() => setStep(2)}>
                  ← Back
                </button>
                <button type="button" className="btn-primary" onClick={onCompleteOnboarding}>
                  <span>Finish &amp; Open Saved Looks</span>
                  <ArrowRight size={15} />
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
