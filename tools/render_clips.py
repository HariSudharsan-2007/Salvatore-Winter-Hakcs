#!/usr/bin/env python3
"""Render Hindi audio clips from frontend/textlib/hi.json using AWS Polly (Kajal)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXTLIB_HI = ROOT / "frontend" / "textlib" / "hi.json"
OUT_DIR = ROOT / "frontend" / "public" / "clips"
MANIFEST_PATH = OUT_DIR / "manifest.json"

VOICE_ID = "Kajal"
ENGINE = "neural"
LANGUAGE_CODE = "hi-IN"
OUTPUT_FORMAT = "mp3"
SAMPLE_RATE = "24000"
REGION = "ap-south-1"

CLIP_KEYS = [
    "TXT_WATCH_IS_NOT_A_FIX",
    "TXT_DISC_NO_SENSOR",
    "TXT_DISC_NOT_SAFETY",
    "TXT_DISC_PHOTO_LIMITS",
    "TXT_DISC_ESTIMATE_ONLY",
]


def main() -> int:
    try:
        import boto3  # type: ignore
    except ImportError:
        print("boto3 is required. Run: pip install boto3", file=sys.stderr)
        return 1

    hi_texts: dict[str, str] = json.loads(TEXTLIB_HI.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    polly = boto3.client("polly", region_name=REGION)
    manifest: dict[str, dict[str, str]] = {}

    for key in CLIP_KEYS:
        text = hi_texts.get(key)
        if not text:
            print(f"Skipping missing key: {key}", file=sys.stderr)
            continue

        resp = polly.synthesize_speech(
            Text=text,
            VoiceId=VOICE_ID,
            Engine=ENGINE,
            LanguageCode=LANGUAGE_CODE,
            OutputFormat=OUTPUT_FORMAT,
            SampleRate=SAMPLE_RATE,
        )
        audio_bytes = resp["AudioStream"].read()
        sha256 = hashlib.sha256(audio_bytes).hexdigest()
        filename = f"{key}.mp3"
        (OUT_DIR / filename).write_bytes(audio_bytes)
        manifest[key] = {
            "file": f"/clips/{filename}",
            "voice": VOICE_ID,
            "engine": ENGINE,
            "language": LANGUAGE_CODE,
            "sampleRate": SAMPLE_RATE,
            "sha256": sha256,
        }
        print(f"Rendered {filename} ({len(audio_bytes)} bytes)")

    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {MANIFEST_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())