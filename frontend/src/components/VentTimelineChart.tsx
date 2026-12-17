import { useMemo, useRef, useState, type PointerEvent } from "react";
import { getText } from "../lib/textlib";
import type { CoLevel, LanguageCode, SizeClass, Timeline } from "../types/api";

const SVG_WIDTH = 560;
const SVG_HEIGHT = 260;
const PAD_LEFT = 48;
const PAD_RIGHT = 20;
const PAD_TOP = 20;
const PAD_BOTTOM = 38;
const PLOT_WIDTH = SVG_WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_HEIGHT = SVG_HEIGHT - PAD_TOP - PAD_BOTTOM;

// Neutral colours only — never green (Blueprint v3.1 Section 11.7.5).
const CLOSED_LINE_STROKE = "#1f2937";
const OPENING_LINE_STROKE = "#64748b";
const MARKER_LINE_STROKE = "#475569";

export interface VentTimelineChartProps {
  timeline: Timeline;
  language: LanguageCode;
  coLevel?: CoLevel;
  initialSizeClass?: SizeClass;
  onWhatIfChange?: (params: { sizeClass?: SizeClass; startLocal?: string }) => void;
}

function inferInitialSizeClass(timeline: Timeline): SizeClass {
  const { volumeM3 } = timeline.inputs;
  if (volumeM3 < 25) return "SMALL";
  if (volumeM3 < 45) return "MEDIUM";
  return "LARGE";
}

function formatCaption(timeline: Timeline, language: LanguageCode): string | null {
  if (!timeline.marker) {
    return null;
  }
  const template = getText(timeline.captionTextId, language);
  return template
    .replace("{clock}", timeline.marker.clockLocal)
    .replace("{minutes}", String(timeline.marker.tMin))
    .replace("{ratio}", String(timeline.marker.ratioPercent));
}

export function VentTimelineChart({
  timeline,
  language,
  coLevel,
  initialSizeClass,
  onWhatIfChange,
}: VentTimelineChartProps) {
  const points = timeline.points;
  const maxTMin = Math.max(1, timeline.inputs.horizonMin);

  const defaultSelectedIndex = useMemo(() => {
    if (points.length === 0) return 0;
    if (timeline.marker) {
      const markerIdx = points.findIndex(
        (pt) => pt.tMin === timeline.marker?.tMin,
      );
      if (markerIdx >= 0) return markerIdx;
    }
    return points.length - 1;
  }, [points, timeline.marker]);

  const [selectedIndex, setSelectedIndex] = useState<number>(defaultSelectedIndex);
  const [whatIfSize, setWhatIfSize] = useState<SizeClass>(
    () => initialSizeClass ?? inferInitialSizeClass(timeline),
  );
  const [whatIfStart, setWhatIfStart] = useState<string>(
    () => timeline.inputs.startLocal,
  );
  const draggingRef = useRef<boolean>(false);

  const clampedIndex =
    points.length === 0
      ? 0
      : Math.min(Math.max(0, selectedIndex), points.length - 1);
  const selectedPoint = points[clampedIndex] ?? null;

  const xForTMin = (tMin: number): number =>
    PAD_LEFT + (Math.min(Math.max(0, tMin), maxTMin) / maxTMin) * PLOT_WIDTH;

  const yForValue = (val: number): number =>
    PAD_TOP + (1 - Math.min(Math.max(0, val), 100) / 100) * PLOT_HEIGHT;

  const closedPath = useMemo(() => {
    if (points.length === 0) return "";
    return points
      .map(
        (pt, idx) =>
          `${idx === 0 ? "M" : "L"} ${xForTMin(pt.tMin).toFixed(1)} ${yForValue(pt.closed).toFixed(1)}`,
      )
      .join(" ");
  }, [points, maxTMin]);

  const openingPath = useMemo(() => {
    if (points.length === 0) return "";
    return points
      .map(
        (pt, idx) =>
          `${idx === 0 ? "M" : "L"} ${xForTMin(pt.tMin).toFixed(1)} ${yForValue(pt.opening).toFixed(1)}`,
      )
      .join(" ");
  }, [points, maxTMin]);

  const updateFromPointer = (event: PointerEvent<SVGSVGElement>) => {
    if (points.length === 0) return;
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const svgX = ((event.clientX - rect.left) / rect.width) * SVG_WIDTH;
    const ratio = Math.min(
      1,
      Math.max(0, (svgX - PAD_LEFT) / PLOT_WIDTH),
    );
    const targetTMin = ratio * maxTMin;

    let bestIndex = 0;
    let bestDist = Infinity;
    for (let i = 0; i < points.length; i += 1) {
      const pt = points[i];
      if (!pt) continue;
      const dist = Math.abs(pt.tMin - targetTMin);
      if (dist < bestDist) {
        bestDist = dist;
        bestIndex = i;
      }
    }
    setSelectedIndex(bestIndex);
  };

  const title = getText("TXT_TL_TITLE", language);
  const axisLabel = getText("TXT_TL_AXIS", language);
  const caption = formatCaption(timeline, language);
  const isCritical = coLevel === "CRITICAL";

  const remainingDisclaimers = isCritical
    ? timeline.disclaimerTextIds.filter((id) => id !== "TXT_TL_NOT_A_FIX")
    : timeline.disclaimerTextIds;

  const firstPoint = points[0] ?? null;
  const lastPoint = points[points.length - 1] ?? null;
  const markerX = timeline.marker ? xForTMin(timeline.marker.tMin) : null;

  return (
    <section className="bk-card" aria-labelledby="vent-timeline-heading">
      <h2 id="vent-timeline-heading" className="bk-section-title">
        {title}
      </h2>

      {isCritical && (
        <p className="bk-alert-note bk-alert-note--critical" role="note">
          {getText("TXT_TL_NOT_A_FIX", language)}
        </p>
      )}

      <div className="bk-tl-legend" aria-label="Chart legend">
        <span className="bk-tl-legend-item">
          <span
            className="bk-tl-swatch bk-tl-swatch--closed"
            aria-hidden="true"
          />
          <span>{language === "hi" ? "बंद कमरा" : "Closed room"}</span>
        </span>
        <span className="bk-tl-legend-item">
          <span
            className="bk-tl-swatch bk-tl-swatch--opening"
            aria-hidden="true"
          />
          <span>{language === "hi" ? "2 इंच खुली खिड़की" : "2-inch opening"}</span>
        </span>
      </div>

      <p className="bk-tl-axis-label">{axisLabel}</p>

      <div className="bk-tl-chart-wrap">
        <svg
          viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
          className="bk-tl-svg"
          role="img"
          aria-label={title}
          onPointerDown={(e) => {
            draggingRef.current = true;
            updateFromPointer(e);
          }}
          onPointerMove={(e) => {
            if (draggingRef.current) {
              updateFromPointer(e);
            }
          }}
          onPointerUp={() => {
            draggingRef.current = false;
          }}
          onPointerLeave={() => {
            draggingRef.current = false;
          }}
        >
          {/* Horizontal reference gridlines at 0, 50, 100 (unitless relative index) */}
          {[0, 50, 100].map((tick) => {
            const y = yForValue(tick);
            return (
              <g key={tick}>
                <line
                  x1={PAD_LEFT}
                  y1={y}
                  x2={SVG_WIDTH - PAD_RIGHT}
                  y2={y}
                  stroke="#e5e7eb"
                  strokeWidth="1"
                />
                <text
                  x={PAD_LEFT - 8}
                  y={y + 4}
                  textAnchor="end"
                  fontSize="11"
                  fill="#4b5563"
                >
                  {tick}
                </text>
              </g>
            );
          })}

          {/* Axes */}
          <line
            x1={PAD_LEFT}
            y1={PAD_TOP}
            x2={PAD_LEFT}
            y2={SVG_HEIGHT - PAD_BOTTOM}
            stroke="#9ca3af"
            strokeWidth="1"
          />
          <line
            x1={PAD_LEFT}
            y1={SVG_HEIGHT - PAD_BOTTOM}
            x2={SVG_WIDTH - PAD_RIGHT}
            y2={SVG_HEIGHT - PAD_BOTTOM}
            stroke="#9ca3af"
            strokeWidth="1"
          />

          {/* Vertical marker (e.g., 02:00 or showerMin) */}
          {timeline.marker && markerX !== null && (
            <g data-testid="timeline-marker">
              <line
                x1={markerX}
                y1={PAD_TOP}
                x2={markerX}
                y2={SVG_HEIGHT - PAD_BOTTOM}
                stroke={MARKER_LINE_STROKE}
                strokeWidth="1.5"
                strokeDasharray="3 3"
              />
              <text
                x={markerX}
                y={PAD_TOP - 5}
                textAnchor="middle"
                fontSize="11"
                fontWeight="600"
                fill="#374151"
              >
                {timeline.marker.clockLocal}
              </text>
            </g>
          )}

          {/* Closed room curve */}
          {closedPath && (
            <path
              d={closedPath}
              fill="none"
              stroke={CLOSED_LINE_STROKE}
              strokeWidth="2.5"
              strokeLinejoin="round"
              strokeLinecap="round"
              data-series="closed"
            />
          )}

          {/* 2-inch opening curve */}
          {openingPath && (
            <path
              d={openingPath}
              fill="none"
              stroke={OPENING_LINE_STROKE}
              strokeWidth="2.5"
              strokeDasharray="6 4"
              strokeLinejoin="round"
              strokeLinecap="round"
              data-series="opening"
            />
          )}

          {/* Selected scrub point */}
          {selectedPoint && (
            <g data-testid="timeline-scrubber-point">
              <line
                x1={xForTMin(selectedPoint.tMin)}
                y1={PAD_TOP}
                x2={xForTMin(selectedPoint.tMin)}
                y2={SVG_HEIGHT - PAD_BOTTOM}
                stroke="#374151"
                strokeWidth="1.25"
              />
              <circle
                cx={xForTMin(selectedPoint.tMin)}
                cy={yForValue(selectedPoint.closed)}
                r="4.5"
                fill={CLOSED_LINE_STROKE}
              />
              <circle
                cx={xForTMin(selectedPoint.tMin)}
                cy={yForValue(selectedPoint.opening)}
                r="4.5"
                fill={OPENING_LINE_STROKE}
              />
            </g>
          )}

          {/* X-axis start and end labels */}
          {firstPoint && (
            <text
              x={PAD_LEFT}
              y={SVG_HEIGHT - 14}
              textAnchor="start"
              fontSize="11"
              fill="#4b5563"
            >
              {firstPoint.clockLocal}
            </text>
          )}
          {lastPoint && (
            <text
              x={SVG_WIDTH - PAD_RIGHT}
              y={SVG_HEIGHT - 14}
              textAnchor="end"
              fontSize="11"
              fill="#4b5563"
            >
              {lastPoint.clockLocal}
            </text>
          )}
        </svg>
      </div>

      {points.length > 0 && selectedPoint && (
        <div className="bk-tl-scrubber">
          <label className="bk-tl-scrubber-label" htmlFor="vent-timeline-range">
            {language === "hi" ? "समय चुनें" : "Scrub time"}:{" "}
            <strong>{selectedPoint.clockLocal}</strong>
          </label>
          <input
            id="vent-timeline-range"
            type="range"
            min={0}
            max={Math.max(0, points.length - 1)}
            value={clampedIndex}
            onChange={(e) => setSelectedIndex(Number(e.target.value))}
            aria-label={language === "hi" ? "समय स्क्रबर" : "Timeline scrubber"}
          />
          <div className="bk-tl-readout" data-testid="timeline-readout">
            <span>
              {language === "hi" ? "समय" : "Time"}:{" "}
              <strong>{selectedPoint.clockLocal}</strong>
            </span>
            <span>
              {language === "hi" ? "बंद कमरा" : "Closed"}:{" "}
              <strong>{selectedPoint.closed}</strong>
            </span>
            <span>
              {language === "hi" ? "2 इंच खुली" : "2-inch opening"}:{" "}
              <strong>{selectedPoint.opening}</strong>
            </span>
          </div>
        </div>
      )}

      {caption && <p className="bk-tl-caption">{caption}</p>}

      {onWhatIfChange && (
        <div className="bk-tl-whatif" aria-label="What-if controls">
          <label className="bk-tl-whatif-field">
            <span>{language === "hi" ? "कमरे का आकार" : "Room size"}</span>
            <select
              value={whatIfSize}
              onChange={(e) => {
                const nextSize = e.target.value as SizeClass;
                setWhatIfSize(nextSize);
                onWhatIfChange({
                  sizeClass: nextSize,
                  startLocal: whatIfStart,
                });
              }}
            >
              <option value="SMALL">{language === "hi" ? "छोटा" : "Small"}</option>
              <option value="MEDIUM">{language === "hi" ? "मध्यम" : "Medium"}</option>
              <option value="LARGE">{language === "hi" ? "बड़ा" : "Large"}</option>
            </select>
          </label>

          <label className="bk-tl-whatif-field">
            <span>{language === "hi" ? "शुरू समय" : "Start time"}</span>
            <input
              type="time"
              value={whatIfStart}
              onChange={(e) => {
                const nextStart = e.target.value;
                setWhatIfStart(nextStart);
                onWhatIfChange({
                  sizeClass: whatIfSize,
                  startLocal: nextStart,
                });
              }}
            />
          </label>
        </div>
      )}

      <aside className="bk-disclaimers" aria-label="Timeline disclaimers">
        <ul>
          {remainingDisclaimers.map((disclaimerId) => (
            <li key={disclaimerId}>{getText(disclaimerId, language)}</li>
          ))}
        </ul>
      </aside>
    </section>
  );
}
