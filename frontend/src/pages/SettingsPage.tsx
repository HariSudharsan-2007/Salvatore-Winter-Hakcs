import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface SettingsPageProps {
  lang?: LanguageCode;
  onToggleLanguage?: () => void;
}

export function SettingsPage({ lang = "en", onToggleLanguage }: SettingsPageProps) {
  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_SETTINGS", lang)}</h1>
        <p className="bk-page-subtitle">
          Language, notification limits, and voice check-in privacy details.
        </p>
      </div>

      <div
        style={{
          padding: "0.9rem 1rem",
          borderRadius: "0.5rem",
          border: "1px solid #cbd5e1",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <div>
          <strong>Language</strong>
          <div style={{ fontSize: "0.85rem", color: "#64748b" }}>
            Current: {lang === "en" ? "English" : "हिन्दी (Hindi)"}
          </div>
        </div>
        {onToggleLanguage && (
          <button
            type="button"
            onClick={onToggleLanguage}
            style={{
              padding: "0.5rem 0.9rem",
              borderRadius: "0.5rem",
              border: "1px solid #1d4ed8",
              backgroundColor: "#ffffff",
              color: "#1d4ed8",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Switch to {lang === "en" ? "Hindi" : "English"}
          </button>
        )}
      </div>

      <div style={{ fontSize: "0.9rem", color: "#334155", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
        <strong>Push alert limits</strong>
        <p style={{ margin: 0, color: "#475569" }}>{getText("TXT_PUSH_LIMITS", lang)}</p>
      </div>

      <div style={{ fontSize: "0.9rem", color: "#334155", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
        <strong>Voice check-in privacy</strong>
        <p style={{ margin: 0, color: "#475569" }}>{getText("TXT_SPEECH_DISCLOSURE", lang)}</p>
      </div>
    </section>
  );
}