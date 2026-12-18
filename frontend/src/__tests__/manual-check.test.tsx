// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { ManualCheckPage } from "../pages/ManualCheckPage";

afterEach(() => {
  cleanup();
});

describe("ManualCheckPage (/checks/manual)", () => {
  it("flags sleeping with an angithi as critical", () => {
    render(
      <MemoryRouter>
        <ManualCheckPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Heating or fire source/i), {
      target: { value: "angithi" },
    });
    fireEvent.click(screen.getByLabelText(/Someone plans to sleep/i));
    fireEvent.click(screen.getByRole("button", { name: /Assess risk/i }));

    expect(screen.getByRole("status").textContent).toMatch(/Critical hazard: act now/i);
  });
});