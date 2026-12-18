import { useEffect, useState } from "react";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface CheckPageProps {
  lang?: LanguageCode;
  onSubmitPhoto?: (file: File) => Promise<{ retakeReason?: RetakeKey } | void> | void;
}

const RETAKE_KEYS = [
  "TXT_RETAKE_TOO_DARK",
  "TXT_RETAKE_BLURRED",
  "TXT_RETAKE_PARTIAL_VIEW",
  "TXT_RETAKE_OBSTRUCTED",
  "TXT_RETAKE_NOT_A_ROOM",
  "TXT_RETAKE_SCREEN_OR_PRINT",
] as const;

type RetakeKey = (typeof RETAKE_KEYS)[number];

export function CheckPage({ lang = "en", onSubmitPhoto }: CheckPageProps) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [retakeReason, setRetakeReason] = useState<RetakeKey | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedFile) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(selectedFile);
    setPreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [selectedFile]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    setSelectedFile(file);
    setRetakeReason(null);
    setStatusMessage(null);
    setError(null);
  };

  const handleSubmit = async () => {
    if (!selectedFile || submitting) return;
    setSubmitting(true);
    setError(null);
    setRetakeReason(null);
    setStatusMessage(null);
    try {
      const result = onSubmitPhoto ? await onSubmitPhoto(selectedFile) : undefined;
      if (result && result.retakeReason) {
        setRetakeReason(result.retakeReason);
      } else {
        setStatusMessage("Photo submitted for room hazard check.");
      }
    } catch {
      setError("Could not upload the photo. Please check your connection and try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_CHECK", lang)}</h1>
        <p className="bk-page-subtitle">
          Take a clear, well-lit photo showing the heater or fire and nearby doors, windows, or bedding.
        </p>
      </div>

      <label
        htmlFor="room-photo-input"
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "0.4rem",
          fontWeight: 600,
        }}
      >
        Room photo
        <input
          id="room-photo-input"
          type="file"
          accept="image/*"
          capture="environment"
          onChange={handleFileChange}
        />
      </label>

      {previewUrl && (
        <div
          style={{
            borderRadius: "0.5rem",
            overflow: "hidden",
            border: "1px solid #cbd5e1",
            backgroundColor: "#f8fafc",
          }}
        >
          <img
            src={previewUrl}
            alt="Selected room preview"
            style={{ width: "100%", maxHeight: "260px", objectFit: "contain", display: "block" }}
          />
        </div>
      )}

      {retakeReason && (
        <div
          role="alert"
          style={{
            padding: "0.75rem 1rem",
            borderRadius: "0.5rem",
            border: "1px solid #d97706",
            backgroundColor: "#fffbeb",
            color: "#92400e",
            fontSize: "0.95rem",
            fontWeight: 500,
          }}
        >
          {getText(retakeReason, lang)}
        </div>
      )}

      {statusMessage && (
        <p role="status" style={{ margin: 0, color: "#15803d", fontWeight: 500 }}>
          {statusMessage}
        </p>
      )}

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem" }}>
          {error}
        </p>
      )}

      <button
        type="button"
        onClick={() => void handleSubmit()}
        disabled={!selectedFile || submitting}
        style={{
          minHeight: "52px",
          width: "100%",
          borderRadius: "0.6rem",
          border: "none",
          backgroundColor: selectedFile ? "#1d4ed8" : "#94a3b8",
          color: "#ffffff",
          fontSize: "1.05rem",
          fontWeight: 700,
          cursor: !selectedFile || submitting ? "not-allowed" : "pointer",
        }}
      >
        {submitting ? "Checking photo..." : "Analyze room photo"}
      </button>

      <ul style={{ margin: 0, paddingLeft: "1.2rem", fontSize: "0.85rem", color: "#475569", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
        {MANDATORY_DISCLAIMER_IDS.map((id) => (
          <li key={id}>{getText(id, lang)}</li>
        ))}
      </ul>
    </section>
  );
}