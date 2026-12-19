// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WatchStatusPage } from "../pages/WatchStatusPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("WatchStatusPage (/watch/:watchId)", () => {
  it("renders watchId, safety notice, and ends watch via onEndWatch", async () => {
    const onEndWatch = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter initialEntries={["/watch/w-42"]}>
        <Routes>
          <Route path="/watch/:watchId" element={<WatchStatusPage onEndWatch={onEndWatch} />} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("w-42")).toBeTruthy();
    expect(
      screen.getByText(/NightWatch does not make it safe to sleep with this hazard/i)
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /End NightWatch/i }));

    await waitFor(() => {
      expect(onEndWatch).toHaveBeenCalledWith("w-42");
    });
    expect(screen.getByRole("status").textContent).toMatch(/NightWatch has ended/i);
  });
});