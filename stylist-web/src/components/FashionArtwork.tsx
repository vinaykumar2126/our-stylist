import React, { useState } from "react";
import { sanitizeImageUrl } from "../lib/security";
import type { LookIllustrationVariant, TryOn } from "../types/api";

interface LookArtworkProps {
  variant: LookIllustrationVariant;
  mode: "tryon" | "scene";
  customPhotoUrl?: string | null;
  /** The look's try-on result from the API; a ready photo replaces the illustration. */
  tryon?: TryOn;
  title?: string;
}

const TRYON_STATUS_LABEL: Partial<Record<TryOn["status"], string>> = {
  pending: "Creating your try-on…",
  skipped: "Add a full-body photo to see yourself in this look",
  failed: "Try-on unavailable for this look",
};

/** The real try-on photo when available; otherwise the illustration with a status note. */
export const LookArtwork: React.FC<LookArtworkProps> = (props) => {
  const { mode, tryon, title } = props;
  const [photoBroken, setPhotoBroken] = useState(false);
  const photoUrl = tryon?.status === "ready" ? sanitizeImageUrl(tryon.image_url) : null;

  if (mode === "tryon" && photoUrl && !photoBroken) {
    return (
      <img
        className="tryon-photo"
        src={photoUrl}
        alt={title ? `You wearing ${title}` : "Your virtual try-on"}
        loading="lazy"
        onError={() => setPhotoBroken(true)}
      />
    );
  }

  // No look-specific try-on (e.g. the onboarding preview): show the user's own saved photo.
  // Look cards always pass `tryon`, so a card never passes off the plain photo as a try-on.
  const ownPhotoUrl = !tryon && mode === "tryon" ? sanitizeImageUrl(props.customPhotoUrl) : null;
  if (ownPhotoUrl && !photoBroken) {
    return (
      <img
        className="tryon-photo"
        src={ownPhotoUrl}
        alt="Your full-body photo"
        onError={() => setPhotoBroken(true)}
      />
    );
  }

  const status = mode === "tryon" && tryon ? TRYON_STATUS_LABEL[tryon.status] : undefined;
  return (
    <>
      <IllustratedLook {...props} />
      {status && (
        <div className={`tryon-status ${tryon?.status === "pending" ? "is-pending" : ""}`}>
          {status}
        </div>
      )}
    </>
  );
};

/**
 * Editorial SVG lookbook illustration for mock mode so zero real-person photos
 * or unverified external image CDNs are required.
 */
const IllustratedLook: React.FC<LookArtworkProps> = ({
  variant,
  mode,
  customPhotoUrl,
}) => {
  if (customPhotoUrl && customPhotoUrl.startsWith("blob:") && mode === "tryon") {
    return (
      <img
        src={customPhotoUrl}
        alt="Uploaded fitting room photo"
        style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
      />
    );
  }

  const palette = {
    "napa-ivory": {
      skyTop: mode === "scene" ? "#f6d7b0" : "#f2eee8",
      skyBottom: mode === "scene" ? "#e4ab74" : "#e5dfd6",
      hill: "#6e7c4d",
      hillBack: "#929c6a",
      garmentMain: "#f7f4ee",
      garmentShade: "#dfd7ca",
      accent: "#c9a86a",
    },
    "napa-terracotta": {
      skyTop: mode === "scene" ? "#f8c982" : "#f2ece6",
      skyBottom: mode === "scene" ? "#dc7c4c" : "#e6dcd4",
      hill: "#617242",
      hillBack: "#848e58",
      garmentMain: "#b55243",
      garmentShade: "#8f3b2e",
      accent: "#d9b36c",
    },
    "napa-olive": {
      skyTop: mode === "scene" ? "#f4d9a6" : "#eff1ec",
      skyBottom: mode === "scene" ? "#c79e65" : "#dfe3da",
      hill: "#556841",
      hillBack: "#7a8b5f",
      garmentMain: "#6d7d59",
      garmentShade: "#526142",
      accent: "#d2b172",
    },
    "holiday-knit": {
      skyTop: mode === "scene" ? "#262238" : "#f1ece6",
      skyBottom: mode === "scene" ? "#4a3346" : "#e3dcd3",
      hill: "#36334a",
      hillBack: "#4c4660",
      garmentMain: "#f4ede2",
      garmentShade: "#d9cebe",
      accent: "#a63a50",
    },
  }[variant];

  return (
    <svg
      viewBox="0 0 320 400"
      width="100%"
      height="100%"
      role="img"
      aria-label={`Stylist ${mode === "scene" ? "At the Event" : "Virtual Try-On"} preview`}
      style={{ display: "block" }}
    >
      <defs>
        <linearGradient id={`bg-${variant}-${mode}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={palette.skyTop} />
          <stop offset="100%" stopColor={palette.skyBottom} />
        </linearGradient>
      </defs>

      <rect width="320" height="400" fill={`url(#bg-${variant}-${mode})`} />

      {mode === "scene" ? (
        <>
          {variant === "holiday-knit" ? (
            <>
              <circle cx="62" cy="54" r="3" fill="#f9d98b" opacity="0.85" />
              <circle cx="122" cy="36" r="2.5" fill="#f9d98b" opacity="0.7" />
              <circle cx="242" cy="48" r="3.5" fill="#f9d98b" opacity="0.9" />
              <circle cx="282" cy="76" r="2" fill="#f9d98b" opacity="0.75" />
              <path d="M0 300 Q160 272 320 300 L320 400 L0 400 Z" fill="#2d2433" />
            </>
          ) : (
            <>
              <circle cx="248" cy="84" r="36" fill="#fff0c9" opacity="0.7" />
              <path d="M0 245 Q110 218 220 242 T320 232 L320 400 L0 400 Z" fill={palette.hillBack} opacity="0.7" />
              <path d="M0 282 Q95 262 215 280 T320 270 L320 400 L0 400 Z" fill={palette.hill} opacity="0.9" />
              {/* Vineyard rows */}
              <line x1="28" y1="295" x2="88" y2="395" stroke="#3c4b2a" strokeWidth="4" opacity="0.45" />
              <line x1="292" y1="290" x2="232" y2="395" stroke="#3c4b2a" strokeWidth="4" opacity="0.45" />
            </>
          )}
        </>
      ) : (
        <>
          {/* Clean studio fitting room backdrop */}
          <rect x="28" y="24" width="264" height="352" rx="12" fill="none" stroke="#d9d1c5" strokeWidth="1.5" />
          <line x1="0" y1="348" x2="320" y2="348" stroke="#d9d1c5" strokeWidth="1" />
        </>
      )}

      {/* Stylized minimalist mannequin / editorial silhouette */}
      <ellipse cx="160" cy="356" rx="44" ry="8" fill="#141320" opacity="0.16" />

      {/* Neck & stylized head */}
      <circle cx="160" cy="74" r="18" fill="#d9b296" />
      <path d="M142 72 Q160 44 178 72 Q176 54 160 52 Q144 54 142 72 Z" fill="#3a2822" />
      <rect x="155" y="90" width="10" height="16" rx="4" fill="#d9b296" />

      {/* Arms */}
      <path d="M132 114 L112 214 L122 216 L140 132 Z" fill="#d9b296" />
      <path d="M188 114 L208 214 L198 216 L180 132 Z" fill="#d9b296" />

      {/* Legs */}
      <rect x="145" y="266" width="10" height="78" rx="4" fill="#d4ab8d" />
      <rect x="165" y="266" width="10" height="78" rx="4" fill="#d4ab8d" />

      {/* Outfit silhouette per variant */}
      {variant === "napa-ivory" && (
        <>
          {/* Tailored linen blazer + wide trousers */}
          <path d="M130 110 L190 110 L196 205 L124 205 Z" fill={palette.garmentMain} stroke={palette.garmentShade} strokeWidth="1.5" />
          <path d="M148 110 L160 154 L172 110" fill="none" stroke={palette.garmentShade} strokeWidth="1.5" />
          <path d="M134 200 L158 200 L155 338 L128 338 Z" fill={palette.garmentMain} stroke={palette.garmentShade} strokeWidth="1.2" />
          <path d="M162 200 L186 200 L192 338 L165 338 Z" fill={palette.garmentMain} stroke={palette.garmentShade} strokeWidth="1.2" />
          <rect x="132" y="340" width="18" height="8" rx="4" fill="#e6ddd0" />
          <rect x="170" y="340" width="18" height="8" rx="4" fill="#e6ddd0" />
        </>
      )}

      {variant === "napa-terracotta" && (
        <>
          {/* Bias satin midi slip dress + strappy gold heels */}
          <line x1="145" y1="106" x2="145" y2="126" stroke={palette.garmentMain} strokeWidth="2.5" />
          <line x1="175" y1="106" x2="175" y2="126" stroke={palette.garmentMain} strokeWidth="2.5" />
          <path
            d="M138 124 Q160 132 182 124 L196 292 Q160 302 124 292 Z"
            fill={palette.garmentMain}
            stroke={palette.garmentShade}
            strokeWidth="1.5"
          />
          <path d="M145 162 Q162 225 142 290" fill="none" stroke={palette.garmentShade} strokeWidth="1.2" opacity="0.55" />
          <rect x="142" y="340" width="14" height="7" rx="3" fill={palette.accent} />
          <rect x="164" y="340" width="14" height="7" rx="3" fill={palette.accent} />
          {/* Woven clutch */}
          <rect x="195" y="206" width="22" height="14" rx="3" fill="#d9be94" stroke="#b59465" strokeWidth="1" />
        </>
      )}

      {variant === "napa-olive" && (
        <>
          {/* Pleated olive wrap dress */}
          <path
            d="M132 110 L188 110 L202 284 Q160 294 118 284 Z"
            fill={palette.garmentMain}
            stroke={palette.garmentShade}
            strokeWidth="1.5"
          />
          <path d="M136 112 L176 172 L126 172" fill="none" stroke={palette.garmentShade} strokeWidth="1.8" />
          <line x1="130" y1="172" x2="190" y2="172" stroke={palette.garmentShade} strokeWidth="2.5" />
          <rect x="142" y="340" width="14" height="7" rx="3" fill="#c8b8a2" />
          <rect x="164" y="340" width="14" height="7" rx="3" fill="#c8b8a2" />
        </>
      )}

      {variant === "holiday-knit" && (
        <>
          {/* Cream cable-knit sweater + dark-wash jeans */}
          <path d="M128 110 L192 110 L194 202 L126 202 Z" fill={palette.garmentMain} stroke={palette.garmentShade} strokeWidth="1.5" />
          <line x1="145" y1="116" x2="145" y2="196" stroke={palette.garmentShade} strokeWidth="1.5" strokeDasharray="4 3" />
          <line x1="160" y1="116" x2="160" y2="196" stroke={palette.garmentShade} strokeWidth="1.5" strokeDasharray="4 3" />
          <line x1="175" y1="116" x2="175" y2="196" stroke={palette.garmentShade} strokeWidth="1.5" strokeDasharray="4 3" />
          <path d="M135 202 L158 202 L154 338 L132 338 Z" fill="#2c3e5e" />
          <path d="M162 202 L185 202 L188 338 L166 338 Z" fill="#2c3e5e" />
          <rect x="132" y="338" width="20" height="10" rx="4" fill="#5e3a28" />
          <rect x="168" y="338" width="20" height="10" rx="4" fill="#5e3a28" />
        </>
      )}
    </svg>
  );
};

export const GarmentThumbnail: React.FC<{ category: string; colors: string[] }> = ({
  category,
  colors,
}) => {
  const fillMap: Record<string, string> = {
    terracotta: "#b55243",
    sunset: "#b55243",
    gold: "#d4af57",
    sand: "#d8c3a1",
    tan: "#cbb089",
    ivory: "#f2ece1",
    cream: "#f2ece1",
    olive: "#6d7d59",
    sage: "#7d8d6a",
    indigo: "#2e4163",
    burgundy: "#8f2d42",
    charcoal: "#383b42",
  };
  const primary = fillMap[colors[0]?.toLowerCase() ?? ""] ?? "#c7b8a5";

  return (
    <svg
      viewBox="0 0 48 48"
      width="44"
      height="44"
      aria-hidden="true"
      style={{
        borderRadius: 8,
        background: "#f5f0e8",
        border: "1px solid #e6dfd5",
        flexShrink: 0,
      }}
    >
      {category === "dress" && (
        <path d="M18 10 L30 10 L35 39 L13 39 Z" fill={primary} stroke="#736a60" strokeWidth="1" />
      )}
      {category === "shoes" && (
        <path d="M11 31 Q22 31 28 22 L37 33 L11 34 Z" fill={primary} stroke="#736a60" strokeWidth="1" />
      )}
      {category === "accessory" && (
        <rect x="11" y="16" width="26" height="17" rx="4" fill={primary} stroke="#736a60" strokeWidth="1" />
      )}
      {(category === "top" || category === "outerwear") && (
        <path d="M14 12 L34 12 L38 22 L32 24 L31 37 L17 37 L16 24 L10 22 Z" fill={primary} stroke="#736a60" strokeWidth="1" />
      )}
      {category === "bottom" && (
        <path d="M15 11 L33 11 L35 38 L26 38 L24 22 L22 38 L13 38 Z" fill={primary} stroke="#736a60" strokeWidth="1" />
      )}
    </svg>
  );
};
