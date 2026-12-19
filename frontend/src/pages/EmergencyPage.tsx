import { Link } from "react-router-dom";
import {
  EMERGENCY_TEXT_IDS,
  MANDATORY_DISCLAIMER_IDS,
  getText,
} from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface EmergencyPageProps {
  language: LanguageCode;
}

export function EmergencyPage({ language }: EmergencyPageProps) {
  return (
    <section aria-labelledby="emergency-heading">
      <div className="bk-card bk-card--emergency">
        <h1 id="emergency-heading" className="bk-page-title">
          {getText("TXT_EMERGENCY_TITLE", language)}
        </h1>
        <p className="bk-page-subtitle">
          {getText("TXT_EMERGENCY_SUBTITLE", language)}
        </p>

        <ol className="bk-emergency-list">
          {EMERGENCY_TEXT_IDS.map((textId, index) => (
            <li key={textId} className="bk-emergency-step" data-text-id={textId}>
              <span className="bk-step-num" aria-hidden="true">
                {index + 1}
              </span>
              <p className="bk-step-text">{getText(textId, language)}</p>
            </li>
          ))}
        </ol>

        <div className="bk-actions-row">
          <a href="tel:112" className="bk-btn-emergency">
            {getText("TXT_BTN_CALL_112", language)}
          </a>
          <Link to="/" className="bk-btn-secondary">
            {getText("TXT_BTN_BACK", language)}
          </Link>
        </div>
      </div>

      <aside className="bk-disclaimers" aria-label="Important safety notices">
        <ul>
          {MANDATORY_DISCLAIMER_IDS.map((disclaimerId) => (
            <li key={disclaimerId}>{getText(disclaimerId, language)}</li>
          ))}
        </ul>
      </aside>
    </section>
  );
}
