// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VentTimelineChart } from "../components/VentTimelineChart";
import {
  BATH_SMALL_TIMELINE_FIXTURE,
  NIGHT_SMALL_TIMELINE_FIXTURE,
} from "../lib/timelineFixture";

function isGreenHex(color: string | null): boolean {
  if (!color) return false;
  const normalized = color.trim().toLowerCase();
  if (normalized.includes("green")) return true;
  const match = /^#([0-9a-f]{6})$/.exec(normalized);
  if (!match) return false;
  const hex = match[1]!;
  const r = Number.parseInt(hex.slice(0, 2), 16);
  const g = Number.parseInt(hex.slice(2, 4), 16);
  const b = Number.parseInt(hex.slice(4, 6), 16);
  // Green-dominant hues have G noticeably higher than both R and B.
  return g > r + 15 && g > b + 15;
}

describe("VentTimelineChart and test fixtures (Section 11.7)", () => {
  afterEach(() => {
    cleanup();
  });

  it("matches Section 11.7.6 test vectors TL1, TL6, and TL8", () => {
    const tl1MarkerPt = NIGHT_SMALL_TIMELINE_FIXTURE.points.find(
      (pt) => pt.tMin === 240,
    );
    expect(tl1MarkerPt).toEqual({
      tMin: 240,
      clockLocal: "02:00",
      closed: 76.9,
      opening: 33.7,
    });
    expect(NIGHT_SMALL_TIMELINE_FIXTURE.marker).toEqual({
      tMin: 240,
      clockLocal: "02:00",
      ratioPercent: 44,
    });

    const tl6MarkerPt = BATH_SMALL_TIMELINE_FIXTURE.points.find(
      (pt) => pt.tMin === 15,
    );
    expect(tl6MarkerPt).toEqual({
      tMin: 15,
      clockLocal: "07:15",
      closed: 51.9,
      opening: 40.1,
    });
    expect(BATH_SMALL_TIMELINE_FIXTURE.marker).toEqual({
      tMin: 15,
      clockLocal: "07:15",
      ratioPercent: 77,
    });

    for (const fixture of [
      NIGHT_SMALL_TIMELINE_FIXTURE,
      BATH_SMALL_TIMELINE_FIXTURE,
    ]) {
      for (const pt of fixture.points) {
        expect(pt.opening).toBeLessThanOrEqual(pt.closed);
      }
      const last = fixture.points[fixture.points.length - 1];
      expect(last?.closed).toBe(100);
    }
  });

  it("renders neutral non-green line strokes, no concentration unit text, and vertical marker with caption", () => {
    const { container } = render(
      <VentTimelineChart
        timeline={NIGHT_SMALL_TIMELINE_FIXTURE}
        language="en"
      />,
    );

    const closedPath = container.querySelector('path[data-series="closed"]');
    const openingPath = container.querySelector('path[data-series="opening"]');
    expect(closedPath).toBeTruthy();
    expect(openingPath).toBeTruthy();

    const closedStroke = closedPath?.getAttribute("stroke") ?? null;
    const openingStroke = openingPath?.getAttribute("stroke") ?? null;
    expect(closedStroke).toBe("#1f2937");
    expect(openingStroke).toBe("#64748b");
    expect(isGreenHex(closedStroke)).toBe(false);
    expect(isGreenHex(openingStroke)).toBe(false);

    expect(screen.getByTestId("timeline-marker")).toBeTruthy();
    expect(
      screen.getByText("Illustration: closed room versus a 2-inch opening"),
    ).toBeTruthy();
    expect(
      screen.getByText("Relative build-up, closed room at end = 100"),
    ).toBeTruthy();
    expect(
      screen.getByText(
        "In this simple model, at 02:00 the build-up with a 2-inch opening is about 44% of the closed-room curve.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Closed room")).toBeTruthy();
    expect(screen.getByText("2-inch opening")).toBeTruthy();

    expect(
      screen.getByText(
        "This is an illustration from a simple model. It is not a measurement of carbon monoxide.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByText(
        "An opening slows the build-up in this model. It does not make it acceptable to sleep with a burning angithi or heater in the room.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByText(
        "The model's assumptions are provisional and have not been checked by a safety expert.",
      ),
    ).toBeTruthy();

    const allText = container.textContent ?? "";
    expect(allText).not.toMatch(/\b(ppm|mg\/m|level of CO)\b/i);
  });

  it("renders bathing caption with minutes and ratioPercent", () => {
    render(
      <VentTimelineChart
        timeline={BATH_SMALL_TIMELINE_FIXTURE}
        language="en"
      />,
    );

    expect(
      screen.getByText(
        "In this simple model, after 15 minutes the build-up with a 2-inch opening is about 77% of the closed-room curve.",
      ),
    ).toBeTruthy();
  });

  it("places TXT_TL_NOT_A_FIX before the SVG chart when coLevel is CRITICAL", () => {
    const { container } = render(
      <VentTimelineChart
        timeline={NIGHT_SMALL_TIMELINE_FIXTURE}
        language="en"
        coLevel="CRITICAL"
      />,
    );

    const notAFixEl = screen.getByText(
      "An opening slows the build-up in this model. It does not make it acceptable to sleep with a burning angithi or heater in the room.",
    );
    const svgEl = container.querySelector("svg");
    expect(svgEl).toBeTruthy();

    // Verify TXT_TL_NOT_A_FIX precedes <svg> in DOM order
    const relation = notAFixEl.compareDocumentPosition(svgEl!);
    expect(relation & Node.DOCUMENT_POSITION_FOLLOWING).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("updates readout on scrubber interaction and invokes onWhatIfChange", () => {
    const onWhatIfChange = vi.fn();
    render(
      <VentTimelineChart
        timeline={NIGHT_SMALL_TIMELINE_FIXTURE}
        language="en"
        onWhatIfChange={onWhatIfChange}
      />,
    );

    const readout = screen.getByTestId("timeline-readout");
    expect(readout.textContent).toContain("02:00");
    expect(readout.textContent).toContain("76.9");
    expect(readout.textContent).toContain("33.7");

    const slider = screen.getByRole("slider", { name: "Timeline scrubber" });
    fireEvent.change(slider, { target: { value: "0" } });
    expect(readout.textContent).toContain("22:00");
    expect(readout.textContent).toContain("0");

    const lastIdx = String(NIGHT_SMALL_TIMELINE_FIXTURE.points.length - 1);
    fireEvent.change(slider, { target: { value: lastIdx } });
    expect(readout.textContent).toContain("06:00");
    expect(readout.textContent).toContain("100");

    fireEvent.change(screen.getByLabelText("Room size"), {
      target: { value: "LARGE" },
    });
    expect(onWhatIfChange).toHaveBeenCalledWith({
      sizeClass: "LARGE",
      startLocal: "22:00",
    });

    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "23:00" },
    });
    expect(onWhatIfChange).toHaveBeenCalledWith({
      sizeClass: "LARGE",
      startLocal: "23:00",
    });
  });
});
