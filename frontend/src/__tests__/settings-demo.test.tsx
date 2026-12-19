// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DemoPage } from "../pages/DemoPage";
import { SettingsPage } from "../pages/SettingsPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Settings and Demo pages (/settings and /demo)", () => {
  it("renders disclosures and calls onToggleLanguage on SettingsPage", () => {
    const onToggleLanguage = vi.fn();
    render(
      <MemoryRouter>
        <SettingsPage lang="en" onToggleLanguage={onToggleLanguage} />
      </MemoryRouter>
    );

    expect(screen.getByText(/Band Kamra never receives your voice/i)).toBeTruthy();
    expect(screen.getByText(/Alerts are sent over the internet/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Switch to Hindi/i }));
    expect(onToggleLanguage).toHaveBeenCalledTimes(1);
  });

  it("renders demo prefix notice and route links on DemoPage", () => {
    render(
      <MemoryRouter>
        <DemoPage lang="en" />
      </MemoryRouter>
    );

    expect(screen.getAllByText(/DEMO, not a real alert/i).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /Bedside mode/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /Rescue Card/i })).toBeTruthy();
  });
});