import { useState } from "react";
import { Link } from "react-router-dom";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface ManualCheckPageProps {
  lang?: LanguageCode;
}

export function ManualCheckPage({ lang = "en" }: ManualCheckPageProps) {
  const [heatingSource, setHeatingSource] = useState("electric");
  const [windowOpen, setWindowOpen] = useState(false);
  const [sleepingInRoom, setSleepingInRoom] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const isCritical =
    sleepingInRoom && (heatingSource === "angithi" || heatingSource === "kerosene_gas");
  const isHigh =
    !isCritical &&
    (heatingSource === "angithi" || heatingSource === "kerosene_gas" || heatingSource === "stove") &&
    !windowOpen;

  const resultLevelKey = isCritical
    ? "TXT_LEVEL_CRITICAL"
    : isHigh
      ? "TXT_LEVEL_HIGH"
      : windowOpen
        ? "TXT_LEVEL_LOWER_OBSERVED"
        : "TXT_LEVEL_MODERATE";

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">Manual check</h1>
        <p className="bk-page-subtitle">
          Answer three quick questions if you cannot take a photo right now.
        </p>
      </div>

      <label htmlFor="manual-source" style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600 }}>
        Heating or fire source
        <select
          id="manual-source"
          value={heatingSource}
          onChange={(e) => {
            setHeatingSource(e.target.value);
            setSubmitted(false);
          }}
          style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
        >
          <option value="electric">Electric heater</option>
          <option value="angithi">Angithi / wood fire</option>
          <option value="kerosene_gas">Kerosene or gas heater</option>
          <option value="stove">Gas stove</option>
          <option value="geyser">Gas geyser (bathroom)</option>
        </select>
      </label>

      <label style={{ display: "flex", alignItems: "center", gap: "0.6rem", cursor: "pointer" }}>
        <input
          type="checkbox"
          checked={windowOpen}
          onChange={(e) => {
            setWindowOpen(e.target.checked);
            setSubmitted(false);
          }}
        />
        <span>A window or ventilator is open right now</span>
      </label>

      <label style={{ display: "flex", alignItems: "center", gap: "0.6rem", cursor: "pointer" }}>
        <input
          type="checkbox"
          checked={sleepingInRoom}
          onChange={(e) => {
            setSleepingInRoom(e.target.checked);
            setSubmitted(false);
          }}
        />
        <span>Someone plans to sleep with this running</span>
      </label>

      <button
        type="button"
        onClick={() => setSubmitted(true)}
        style={{
          minHeight: "48px",
          width: "100%",
          borderRadius: "0.6rem",
          border: "none",
          backgroundColor: "#1d4ed8",
          color: "#ffffff",
          fontSize: "1rem",
          fontWeight: 700,
          cursor: "pointer",
        }}
      >
        Assess risk
      </button>

      {submitted && (
        <div
          role="status"
          style={{
            padding: "0.9rem 1rem",
            borderRadius: "0.5rem",
            border: `1px solid ${isCritical ? "#b91c1c" : "#d97706"}`,
            backgroundColor: isCritical ? "#fef2f2" : "#fffbeb",
            color: isCritical ? "#991b1b" : "#92400e",
            fontWeight: 700,
          }}
        >
          {getText(resultLevelKey, lang)}
        </div>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <Link to="/watch" style={{ fontWeight: 600 }}>
          Start {getText("TXT_NAV_WATCH", lang)}
        </Link>
        <Link to="/emergency" style={{ fontWeight: 600, color: "#b91c1c" }}>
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