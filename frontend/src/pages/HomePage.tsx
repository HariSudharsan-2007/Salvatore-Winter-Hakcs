import { Link } from "react-router-dom";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface HomePageProps {
  language: LanguageCode;
}

const SCAFFOLD_ROUTES = [
  { to: "/check", labelId: "TXT_NAV_CHECK" },
  { to: "/rooms", labelId: "TXT_NAV_ROOMS" },
  { to: "/watch", labelId: "TXT_NAV_WATCH" },
  { to: "/people", labelId: "TXT_NAV_PEOPLE" },
  { to: "/settings", labelId: "TXT_NAV_SETTINGS" },
  { to: "/demo", labelId: "TXT_NAV_DEMO" },
] as const;

export function HomePage({ language }: HomePageProps) {
  return (
    <section aria-labelledby="home-heading">
      <div className="bk-card">
        <h1 id="home-heading" className="bk-page-title">
          {getText("TXT_APP_NAME", language)}
        </h1>
        <p className="bk-page-subtitle">
          {getText("TXT_APP_SUBTITLE", language)}
        </p>

        <div className="bk-nav-grid">
          {SCAFFOLD_ROUTES.map((route) => (
            <Link key={route.to} to={route.to} className="bk-nav-link">
              <span>{getText(route.labelId, language)}</span>
              <span aria-hidden="true">-&gt;</span>
            </Link>
          ))}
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
