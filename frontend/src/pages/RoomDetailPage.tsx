import { Link, useParams } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface RoomDetailPageProps {
  lang?: LanguageCode;
  roomName?: string;
  heatingType?: string;
}

export function RoomDetailPage({
  lang = "en",
  roomName,
  heatingType = "Not specified",
}: RoomDetailPageProps) {
  const { roomId = "" } = useParams<{ roomId: string }>();

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{roomName || "Room profile"}</h1>
        <p className="bk-page-subtitle">
          Room ID: <code>{roomId || "unknown"}</code> · Heating: <strong>{heatingType}</strong>
        </p>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
        <Link
          to="/check"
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
          {getText("TXT_NAV_CHECK", lang)}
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

        <Link to="/rooms" style={{ fontSize: "0.95rem", fontWeight: 600, textAlign: "center" }}>
          {getText("TXT_BTN_BACK", lang)} to {getText("TXT_NAV_ROOMS", lang)}
        </Link>
      </div>
    </section>
  );
}