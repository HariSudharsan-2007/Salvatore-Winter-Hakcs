import { useState } from "react";
import { useParams } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface InvitePageProps {
  lang?: LanguageCode;
  onAcceptInvite?: (code: string) => Promise<void> | void;
}

export function InvitePage({ lang = "en", onAcceptInvite }: InvitePageProps) {
  const { code = "" } = useParams<{ code: string }>();
  const [submitting, setSubmitting] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAccept = async () => {
    if (submitting || accepted) return;
    setSubmitting(true);
    setError(null);
    try {
      if (onAcceptInvite) {
        await onAcceptInvite(code);
      }
      setAccepted(true);
    } catch {
      setError("Could not accept this invite. Please check the link and try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">Contact invite</h1>
        <p className="bk-page-subtitle">
          Invite code: <code>{code || "unknown"}</code>
        </p>
      </div>

      <p style={{ margin: 0, fontSize: "0.95rem", color: "#334155" }}>
        By accepting, you agree to be notified if this person misses a NightWatch check-in.
      </p>

      <p style={{ margin: 0, fontSize: "0.85rem", color: "#475569" }}>
        {getText("TXT_PUSH_LIMITS", lang)}
      </p>

      <button
        type="button"
        onClick={() => void handleAccept()}
        disabled={submitting || accepted}
        style={{
          minHeight: "52px",
          width: "100%",
          borderRadius: "0.6rem",
          border: "none",
          backgroundColor: accepted ? "#15803d" : "#1d4ed8",
          color: "#ffffff",
          fontSize: "1.05rem",
          fontWeight: 700,
          cursor: submitting || accepted ? "default" : "pointer",
        }}
      >
        {accepted ? "Invite accepted" : submitting ? "Accepting..." : "Accept invite"}
      </button>

      {accepted && (
        <p role="status" style={{ margin: 0, color: "#15803d", fontWeight: 500, textAlign: "center" }}>
          You are now listed as a trusted contact.
        </p>
      )}

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem", textAlign: "center" }}>
          {error}
        </p>
      )}
    </section>
  );
}