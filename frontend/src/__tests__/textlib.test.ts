import { describe, expect, it } from "vitest";
import en from "../../textlib/en.json";
import hi from "../../textlib/hi.json";

type TextLibrary = Record<string, string>;

const LIBRARIES: ReadonlyArray<{ lang: "en" | "hi"; data: TextLibrary }> = [
  { lang: "en", data: en },
  { lang: "hi", data: hi },
];

const REQUIRED_KEYS = [
  // 11.1 Classification vocabulary
  "TXT_LEVEL_CRITICAL",
  "TXT_LEVEL_HIGH",
  "TXT_LEVEL_MODERATE",
  "TXT_LEVEL_LOWER_OBSERVED",
  "TXT_LEVEL_INCONCLUSIVE",
  "TXT_FIRE_HIGH",
  "TXT_FIRE_ADVISORY",

  // 11.2 Action library
  "ACT_NO_FIRE_IN_SLEEPING_ROOM",
  "ACT_HEATER_OFF_BEFORE_SLEEP",
  "ACT_KEEP_WINDOW_OPEN",
  "ACT_REMOVE_SEALING",
  "ACT_BATHROOM_VENTILATION",
  "ACT_USE_SHOWER_MODE",
  "ACT_STOVE_OFF",
  "ACT_HEATER_CLEARANCE",
  "ACT_SYMPTOMS_LEAVE_CALL_112",
  "ACT_GET_CO_ALARM",
  "ACT_RETAKE_IF_MISIDENTIFIED",

  // 11.3 Mandatory disclaimers
  "TXT_DISCLAIMER_PHOTO_NO_CO",
  "TXT_DISCLAIMER_CO_INVISIBLE",
  "TXT_DISCLAIMER_NO_GUARANTEE",
  "TXT_DISCLAIMER_FOLLOW_OFFICIAL",

  // 11.4 Critical-hazard response
  "TXT_CRITICAL_HEADLINE",
  "TXT_WATCH_IS_NOT_A_FIX",

  // 11.5 Emergency guidance (static, /emergency)
  "TXT_EMERGENCY_1",
  "TXT_EMERGENCY_2",
  "TXT_EMERGENCY_3",
  "TXT_EMERGENCY_4",
  "TXT_EMERGENCY_5",

  // 10.11 After-fix comparison headlines
  "TXT_CMP_NOT_COMPARABLE",
  "TXT_CMP_PROVISIONAL",
  "TXT_CMP_HAZARD_REMAINS",
  "TXT_CMP_HIGHER",
  "TXT_CMP_SAME",
  "TXT_CMP_LOWER_OBSERVED",
  "TXT_CMP_LOWER_STILL_RISK",

  // 11.7.5 Illustrative ventilation timeline
  "TXT_TL_TITLE",
  "TXT_TL_AXIS",
  "TXT_TL_CAPTION_NIGHT",
  "TXT_TL_CAPTION_BATH",
  "TXT_TL_ILLUSTRATIVE",
  "TXT_TL_NOT_A_FIX",
  "TXT_TL_PROVISIONAL",

  // 12.13.2 & Table F31 Rescue card
  "TXT_RESCUE_1",
  "TXT_RESCUE_DO_NOT_ENTER",
  "TXT_RESCUE_3",
  "TXT_RESCUE_4",
  "TXT_RESCUE_5",
  "TXT_RESCUE_EXPIRED",

  // 12.12, 16.6, 17.6
  "TXT_DEMO_PREFIX",
  "TXT_PUSH_LIMITS",
  "TXT_SPEECH_DISCLOSURE",
] as const;

const SAFE_EXCEPTION_KEYS = new Set([
  "TXT_DISCLAIMER_NO_GUARANTEE",
  "TXT_WATCH_IS_NOT_A_FIX",
  "TXT_EMERGENCY_4",
]);

function wholeWordRegex(phrase: string): RegExp {
  const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![A-Za-z0-9_])${escaped}(?![A-Za-z0-9_])`, "i");
}

const GENERAL_FORBIDDEN_TERMS = [
  "safe",
  "surakshit",
  "no CO",
  "CO-free",
  "koi khatra nahin",
  "khatra nahin hai",
  "guaranteed",
  "fixed",
  "all clear",
  "ppm",
  "mg/m",
] as const;

const ENTRY_FORBIDDEN_TERMS = [
  "enter",
  "go in",
  "go inside",
  "andar jaa",
  "andar jaiye",
] as const;

describe("Blueprint v3.1 Section 11 text libraries", () => {
  it("contains identical keys and non-empty strings in both English and Hindi", () => {
    const enKeys = Object.keys(en).sort();
    const hiKeys = Object.keys(hi).sort();
    expect(hiKeys).toEqual(enKeys);

    for (const { lang, data } of LIBRARIES) {
      for (const key of REQUIRED_KEYS) {
        expect(data[key], `${lang}.${key} should be a non-empty string`).toEqual(
          expect.any(String),
        );
        expect(
          data[key]?.trim().length ?? 0,
          `${lang}.${key} must not be blank`,
        ).toBeGreaterThan(0);
      }
    }
  });

  it("enforces Section 11.6 forbidden wording across all entries", () => {
    for (const { lang, data } of LIBRARIES) {
      for (const [key, value] of Object.entries(data)) {
        if (key === "textLibVersion") continue;

        for (const term of GENERAL_FORBIDDEN_TERMS) {
          if (term === "safe" && SAFE_EXCEPTION_KEYS.has(key)) {
            continue;
          }
          expect(
            wholeWordRegex(term).test(value),
            `${lang}.${key} must not contain forbidden term "${term}": "${value}"`,
          ).toBe(false);
        }

        if (lang === "hi") {
          expect(
            value.includes("सुरक्षित"),
            `hi.${key} must not contain "सुरक्षित": "${value}"`,
          ).toBe(false);
        }
      }
    }
  });

  it("forbids entry instructions in TXT_RESCUE_*, TXT_EMAIL_*, and TXT_SMS_* except TXT_RESCUE_DO_NOT_ENTER", () => {
    for (const { lang, data } of LIBRARIES) {
      for (const [key, value] of Object.entries(data)) {
        if (!/^TXT_(RESCUE|EMAIL|SMS)_/.test(key)) {
          continue;
        }
        if (key === "TXT_RESCUE_DO_NOT_ENTER") {
          continue;
        }

        for (const term of ENTRY_FORBIDDEN_TERMS) {
          expect(
            wholeWordRegex(term).test(value),
            `${lang}.${key} must not contain entry phrase "${term}": "${value}"`,
          ).toBe(false);
        }
      }
    }
  });

  it("enforces TL10 restrictions on TXT_TL_* entries", () => {
    const tlForbidden = ["safe", "ppm", "mg", "level of CO"] as const;
    for (const { lang, data } of LIBRARIES) {
      for (const [key, value] of Object.entries(data)) {
        if (!key.startsWith("TXT_TL_")) continue;
        for (const term of tlForbidden) {
          expect(
            wholeWordRegex(term).test(value),
            `${lang}.${key} must not contain "${term}": "${value}"`,
          ).toBe(false);
        }
      }
    }
  });
});
