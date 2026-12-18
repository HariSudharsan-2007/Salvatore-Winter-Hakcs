// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CheckPage } from "../pages/CheckPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("CheckPage (/check)", () => {
  it("renders mandatory disclaimers and keeps analyze button disabled until a photo is chosen", () => {
    render(<CheckPage />);

    expect(screen.getByText(/A photo cannot measure carbon monoxide/i)).toBeTruthy();

    const button = screen.getByRole("button", { name: /Analyze room photo/i }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it("shows localized retake message when onSubmitPhoto returns a retake reason", async () => {
    const createObjectURL = vi.fn(() => "blob:mock-preview");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectURL, configurable: true });

    const onSubmitPhoto = vi.fn().mockResolvedValue({ retakeReason: "TXT_RETAKE_TOO_DARK" });
    render(<CheckPage onSubmitPhoto={onSubmitPhoto} />);

    const file = new File(["dummy"], "room.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText(/Room photo/i), { target: { files: [file] } });

    const button = screen.getByRole("button", { name: /Analyze room photo/i }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);

    fireEvent.click(button);

    await waitFor(() => {
      expect(onSubmitPhoto).toHaveBeenCalledWith(file);
    });
    expect(screen.getByRole("alert").textContent).toMatch(/The photo is too dark/i);
  });
});