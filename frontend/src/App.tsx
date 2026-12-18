import { useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { AfterFixPage } from "./pages/AfterFixPage";
import { BedsidePage } from "./pages/BedsidePage";
import { CheckInPage } from "./pages/CheckInPage";
import { CheckPage } from "./pages/CheckPage";
import { CheckResultPage } from "./pages/CheckResultPage";
import { EmergencyPage } from "./pages/EmergencyPage";
import { HomePage } from "./pages/HomePage";
import { IncidentPage } from "./pages/IncidentPage";
import { InvitePage } from "./pages/InvitePage";
import { ManualCheckPage } from "./pages/ManualCheckPage";
import { PeoplePage } from "./pages/PeoplePage";
import { RescueCardPage } from "./pages/RescueCardPage";
import { RoomDetailPage } from "./pages/RoomDetailPage";
import { RoomsPage } from "./pages/RoomsPage";
import { WatchPage } from "./pages/WatchPage";
import { WatchStatusPage } from "./pages/WatchStatusPage";
import type { LanguageCode } from "./types/api";

interface RouteStubProps {
  title: string;
  routePath: string;
}

function RouteStub({ title, routePath }: RouteStubProps) {
  return (
    <section className="bk-card">
      <h1 className="bk-page-title">{title}</h1>
      <p className="bk-page-subtitle">
        Phase 3 PWA scaffold route: <code>{routePath}</code>
      </p>
    </section>
  );
}

export function App() {
  const [language, setLanguage] = useState<LanguageCode>("en");

  const handleToggleLanguage = () => {
    setLanguage((prev) => (prev === "en" ? "hi" : "en"));
  };

  return (
    <BrowserRouter>
      <AppLayout language={language} onToggleLanguage={handleToggleLanguage}>
        <Routes>
          <Route path="/" element={<HomePage language={language} />} />
          <Route
            path="/emergency"
            element={<EmergencyPage language={language} />}
          />
          <Route
            path="/rooms"
            element={<RoomsPage lang={language} />}
          />
          <Route
            path="/rooms/:roomId"
            element={<RoomDetailPage lang={language} />}
          />
          <Route
            path="/check"
            element={<CheckPage lang={language} />}
          />
          <Route
            path="/checks/:checkId"
            element={<CheckResultPage lang={language} />}
          />
          <Route
            path="/checks/:checkId/after-fix"
            element={<AfterFixPage lang={language} />}
          />
          <Route
            path="/checks/manual"
            element={<ManualCheckPage lang={language} />}
          />
          <Route
            path="/watch"
            element={<WatchPage lang={language} />}
          />
          <Route
            path="/watch/:watchId"
            element={<WatchStatusPage lang={language} />}
          />
          <Route
            path="/bedside"
            element={<BedsidePage lang={language} />}
          />
          <Route
            path="/checkin/:pingId"
            element={<CheckInPage lang={language} />}
          />
          <Route
            path="/incident/:watchId"
            element={<IncidentPage lang={language} />}
          />
          <Route
            path="/r"
            element={<RescueCardPage language={language} />}
          />
          <Route
            path="/people"
            element={<PeoplePage lang={language} />}
          />
          <Route
            path="/invite/:code"
            element={<InvitePage lang={language} />}
          />
          <Route
            path="/settings"
            element={<RouteStub title="Settings" routePath="/settings" />}
          />
          <Route
            path="/demo"
            element={<RouteStub title="Demo mode" routePath="/demo" />}
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppLayout>
    </BrowserRouter>
  );
}

export default App;