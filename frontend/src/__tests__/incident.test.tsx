// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { IncidentPage } from "../pages/IncidentPage";

afterEach(() => {
  cleanup();
});

describe("IncidentPage (/incident/:watchId)", () => {
  it("renders watchId, safety notice, and empty state when no events exist", () => {
    render(
      <MemoryRouter initialEntries={["/incident/w-99"]}>
        <Routes>
          <Route path="/incident/:watchId" element={<IncidentPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("w-99")).toBeTruthy();
    expect(
      screen.getByText(/NightWatch does not make it safe to sleep with this hazard/i)
    ).toBeTruthy();
    expect(screen.getByText(/No incident events recorded/i)).toBeTruthy();
  });

  it("renders provided incident events", () => {
    render(
      <MemoryRouter initialEntries={["/incident/w-99"]}>
        <Routes>
          <Route
            path="/incident/:watchId"
            element={
              <IncidentPage
                events={[
                  {
                    id: "ev-1",
                    timestamp: "2026-12-19T02:30:00.000Z",
                    label: "Missed check-in ping #2",
                  },
                ]}
              />
            }
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText(/Missed check-in ping #2/i)).toBeTruthy();
  });
});