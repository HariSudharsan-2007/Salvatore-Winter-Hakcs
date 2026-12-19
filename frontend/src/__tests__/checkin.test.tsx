// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CheckInPage } from "../pages/CheckInPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("CheckInPage (/checkin/:pingId)", () => {
  it("calls onConfirmOk with pingId from route params and shows confirmation", async () => {
    const onConfirmOk = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter initialEntries={["/checkin/ping-123"]}>
        <Routes>
          <Route path="/checkin/:pingId" element={<CheckInPage onConfirmOk={onConfirmOk} />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      screen.getByText(/NightWatch does not make it safe to sleep with this hazard/i)
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "I'm OK" }));

    await waitFor(() => {
      expect(onConfirmOk).toHaveBeenCalledWith("ping-123");
    });
    expect(screen.getByRole("status").textContent).toMatch(/check-in has been recorded/i);
  });
});