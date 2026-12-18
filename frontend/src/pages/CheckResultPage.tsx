import { Link, useParams } from "react-router-dom";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface CheckResultPageProps {
  lang?: LanguageCode;
  levelKey?:
    | "TXT_LEVEL_CRITICAL"
    | "TXT_LEVEL_HIGH"
    | "TXT_LEVEL_MODERATE"
    | "TXT_LEVEL_LOWER_OBSERVED"
    | "TXT_LEVEL_INCONCLUSIVE";
  actionIds?: string[];
}

const DEFAULT_ACTIONS = [
  "ACT_KEEP_WINDOW_OPEN",
  "ACT_HEATER_CLEARANCE",
  "ACT_GET_CO_ALARM",
];

export function CheckResultPage({
  lang = "en",
  levelKey = "TXT_LEVEL_MODERATE",
  actionIds = DEFAULT_ACTIONS,
}: CheckResultPageProps) {
  const { checkId = "" } = useParams<{ checkId: string }>();

  const isCritical = levelKey === "TXT_LEVEL_CRITICAL";

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">Check result</h1>
        <p className="bk-page-subtitle">
          Check ID: <code>{checkId || "unknown"}</code>
        </p>
      </div>

      <div
        role="status"
        style={{
          padding: "0.9rem 1rem",
          borderRadius: "0.5rem",
          border: `1px solid ${isCritical ? "#b91c1c" : "#d97706"}`,
          backgroundColor: isCritical ? "#fef2f2" : "#fffbeb",
          color: isCritical ? "#991b1b" : "#92400e",
          fontWeight: 700,
          fontSize: "1.05rem",
        }}
      >
        {getText(levelKey, lang)}
      </div>

      <div>
        <h2 style={{ margin: "0 0 0.5rem", fontSize: "1.05rem" }}>Recommended actions</h2>
        <ul style={{ margin: 0, paddingLeft: "1.2rem", display: "flex", flexDirection: "column", gap: "0.4rem", fontSize: "0.95rem" }}>
          {actionIds.map((id) => (
            <li key={id}>{getText(id, lang)}</li>
          ))}
        </ul>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
        <Link
          to={`/checks/${encodeURIComponent(checkId || "current")}/after-fix`}
          style={{
            display: "block",
            textAlign: "center",
            padding: "0.85rem",
            borderRadius: "0.6rem",
            backgroundColor: "#1d4ed8",
            color: "#ffffff",
            fontWeight: 700,
            textDecoration: "none",
          }}
        >
          Re-check after fixing
        </Link>

        <Link
          to="/watch"
          style={{
            display: "block",
            textAlign: "center",
            padding: "0.75rem",
            borderRadius: "0.6rem",
            border: "1px solid #cbd5e1",
            color: "#0f172a",
            fontWeight: 600,
            textDecoration: "none",
          }}
        >
          Start {getText("TXT_NAV_WATCH", lang)}
        </Link>

        <Link
          to="/emergency"
          style={{ fontSize: "0.95rem", fontWeight: 600, color: "#b91c1c", textAlign: "center" }}
        >
          {getText("TXT_BTN_EMERGENCY", lang)}
        </Link>
      </div>

      <ul style={{ margin: 0, paddingLeft: "1.2rem", fontSize: "0.85rem", color: "#475569", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
        {MANDATORY_DISCLAIMER_IDS.map((id) => (
          <li key={id}>{getText(id, lang)}</li>
        ))}
      </ul>
    </section>
  );
}