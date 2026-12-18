import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface WatchStatusPageProps {
  lang?: LanguageCode;
  status?: "ACTIVE" | "PAUSED" | "ENDED" | "ESCALATED";
  nextCheckInAt?: string | null;
  onEndWatch?: (watchId: string) => Promise<void> | void;
}

export function WatchStatusPage({
  lang = "en",
  status = "ACTIVE",
  nextCheckInAt = null,
  onEndWatch,
}: WatchStatusPageProps) {
  const { watchId = "" } = useParams<{ watchId: string }>();
  const [currentStatus, setCurrentStatus] = useState(status);
  const [ending, setEnding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleEnd = async () => {
    if (ending || currentStatus === "ENDED") return;
    setEnding(true);
    setError(null);
    try {
      if (onEndWatch) {
        await onEndWatch(watchId);
      }
      setCurrentStatus("ENDED");
    } catch {
      setError("Could not end NightWatch. Please try again.");
    } finally {
      setEnding(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">NightWatch status</h1>
        <p className="bk-page-subtitle">
          Session: <code>{watchId || "unknown"}</code> · Status: <strong>{currentStatus}</strong>
        </p>
        {nextCheckInAt && currentStatus === "ACTIVE" && (
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.9rem", color: "#475569" }}>
            Next check-in: {new Date(nextCheckInAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </p>
        )}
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

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
        <Link
          to="/bedside"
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
          Open Bedside mode
        </Link>

        <Link
          to={`/incident/${encodeURIComponent(watchId || "current")}`}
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
          View incident log
        </Link>
      </div>

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem" }}>
          {error}
        </p>
      )}

      {currentStatus !== "ENDED" ? (
        <button
          type="button"
          onClick={() => void handleEnd()}
          disabled={ending}
          style={{
            minHeight: "48px",
            width: "100%",
            borderRadius: "0.6rem",
            border: "1px solid #b91c1c",
            backgroundColor: "#ffffff",
            color: "#b91c1c",
            fontSize: "1rem",
            fontWeight: 700,
            cursor: ending ? "wait" : "pointer",
          }}
        >
          {ending ? "Ending..." : "End NightWatch"}
        </button>
      ) : (
        <p role="status" style={{ margin: 0, color: "#475569", fontWeight: 500, textAlign: "center" }}>
          NightWatch has ended.
        </p>
      )}
    </section>
  );
}