import { Link } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface DemoPageProps {
  lang?: LanguageCode;
}

export function DemoPage({ lang = "en" }: DemoPageProps) {
  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_DEMO", lang)}</h1>
        <p className="bk-page-subtitle">
          {getText("TXT_DEMO_PREFIX", lang)} Explore Band Kamra screens safely without sending real alerts.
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
        {getText("TXT_DEMO_PREFIX", lang)} All links below open local UI views for testing.
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
        <Link to="/check" style={{ fontWeight: 600 }}>
          1. {getText("TXT_NAV_CHECK", lang)} (/check)
        </Link>
        <Link to="/checks/demo-1" style={{ fontWeight: 600 }}>
          2. Check result (/checks/demo-1)
        </Link>
        <Link to="/checks/demo-1/after-fix" style={{ fontWeight: 600 }}>
          3. After-fix check (/checks/demo-1/after-fix)
        </Link>
        <Link to="/checks/manual" style={{ fontWeight: 600 }}>
          4. Manual check (/checks/manual)
        </Link>
        <Link to="/watch" style={{ fontWeight: 600 }}>
          5. {getText("TXT_NAV_WATCH", lang)} setup (/watch)
        </Link>
        <Link to="/bedside" style={{ fontWeight: 600 }}>
          6. Bedside mode (/bedside)
        </Link>
        <Link to="/checkin/demo-ping" style={{ fontWeight: 600 }}>
          7. Check-in ping (/checkin/demo-ping)
        </Link>
        <Link to="/incident/demo-watch" style={{ fontWeight: 600 }}>
          8. Incident log (/incident/demo-watch)
        </Link>
        <Link to="/r" style={{ fontWeight: 600 }}>
          9. Rescue Card (/r)
        </Link>
      </div>
    </section>
  );
}