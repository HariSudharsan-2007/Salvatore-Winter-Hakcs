import type { Timeline, TimelinePoint } from "../types/api";

function roundOneDecimal(value: number): number {
  return Math.round((value + Number.EPSILON) * 10) / 10;
}

function formatClockAfterMinutes(startLocal: string, addMinutes: number): string {
  const [hhStr = "22", mmStr = "00"] = startLocal.split(":");
  const startTotalMin = Number(hhStr) * 60 + Number(mmStr);
  const totalMin = (startTotalMin + addMinutes) % (24 * 60);
  const hh = Math.floor(totalMin / 60)
    .toString()
    .padStart(2, "0");
  const mm = (totalMin % 60).toString().padStart(2, "0");
  return `${hh}:${mm}`;
}

export interface TimelineFixtureParams {
  volumeM3: number;
  volumeSource: "DIMENSIONS" | "SIZE_CLASS" | "DEFAULT_LARGE";
  lambdaClosed: number;
  lambdaOpening: number;
  startLocal: string;
  horizonMin: number;
  stepMin: number;
  markerTMin: number | null;
  captionTextId: "TXT_TL_CAPTION_NIGHT" | "TXT_TL_CAPTION_BATH";
}

/**
 * Pure client-side test fixture builder following Blueprint v3.1 Section 11.7.4–11.7.6.
 * For tests and offline preview only; production timelines come from GET/POST /v1/checks.
 */
export function buildTimelineFixture(params: TimelineFixtureParams): Timeline {
  const horizonHours = params.horizonMin / 60;
  const closedEndDenom = 1 - Math.exp(-params.lambdaClosed * horizonHours);

  const points: TimelinePoint[] = [];
  for (let tMin = 0; tMin <= params.horizonMin; tMin += params.stepMin) {
    const tHours = tMin / 60;
    const rawClosed =
      (100 * (1 - Math.exp(-params.lambdaClosed * tHours))) / closedEndDenom;
    const rawOpening =
      (100 *
        (params.lambdaClosed / params.lambdaOpening) *
        (1 - Math.exp(-params.lambdaOpening * tHours))) /
      closedEndDenom;

    points.push({
      tMin,
      clockLocal: formatClockAfterMinutes(params.startLocal, tMin),
      closed: roundOneDecimal(rawClosed),
      opening: roundOneDecimal(rawOpening),
    });
  }

  let marker: Timeline["marker"] = null;
  if (params.markerTMin !== null) {
    const tHours = params.markerTMin / 60;
    const rawClosedAtMarker =
      (100 * (1 - Math.exp(-params.lambdaClosed * tHours))) / closedEndDenom;
    const rawOpeningAtMarker =
      (100 *
        (params.lambdaClosed / params.lambdaOpening) *
        (1 - Math.exp(-params.lambdaOpening * tHours))) /
      closedEndDenom;
    marker = {
      tMin: params.markerTMin,
      clockLocal: formatClockAfterMinutes(params.startLocal, params.markerTMin),
      ratioPercent: Math.round((100 * rawOpeningAtMarker) / rawClosedAtMarker),
    };
  }

  return {
    modelVersion: "vent-timeline.2026-12-17.1",
    illustrative: true,
    provisional: true,
    inputs: {
      volumeM3: params.volumeM3,
      volumeSource: params.volumeSource,
      lambdaClosed: params.lambdaClosed,
      lambdaOpening: params.lambdaOpening,
      startLocal: params.startLocal,
      horizonMin: params.horizonMin,
    },
    points,
    marker,
    captionTextId: params.captionTextId,
    disclaimerTextIds: [
      "TXT_TL_ILLUSTRATIVE",
      "TXT_TL_NOT_A_FIX",
      "TXT_TL_PROVISIONAL",
    ],
  };
}

/** Section 11.7.6 Vector TL1: Night, SMALL (20 m³), unsealed, start 22:00, marker 02:00 (240 min). */
export const NIGHT_SMALL_TIMELINE_FIXTURE: Timeline = buildTimelineFixture({
  volumeM3: 20,
  volumeSource: "SIZE_CLASS",
  lambdaClosed: 0.3,
  lambdaOpening: 0.9584,
  startLocal: "22:00",
  horizonMin: 480,
  stepMin: 15,
  markerTMin: 240,
  captionTextId: "TXT_TL_CAPTION_NIGHT",
});

/** Section 11.7.6 Vector TL6: Bathing, SMALL (6 m³), marker 15 min. */
export const BATH_SMALL_TIMELINE_FIXTURE: Timeline = buildTimelineFixture({
  volumeM3: 6,
  volumeSource: "SIZE_CLASS",
  lambdaClosed: 0.3,
  lambdaOpening: 2.495,
  startLocal: "07:00",
  horizonMin: 30,
  stepMin: 1,
  markerTMin: 15,
  captionTextId: "TXT_TL_CAPTION_BATH",
});
