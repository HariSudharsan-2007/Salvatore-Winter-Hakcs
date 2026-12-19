import { useCallback, useEffect, useRef, useState } from "react";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

type SpeechRecognitionLike = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: { results: ArrayLike<{ 0: { transcript: string } }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};

type WindowWithSpeech = Window & {
  SpeechRecognition?: new () => SpeechRecognitionLike;
  webkitSpeechRecognition?: new () => SpeechRecognitionLike;
};

export interface BedsidePageProps {
  lang?: LanguageCode;
  watchStatus?: string;
  nextCheckInAt?: string | null;
  spokenCode?: string;
  onCheckIn?: () => Promise<void> | void;
}

export function BedsidePage({
  lang = "en",
  watchStatus = "ACTIVE",
  nextCheckInAt = null,
  spokenCode = "I am OK",
  onCheckIn,
}: BedsidePageProps) {
  const [wakeLockState, setWakeLockState] = useState<"active" | "unsupported" | "error">("unsupported");
  const wakeLockRef = useRef<{ release: () => Promise<void> } | null>(null);

  const [checkingIn, setCheckingIn] = useState(false);
  const [lastFeedback, setLastFeedback] = useState<string | null>(null);
  const [countdownText, setCountdownText] = useState<string>("--:--");

  // Opt-in spoken code (off by default)
  const [speechEnabled, setSpeechEnabled] = useState(false);
  const [speechListening, setSpeechListening] = useState(false);
  const [speechError, setSpeechError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const speechSupported =
    typeof window !== "undefined" &&
    Boolean(
      (window as WindowWithSpeech).SpeechRecognition ||
        (window as WindowWithSpeech).webkitSpeechRecognition
    );

  // Screen Wake Lock: acquire on mount, re-acquire on visibilitychange, release on unmount
  useEffect(() => {
    let cancelled = false;

    const requestWakeLock = async () => {
      if (!("wakeLock" in navigator) || !navigator.wakeLock?.request) {
        setWakeLockState("unsupported");
        return;
      }
      try {
        const sentinel = await navigator.wakeLock.request("screen");
        if (cancelled) {
          await sentinel.release();
          return;
        }
        wakeLockRef.current = sentinel;
        setWakeLockState("active");
      } catch {
        setWakeLockState("error");
      }
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void requestWakeLock();
      }
    };

    void requestWakeLock();
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      if (wakeLockRef.current) {
        void wakeLockRef.current.release();
        wakeLockRef.current = null;
      }
    };
  }, []);

  // Countdown timer to next check-in
  useEffect(() => {
    if (!nextCheckInAt) {
      setCountdownText("Ready");
      return;
    }

    const update = () => {
      const target = new Date(nextCheckInAt).getTime();
      const diffMs = Math.max(0, target - Date.now());
      const totalSec = Math.floor(diffMs / 1000);
      const mins = Math.floor(totalSec / 60);
      const secs = totalSec % 60;
      setCountdownText(`${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`);
    };

    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [nextCheckInAt]);

  const handleCheckIn = useCallback(async () => {
    if (checkingIn) return;
    setCheckingIn(true);
    setLastFeedback(null);
    try {
      if (onCheckIn) {
        await onCheckIn();
      }
      setLastFeedback(`Check-in recorded at ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`);
    } catch {
      setLastFeedback("Check-in failed. Please tap again or call 112 if you feel unwell.");
    } finally {
      setCheckingIn(false);
    }
  }, [checkingIn, onCheckIn]);

  // Opt-in SpeechRecognition lifecycle
  useEffect(() => {
    if (!speechEnabled || !speechSupported) {
      if (recognitionRef.current) {
        recognitionRef.current.stop();
        recognitionRef.current = null;
      }
      setSpeechListening(false);
      return;
    }

    const SpeechCtor =
      (window as WindowWithSpeech).SpeechRecognition ||
      (window as WindowWithSpeech).webkitSpeechRecognition;
    if (!SpeechCtor) return;

    const recognition = new SpeechCtor();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = lang === "hi" ? "hi-IN" : "en-IN";

    recognition.onresult = (event) => {
      const lastIdx = event.results.length - 1;
      const transcript = event.results[lastIdx]?.[0]?.transcript?.toLowerCase() ?? "";
      if (transcript.includes(spokenCode.toLowerCase())) {
        void handleCheckIn();
      }
    };

    recognition.onerror = (event) => {
      setSpeechError(`Voice recognition error: ${event.error}`);
      setSpeechListening(false);
    };

    recognition.onend = () => {
      setSpeechListening(false);
    };

    try {
      recognition.start();
      recognitionRef.current = recognition;
      setSpeechListening(true);
      setSpeechError(null);
    } catch {
      setSpeechError("Could not start voice recognition.");
      setSpeechListening(false);
    }

    return () => {
      recognition.stop();
      recognitionRef.current = null;
      setSpeechListening(false);
    };
  }, [speechEnabled, speechSupported, lang, spokenCode, handleCheckIn]);

  return (
    <main
      style={{
        minHeight: "100vh",
        backgroundColor: "#0b0f14",
        color: "#e5e7eb",
        padding: "1.5rem 1rem 6rem",
        display: "flex",
        flexDirection: "column",
        gap: "1.25rem",
      }}
    >
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h1 style={{ margin: 0, fontSize: "1.35rem", color: "#f9fafb" }}>NightWatch Bedside</h1>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.9rem", color: "#9ca3af" }}>
            Status: <strong style={{ color: "#f3f4f6" }}>{watchStatus}</strong> · Next check-in: {countdownText}
          </p>
        </div>
        <span
          style={{
            fontSize: "0.75rem",
            padding: "0.25rem 0.6rem",
            borderRadius: "999px",
            border: "1px solid #374151",
            color: wakeLockState === "active" ? "#93c5fd" : "#9ca3af",
          }}
        >
          {wakeLockState === "active"
            ? "Screen awake"
            : wakeLockState === "error"
              ? "Wake lock unavailable"
              : "Keep screen on manually"}
        </span>
      </header>

      <div
        role="note"
        style={{
          padding: "0.75rem 1rem",
          borderRadius: "0.5rem",
          border: "1px solid #4b5563",
          backgroundColor: "#111827",
          fontSize: "0.9rem",
          color: "#f3f4f6",
        }}
      >
        {getText("TXT_WATCH_IS_NOT_A_FIX", lang)}
      </div>

      <button
        type="button"
        onClick={() => void handleCheckIn()}
        disabled={checkingIn}
        style={{
          minHeight: "96px",
          width: "100%",
          borderRadius: "0.75rem",
          border: "2px solid #60a5fa",
          backgroundColor: checkingIn ? "#1e3a8a" : "#1d4ed8",
          color: "#ffffff",
          fontSize: "1.4rem",
          fontWeight: 700,
          cursor: checkingIn ? "wait" : "pointer",
        }}
      >
        {checkingIn ? "Checking in..." : "I'm OK"}
      </button>

      {lastFeedback && (
        <p role="status" style={{ margin: 0, textAlign: "center", fontSize: "0.95rem", color: "#cbd5e1" }}>
          {lastFeedback}
        </p>
      )}

      <section
        style={{
          marginTop: "0.5rem",
          padding: "1rem",
          borderRadius: "0.75rem",
          border: "1px solid #374151",
          backgroundColor: "#111827",
        }}
      >
        <label style={{ display: "flex", alignItems: "center", gap: "0.6rem", cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={speechEnabled}
            disabled={!speechSupported}
            onChange={(e) => setSpeechEnabled(e.target.checked)}
          />
          <span>Enable opt-in spoken check-in (&ldquo;{spokenCode}&rdquo;)</span>
        </label>

        {speechEnabled && (
          <p style={{ margin: "0.65rem 0 0", fontSize: "0.85rem", color: "#d1d5db" }}>
            {getText("TXT_SPEECH_DISCLOSURE", lang)}
          </p>
        )}

        {!speechSupported && (
          <p style={{ margin: "0.5rem 0 0", fontSize: "0.8rem", color: "#9ca3af" }}>
            Voice check-in is not supported in this browser.
          </p>
        )}

        {speechListening && (
          <p style={{ margin: "0.5rem 0 0", fontSize: "0.8rem", color: "#93c5fd" }}>
            Listening for &ldquo;{spokenCode}&rdquo;...
          </p>
        )}

        {speechError && (
          <p role="alert" style={{ margin: "0.5rem 0 0", fontSize: "0.8rem", color: "#fca5a5" }}>
            {speechError}
          </p>
        )}
      </section>
    </main>
  );
}