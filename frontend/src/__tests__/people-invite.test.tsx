// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InvitePage } from "../pages/InvitePage";
import { PeoplePage } from "../pages/PeoplePage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("People and Invite pages (/people and /invite/:code)", () => {
  it("adds a contact on PeoplePage and calls onAddContact", async () => {
    const onAddContact = vi.fn().mockResolvedValue({
      id: "c-1",
      name: "Asha",
      phone: "+919876543210",
    });

    render(
      <MemoryRouter>
        <PeoplePage onAddContact={onAddContact} />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Contact name/i), {
      target: { value: "Asha" },
    });
    fireEvent.change(screen.getByLabelText(/Phone number/i), {
      target: { value: "+919876543210" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add contact/i }));

    await waitFor(() => {
      expect(onAddContact).toHaveBeenCalledWith({
        name: "Asha",
        phone: "+919876543210",
      });
    });
    expect(screen.getByText("Asha")).toBeTruthy();
  });

  it("accepts invite on InvitePage with route code", async () => {
    const onAcceptInvite = vi.fn().mockResolvedValue(undefined);
    render(
      <MemoryRouter initialEntries={["/invite/INV-42"]}>
        <Routes>
          <Route
            path="/invite/:code"
            element={<InvitePage onAcceptInvite={onAcceptInvite} />}
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("INV-42")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Accept invite/i }));

    await waitFor(() => {
      expect(onAcceptInvite).toHaveBeenCalledWith("INV-42");
    });
    expect(screen.getByRole("status").textContent).toMatch(/trusted contact/i);
  });
});