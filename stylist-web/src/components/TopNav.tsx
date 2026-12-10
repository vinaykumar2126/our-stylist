import React from "react";
import { Plus } from "lucide-react";
import { maskPhone } from "../lib/security";
import type { NavTab } from "../types/api";

interface TopNavProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  cartCount: number;
  phoneE164: string;
  phoneConnected: boolean;
  userName: string;
  apiModeLabel: string;
  onOpenNewLook: () => void;
}

export const TopNav: React.FC<TopNavProps> = ({
  activeTab,
  onSelectTab,
  cartCount,
  phoneE164,
  phoneConnected,
  userName,
  apiModeLabel,
  onOpenNewLook,
}) => {
  const initials = userName
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  const tabs: { id: NavTab; label: string; badge?: number }[] = [
    { id: "saved-looks", label: "Saved Looks" },
    { id: "carts", label: "Carts", badge: cartCount },
    { id: "events", label: "Events" },
    { id: "sms-alerts", label: "SMS & Alerts" },
    { id: "onboarding", label: "Onboarding" },
  ];

  return (
    <header className="top-nav">
      <div className="top-nav-inner">
        <div className="nav-left">
          <button
            type="button"
            className="brand-wordmark"
            onClick={() => onSelectTab("saved-looks")}
          >
            Stylist
          </button>

          <nav className="nav-tabs" aria-label="Primary">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`nav-tab ${activeTab === tab.id ? "active" : ""}`}
                onClick={() => onSelectTab(tab.id)}
              >
                <span>{tab.label}</span>
                {typeof tab.badge === "number" && tab.badge > 0 && (
                  <span className="nav-count-badge">{tab.badge}</span>
                )}
              </button>
            ))}
          </nav>
        </div>

        <div className="nav-right">
          <span className="status-pill" title={`API Mode: ${apiModeLabel}`}>
            <span className={`status-dot ${phoneConnected ? "" : "offline"}`} />
            {phoneConnected
              ? `iPhone Connected • Synced ${maskPhone(phoneE164)}`
              : "Web Session Only"}
          </span>

          <button
            type="button"
            className="avatar-chip"
            title="Edit Dressing Room Profile"
            onClick={() => onSelectTab("onboarding")}
          >
            {initials || "ST"}
          </button>

          <button type="button" className="btn-primary" onClick={onOpenNewLook}>
            <Plus size={15} />
            <span>New Event Look</span>
          </button>
        </div>
      </div>
    </header>
  );
};
