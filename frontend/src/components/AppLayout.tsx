import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface AppLayoutProps {
  language: LanguageCode;
  onToggleLanguage: () => void;
  children: ReactNode;
}

export function AppLayout({
  language,
  onToggleLanguage,
  children,
}: AppLayoutProps) {
  const location = useLocation();
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true,
  );

  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  const onEmergencyRoute = location.pathname === "/emergency";

  return (
    <div className="bk-shell">
      <header className="bk-header">
        <Link to="/" className="bk-brand">
          <span className="bk-brand-title">
            {getText("TXT_APP_NAME", language)}
          </span>
          <span className="bk-status-row">
            <span
              className={`bk-status-dot ${isOnline ? "bk-status-dot--online" : ""}`}
              aria-hidden="true"
            />
            <span>
              {isOnline
                ? getText("TXT_ONLINE_BADGE", language)
                : getText("TXT_OFFLINE_BADGE", language)}
            </span>
          </span>
        </Link>

        <div className="bk-header-controls">
          <button
            type="button"
            className="bk-lang-btn"
            onClick={onToggleLanguage}
            aria-label={
              language === "en" ? "Switch language to Hindi" : "Switch language to English"
            }
          >
            {language === "en" ? "हिन्दी" : "EN"}
          </button>
        </div>
      </header>

      <main className="bk-main">{children}</main>

      <nav
        className="bk-emergency-dock"
        aria-label={getText("TXT_EMERGENCY_TITLE", language)}
      >
        {onEmergencyRoute ? (
          <a href="tel:112" className="bk-btn-emergency">
            {getText("TXT_BTN_CALL_112", language)}
          </a>
        ) : (
          <Link to="/emergency" className="bk-btn-emergency">
            {getText("TXT_BTN_EMERGENCY", language)}
          </Link>
        )}
      </nav>
    </div>
  );
}
