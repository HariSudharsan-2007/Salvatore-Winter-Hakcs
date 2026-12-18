import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface CheckInPageProps {
  lang?: LanguageCode;
  onConfirmOk?: (pingId: string) => Promise<void> | void;
}

export function CheckInPage({ lang = "en", onConfirmOk }: CheckInPageProps) {
  const { pingId = "" } = useParams<{ pingId: string }>();
  const [submitting, setSubmitting] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConfirm = async () => {
    if (submitting || confirmed) return;
    setSubmitting(true);
    setError(null);
    try {
      if (onConfirmOk) {
        await onConfirmOk(pingId);
      }
      setConfirmed(true);
    } catch {
      setError("Could not send check-in. Please tap again or call 112 if you feel unwell.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">NightWatch check-in</h1>
        <p className="bk-page-subtitle">
          Tap below to confirm you are safe and awake.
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

      <button
        type="button"
        onClick={() => void handleConfirm()}
        disabled={submitting || confirmed}
        style={{
          minHeight: "88px",
          width: "100%",
          borderRadius: "0.75rem",
          border: "none",
          backgroundColor: confirmed ? "#15803d" : "#1d4ed8",
          color: "#ffffff",
          fontSize: "1.35rem",
          fontWeight: 700,
          cursor: submitting || confirmed ? "default" : "pointer",
        }}
      >
        {confirmed ? "Check-in confirmed" : submitting ? "Confirming..." : "I'm OK"}
      </button>

      {confirmed && (
        <p role="status" style={{ margin: 0, color: "#15803d", fontWeight: 500, textAlign: "center" }}>
          Your check-in has been recorded. Stay safe.
        </p>
      )}

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem", textAlign: "center" }}>
          {error}
        </p>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingTop: "0.5rem" }}>
        <Link to="/bedside" style={{ fontSize: "0.95rem", fontWeight: 600 }}>
          Open Bedside mode
        </Link>
        <Link to="/emergency" style={{ fontSize: "0.95rem", fontWeight: 600, color: "#b91c1c" }}>
          {getText("TXT_BTN_EMERGENCY", lang)}
        </Link>
      </div>
    </section>
  );
}