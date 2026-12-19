// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BedsidePage } from "../pages/BedsidePage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("BedsidePage (/bedside)", () => {
  it("requests and releases screen wake lock and renders TXT_WATCH_IS_NOT_A_FIX", async () => {
    const release = vi.fn().mockResolvedValue(undefined);
    const request = vi.fn().mockResolvedValue({ release });
    Object.defineProperty(navigator, "wakeLock", {
      value: { request },
      configurable: true,
    });

    const { unmount } = render(<BedsidePage />);

    await waitFor(() => {
      expect(request).toHaveBeenCalledWith("screen");
    });

    expect(
      screen.getByText(/NightWatch does not make it safe to sleep with this hazard/i)
    ).toBeTruthy();

    const button = screen.getByRole("button", { name: "I'm OK" });
    expect(button.style.minHeight).toBe("96px");

    unmount();
    await waitFor(() => {
      expect(release).toHaveBeenCalled();
    });
  });

  it("calls onCheckIn when I'm OK is tapped and shows feedback", async () => {
    const onCheckIn = vi.fn().mockResolvedValue(undefined);
    render(<BedsidePage onCheckIn={onCheckIn} />);

    fireEvent.click(screen.getByRole("button", { name: "I'm OK" }));

    await waitFor(() => {
      expect(onCheckIn).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByRole("status").textContent).toMatch(/Check-in recorded/i);
  });

  it("shows TXT_SPEECH_DISCLOSURE only after spoken check-in is toggled on", () => {
    const mockRec = {
      continuous: false,
      interimResults: false,
      lang: "",
      onresult: null,
      onerror: null,
      onend: null,
      start: vi.fn(),
      stop: vi.fn(),
    };
    Object.defineProperty(window, "SpeechRecognition", {
      value: vi.fn(() => mockRec),
      configurable: true,
    });

    render(<BedsidePage />);

    expect(screen.queryByText(/Band Kamra never receives your voice/i)).toBeNull();

    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);

    expect(screen.getByText(/Band Kamra never receives your voice/i)).toBeTruthy();
    expect(mockRec.start).toHaveBeenCalled();
  });
});