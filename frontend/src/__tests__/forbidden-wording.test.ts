import { describe, expect, it } from "vitest";
import en from "../../textlib/en.json";
import hi from "../../textlib/hi.json";

const FORBIDDEN_PATTERNS: RegExp[] = [
  /\bppm\b/i,
  /\bppb\b/i,
  /\bmg\/m3\b/i,
  /\bmg\/m³\b/i,
  /\bCO[-\s]?free\b/i,
  /\bsafe\s+room\b/i,
  /\bcompletely\s+safe\b/i,
  /\b100%\s*safe\b/i,
  /\bguaranteed\s+safe\b/i,
];

// Approved disclaimers / keys explicitly permitted to contain words like "safe" or "fixed".
const ALLOWED_KEYS = new Set<string>([
  "TXT_DISC_NO_SENSOR",
  "TXT_DISC_NOT_SAFETY",
  "TXT_DISC_PHOTO_LIMITS",
  "TXT_DISC_ESTIMATE_ONLY",
  "TXT_WATCH_IS_NOT_A_FIX",
  "TXT_PUSH_LIMITS",
]);

function findViolations(dict: Record<string, string>, locale: string): string[] {
  const violations: string[] = [];
  for (const [key, value] of Object.entries(dict)) {
    if (ALLOWED_KEYS.has(key) || typeof value !== "string") continue;
    for (const pattern of FORBIDDEN_PATTERNS) {
      if (pattern.test(value)) {
        violations.push(`${locale}:${key} matched ${pattern.source} -> "${value}"`);
      }
    }
  }
  return violations;
}

describe("textlib forbidden-wording checks (Blueprint 11.3 / 11.6 / 11.7.5)", () => {
  it("contains no forbidden units or unsafe claims in en.json", () => {
    expect(findViolations(en as Record<string, string>, "en")).toEqual([]);
  });

  it("contains no forbidden units or unsafe claims in hi.json", () => {
    expect(findViolations(hi as Record<string, string>, "hi")).toEqual([]);
  });
});