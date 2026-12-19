// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RoomDetailPage } from "../pages/RoomDetailPage";
import { RoomsPage } from "../pages/RoomsPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Rooms pages (/rooms and /rooms/:roomId)", () => {
  it("adds a room on RoomsPage and calls onCreateRoom", async () => {
    const onCreateRoom = vi.fn().mockResolvedValue({
      id: "r-1",
      name: "Master Bedroom",
      heatingType: "Angithi / wood fire",
    });

    render(
      <MemoryRouter>
        <RoomsPage onCreateRoom={onCreateRoom} />
      </MemoryRouter>
    );

    expect(screen.getByText(/No rooms saved yet/i)).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/Room name/i), {
      target: { value: "Master Bedroom" },
    });
    fireEvent.change(screen.getByLabelText(/Heating appliance/i), {
      target: { value: "Angithi / wood fire" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add room/i }));

    await waitFor(() => {
      expect(onCreateRoom).toHaveBeenCalledWith({
        name: "Master Bedroom",
        heatingType: "Angithi / wood fire",
      });
    });
    expect(screen.getByText("Master Bedroom")).toBeTruthy();
  });

  it("renders roomId on RoomDetailPage", () => {
    render(
      <MemoryRouter initialEntries={["/rooms/r-42"]}>
        <Routes>
          <Route
            path="/rooms/:roomId"
            element={<RoomDetailPage roomName="Guest Room" heatingType="Electric heater" />}
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("Guest Room")).toBeTruthy();
    expect(screen.getByText("r-42")).toBeTruthy();
    expect(screen.getByText("Electric heater")).toBeTruthy();
  });
});