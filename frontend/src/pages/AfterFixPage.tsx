import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface AfterFixPageProps {
  lang?: LanguageCode;
  onComparePhoto?: (checkId: string, file: File) => Promise<ComparisonKey | void> | void;
}

type ComparisonKey =
  | "TXT_CMP_NOT_COMPARABLE"
  | "TXT_CMP_PROVISIONAL"
  | "TXT_CMP_HAZARD_REMAINS"
  | "TXT_CMP_HIGHER"
  | "TXT_CMP_SAME"
  | "TXT_CMP_LOWER_OBSERVED"
  | "TXT_CMP_LOWER_STILL_RISK";

export function AfterFixPage({ lang = "en", onComparePhoto }: AfterFixPageProps) {
  const { checkId = "" } = useParams<{ checkId: string }>();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [comparisonKey, setComparisonKey] = useState<ComparisonKey | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleCompare = async () => {
    if (!selectedFile || submitting) return;
    setSubmitting(true);
    setError(null);
    setComparisonKey(null);
    try {
      const result = onComparePhoto ? await onComparePhoto(checkId, selectedFile) : undefined;
      setComparisonKey(result ?? "TXT_CMP_LOWER_STILL_RISK");
    } catch {
      setError("Could not compare the photo. Please check your connection and try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">After-fix check</h1>
        <p className="bk-page-subtitle">
          Take a new photo after making changes for check <code>{checkId || "unknown"}</code>.
        </p>
      </div>

      <label
        htmlFor="after-fix-photo"
        style={{ display: "flex", flexDirection: "column", gap: "0.4rem", fontWeight: 600 }}
      >
        Updated room photo
        <input
          id="after-fix-photo"
          type="file"
          accept="image/*"
          capture="environment"
          onChange={(e) => {
            setSelectedFile(e.target.files?.[0] ?? null);
            setComparisonKey(null);
            setError(null);
          }}
        />
      </label>

      {comparisonKey && (
        <div
          role="status"
          style={{
            padding: "0.75rem 1rem",
            borderRadius: "0.5rem",
            border: "1px solid #d97706",
            backgroundColor: "#fffbeb",
            color: "#92400e",
            fontWeight: 500,
          }}
        >
          {getText(comparisonKey, lang)}
        </div>
      )}

      {error && (
        <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.9rem" }}>
          {error}
        </p>
      )}

      <button
        type="button"
        onClick={() => void handleCompare()}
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
        {submitting ? "Comparing..." : "Compare with previous check"}
      </button>

      <Link
        to={`/checks/${encodeURIComponent(checkId || "current")}`}
        style={{ fontSize: "0.95rem", fontWeight: 600, textAlign: "center" }}
      >
        {getText("TXT_BTN_BACK", lang)} to check result
      </Link>

      <ul style={{ margin: 0, paddingLeft: "1.2rem", fontSize: "0.85rem", color: "#475569", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
        {MANDATORY_DISCLAIMER_IDS.map((id) => (
          <li key={id}>{getText(id, lang)}</li>
        ))}
      </ul>
    </section>
  );
}