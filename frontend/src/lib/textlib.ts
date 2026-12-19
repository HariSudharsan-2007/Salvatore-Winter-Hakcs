import en from "../../textlib/en.json";
import hi from "../../textlib/hi.json";
import type { LanguageCode } from "../types/api";

export type TextId = keyof typeof en;

const LIBRARIES: Record<LanguageCode, Record<string, string>> = {
  en,
  hi,
};

export const EMERGENCY_TEXT_IDS = [
  "TXT_EMERGENCY_1",
  "TXT_EMERGENCY_2",
  "TXT_EMERGENCY_3",
  "TXT_EMERGENCY_4",
  "TXT_EMERGENCY_5",
] as const satisfies readonly TextId[];

export const MANDATORY_DISCLAIMER_IDS = [
  "TXT_DISCLAIMER_PHOTO_NO_CO",
  "TXT_DISCLAIMER_CO_INVISIBLE",
  "TXT_DISCLAIMER_NO_GUARANTEE",
  "TXT_DISCLAIMER_FOLLOW_OFFICIAL",
] as const satisfies readonly TextId[];

export function getText(id: TextId | string, lang: LanguageCode): string {
  const lib = LIBRARIES[lang];
  return lib[id] ?? LIBRARIES.en[id] ?? id;
}
