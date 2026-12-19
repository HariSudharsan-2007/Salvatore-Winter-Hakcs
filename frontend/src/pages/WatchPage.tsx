import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface WatchPageProps {
  lang?: LanguageCode;
  onStartWatch?: (config: {
    durationHours: number;
    intervalMinutes: number;
    spokenCode: string;
  }) => Promise<void> | void;
}

const DURATION_OPTIONS = [4, 6, 8, 10] as const;
const INTERVAL_OPTIONS = [30, 45, 60, 90] as const;

export function WatchPage({ lang = "en", onStartWatch }: WatchPageProps) {
  const navigate = useNavigate();
  const [durationHours, setDurationHours] = useState<number>(8);
  const [intervalMinutes, setIntervalMinutes] = useState<number>(60);
  const [spokenCode, setSpokenCode] = useState<string>("I am OK");
  const [acknowledged, setAcknowledged] = useState<boolean>(false);
  const [starting, setStarting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleStart = async () => {
    if (!acknowledged || starting) return;
    setStarting(true);
    setError(null);
    try {
      if (onStartWatch) {
        await onStartWatch({ durationHours, intervalMinutes, spokenCode: spokenCode.trim() || "I am OK" });
      }
      navigate("/bedside");
    } catch {
      setError("Could not start NightWatch. Check your connection and try again.");
    } finally {
      setStarting(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_WATCH", lang)}</h1>
        <p className="bk-page-subtitle">
          Set up periodic check-ins while resting. If you miss a check-in, your emergency contacts can be alerted.
        </p>
      </div>

      <div
        role="note"
        style={{
          padding: "0.75rem 1rem",
          borderRadius: "0.5rem",
          border: "1px solid #d97706",
          backgroundColor: "#fffbeb",
          color: "#92400e",
          fontSize: "0.9rem",
          fontWeight: 500,
        }}
      >
        {getText("TXT_WATCH_IS_NOT_A_FIX", lang)}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
        <label htmlFor="nw-duration" style={{ fontWeight: 600 }}>
          Watch duration
        </label>
        <select
          id="nw-duration"
          value={durationHours}
          onChange={(e) => setDurationHours(Number(e.target.value))}
          style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
        >
          {DURATION_OPTIONS.map((h) => (
            <option key={h} value={h}>
              {h} hours
            </option>
          ))}
        </select>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
        <label htmlFor="nw-interval" style={{ fontWeight: 600 }}>
          Check-in interval
        </label>
        <select
          id="nw-interval"
          value={intervalMinutes}
          onChange={(e) => setIntervalMinutes(Number(e.target.value))}
          style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
        >
          {INTERVAL_OPTIONS.map((m) => (
            <option key={m} value={m}>
              Every {m} minutes
            </option>
          ))}
        </select>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
        <label htmlFor="nw-spoken-code" style={{ fontWeight: 600 }}>
          Optional spoken check-in phrase
        </label>
        <input
          id="nw-spoken-code"
          type="text"
          value={spokenCode}
          onChange={(e) => setSpokenCode(e.target.value)}
          placeholder="I am OK"
          style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
        />
        <p style={{ margin: 0, fontSize: "0.8rem", color: "#64748b" }}>
          {getText("TXT_PUSH_LIMITS", lang)}
        </p>
      </div>

      <label style={{ display: "flex", alignItems: "flex-start", gap: "0.6rem", cursor: "pointer", fontSize: "0.9rem" }}>
        <input
          type="checkbox"
          checked={acknowledged}
          onChange={(e) => setAcknowledged(e.target.checked)}
          style={{ marginTop: "0.2rem" }}
        />
        <span>I understand NightWatch cannot detect carbon monoxide and does not replace turning off the fire or heater.</span>
      </label>

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem" }}>
          {error}
        </p>
      )}

      <button
        type="button"
        onClick={() => void handleStart()}
        disabled={!acknowledged || starting}
        style={{
          minHeight: "52px",
          width: "100%",
          borderRadius: "0.6rem",
          border: "none",
          backgroundColor: acknowledged ? "#1d4ed8" : "#94a3b8",
          color: "#ffffff",
          fontSize: "1.05rem",
          fontWeight: 700,
          cursor: !acknowledged || starting ? "not-allowed" : "pointer",
        }}
      >
        {starting ? "Starting..." : "Start NightWatch & Open Bedside"}
      </button>
    </section>
  );
}