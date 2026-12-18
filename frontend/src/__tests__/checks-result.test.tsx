// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AfterFixPage } from "../pages/AfterFixPage";
import { CheckResultPage } from "../pages/CheckResultPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Check result and after-fix pages", () => {
  it("renders checkId, critical level text, and mandatory disclaimers on CheckResultPage", () => {
    render(
      <MemoryRouter initialEntries={["/checks/chk-7"]}>
        <Routes>
          <Route
            path="/checks/:checkId"
            element={<CheckResultPage levelKey="TXT_LEVEL_CRITICAL" />}
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("chk-7")).toBeTruthy();
    expect(screen.getByText(/Critical hazard: act now/i)).toBeTruthy();
    expect(screen.getByText(/A photo cannot measure carbon monoxide/i)).toBeTruthy();
  });

  it("calls onComparePhoto on AfterFixPage and displays localized comparison result", async () => {
    const onComparePhoto = vi.fn().mockResolvedValue("TXT_CMP_LOWER_OBSERVED");
    render(
      <MemoryRouter initialEntries={["/checks/chk-7/after-fix"]}>
        <Routes>
          <Route
            path="/checks/:checkId/after-fix"
            element={<AfterFixPage onComparePhoto={onComparePhoto} />}
          />
        </Routes>
      </MemoryRouter>
    );

    const file = new File(["after"], "after.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText(/Updated room photo/i), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Compare with previous check/i }));

    await waitFor(() => {
      expect(onComparePhoto).toHaveBeenCalledWith("chk-7", file);
    });
    expect(screen.getByRole("status").textContent).toMatch(/Lower observed risk than before/i);
  });
});