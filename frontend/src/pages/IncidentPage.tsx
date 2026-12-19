import { Link, useParams } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface IncidentEvent {
  id: string;
  timestamp: string;
  label: string;
}

export interface IncidentPageProps {
  lang?: LanguageCode;
  events?: IncidentEvent[];
}

export function IncidentPage({ lang = "en", events = [] }: IncidentPageProps) {
  const { watchId = "" } = useParams<{ watchId: string }>();

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">Incident log</h1>
        <p className="bk-page-subtitle">
          NightWatch session: <code>{watchId || "unknown"}</code>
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

      {events.length === 0 ? (
        <p style={{ margin: 0, color: "#475569", fontSize: "0.95rem" }}>
          No incident events recorded for this session.
        </p>
      ) : (
        <ul style={{ margin: 0, paddingLeft: "1.2rem", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {events.map((event) => (
            <li key={event.id} style={{ fontSize: "0.95rem" }}>
              <strong>{event.label}</strong>{" "}
              <span style={{ color: "#64748b", fontSize: "0.85rem" }}>
                ({new Date(event.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })})
              </span>
            </li>
          ))}
        </ul>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem", paddingTop: "0.25rem" }}>
        <Link
          to="/emergency"
          style={{
            display: "block",
            textAlign: "center",
            padding: "0.85rem",
            borderRadius: "0.6rem",
            backgroundColor: "#b91c1c",
            color: "#ffffff",
            fontWeight: 700,
            textDecoration: "none",
          }}
        >
          {getText("TXT_BTN_EMERGENCY", lang)}
        </Link>

        <Link
          to="/r"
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
          Open Rescue Card
        </Link>

        <Link
          to={`/watch/${encodeURIComponent(watchId || "current")}`}
          style={{ fontSize: "0.95rem", fontWeight: 600, textAlign: "center" }}
        >
          Back to Watch status
        </Link>
      </div>
    </section>
  );
}