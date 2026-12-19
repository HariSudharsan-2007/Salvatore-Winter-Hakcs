// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WatchPage } from "../pages/WatchPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("WatchPage (/watch)", () => {
  it("renders mandatory safety notice and keeps start button disabled until acknowledged", () => {
    render(
      <MemoryRouter>
        <WatchPage />
      </MemoryRouter>
    );

    expect(
      screen.getByText(/NightWatch does not make it safe to sleep with this hazard/i)
    ).toBeTruthy();

    const startBtn = screen.getByRole("button", { name: /Start NightWatch/i }) as HTMLButtonElement;
    expect(startBtn.disabled).toBe(true);

    fireEvent.click(screen.getByRole("checkbox"));
    expect(startBtn.disabled).toBe(false);
  });

  it("calls onStartWatch with selected config when started", async () => {
    const onStartWatch = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter>
        <WatchPage onStartWatch={onStartWatch} />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Watch duration/i), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText(/Check-in interval/i), { target: { value: "45" } });
    fireEvent.change(screen.getByLabelText(/spoken check-in phrase/i), { target: { value: "All good" } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Start NightWatch/i }));

    await waitFor(() => {
      expect(onStartWatch).toHaveBeenCalledWith({
        durationHours: 6,
        intervalMinutes: 45,
        spokenCode: "All good",
      });
    });
  });
});