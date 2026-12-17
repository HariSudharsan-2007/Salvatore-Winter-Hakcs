import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, BandKamraApiClient, createApiClient } from "../lib/api";
import { getText } from "../lib/textlib";
import type {
  AckResult,
  AddressInfo,
  DeclaredSource,
  LanguageCode,
  RescueAckOutcome,
  RescueAttestation,
  RescueCardView,
} from "../types/api";

const RESCUE_POLL_INTERVAL_MS = 10_000;

const DEFAULT_INSTRUCTION_TEXT_IDS = [
  "TXT_RESCUE_1",
  "TXT_RESCUE_DO_NOT_ENTER",
  "TXT_RESCUE_3",
  "TXT_RESCUE_4",
  "TXT_RESCUE_5",
] as const;

const HEATING_SOURCE_LABELS: Record<DeclaredSource, { en: string; hi: string }> = {
  CHARCOAL_ANGITHI: { en: "Charcoal angithi", hi: "कोयले की अंगीठी" },
  WOOD_FIRE: { en: "Wood fire", hi: "लकड़ी की आग" },
  KEROSENE_HEATER: { en: "Kerosene heater", hi: "केरोसीन हीटर" },
  GAS_HEATER: { en: "Gas heater", hi: "गैस हीटर" },
  GAS_GEYSER: { en: "Gas geyser", hi: "गैस गीज़र" },
  GAS_STOVE: { en: "Gas stove", hi: "गैस चूल्हा" },
  ELECTRIC_ROOM_HEATER: { en: "Electric room heater", hi: "इलेक्ट्रिक रूम हीटर" },
  NONE: { en: "None", hi: "कोई नहीं" },
};

export function extractRescueTokenFromHash(hash: string): string | null {
  if (!hash) {
    return null;
  }
  const trimmed = hash.startsWith("#") ? hash.slice(1) : hash;
  if (!trimmed) {
    return null;
  }
  const params = new URLSearchParams(trimmed);
  const token = params.get("t")?.trim() ?? "";
  return token.length > 0 ? token : null;
}

export async function computeRescueTokenHash16(token: string): Promise<string> {
  const bytes = new TextEncoder().encode(token);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const hex = Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return hex.slice(0, 16);
}

export async function buildRescueAckIdempotencyKey(
  token: string,
  outcome: RescueAckOutcome,
): Promise<string> {
  const hash16 = await computeRescueTokenHash16(token);
  return `${hash16}:${outcome}`;
}

function formatIstTimestamp(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  try {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      dateStyle: "medium",
      timeStyle: "short",
    }).format(date);
  } catch {
    return iso;
  }
}

function buildTextOnlyMapsHref(address: AddressInfo): string {
  const parts = [address.line, address.landmark, address.pinCode]
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  return `geo:0,0?q=${encodeURIComponent(parts.join(", "))}`;
}

export interface RescueCardPageProps {
  language: LanguageCode;
  apiClient?: BandKamraApiClient;
  pollIntervalMs?: number;
}

export function RescueCardPage({
  language,
  apiClient,
  pollIntervalMs = RESCUE_POLL_INTERVAL_MS,
}: RescueCardPageProps) {
  const client = useMemo(
    () => apiClient ?? createApiClient(),
    [apiClient],
  );

  // Token is read once from the URL fragment and kept in React memory only.
  const [token] = useState<string | null>(() =>
    typeof window !== "undefined"
      ? extractRescueTokenFromHash(window.location.hash)
      : null,
  );

  const [card, setCard] = useState<RescueCardView | null>(null);
  const [loading, setLoading] = useState<boolean>(token !== null);
  const [expiredOrInvalid, setExpiredOrInvalid] = useState<boolean>(
    token === null,
  );
  const [pollWarning, setPollWarning] = useState<string | null>(null);

  const [selectedAttestation, setSelectedAttestation] =
    useState<RescueAttestation | null>(null);
  const [ackSubmitting, setAckSubmitting] = useState<boolean>(false);
  const [ackNotice, setAckNotice] = useState<string | null>(null);
  const [ackResult, setAckResult] = useState<AckResult | null>(null);

  const etagRef = useRef<string | null>(null);
  const stoppedRef = useRef<boolean>(token === null);

  // Immediately remove #t=... from the address bar so it never stays in history.
  useEffect(() => {
    if (typeof window !== "undefined" && window.location.hash) {
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search,
      );
    }
  }, []);

  // Ensure <meta name="robots" content="noindex" /> is set for /r (Section 16.7).
  useEffect(() => {
    if (typeof document === "undefined") {
      return undefined;
    }
    const existing = document.querySelector<HTMLMetaElement>(
      'meta[name="robots"]',
    );
    if (existing) {
      const prevContent = existing.getAttribute("content");
      existing.setAttribute("content", "noindex");
      return () => {
        if (prevContent === null) {
          existing.removeAttribute("content");
        } else {
          existing.setAttribute("content", prevContent);
        }
      };
    }

    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex";
    document.head.appendChild(meta);
    return () => {
      meta.remove();
    };
  }, []);

  const fetchCard = useCallback(
    async (signal?: AbortSignal) => {
      if (!token || stoppedRef.current) {
        return;
      }

      try {
        const res = await client.getRescueCard(token, {
          ifNoneMatch: etagRef.current ?? undefined,
          signal,
        });

        if (signal?.aborted) {
          return;
        }

        if (res.etag) {
          etagRef.current = res.etag;
        }
        if (!res.notModified && res.data) {
          setCard(res.data);
        }
        setPollWarning(null);
        setLoading(false);
      } catch (err) {
        if (signal?.aborted) {
          return;
        }

        if (
          err instanceof ApiError &&
          (err.status === 401 ||
            err.status === 410 ||
            err.code === "RESCUE_TOKEN_INVALID" ||
            err.code === "RESCUE_EXPIRED")
        ) {
          stoppedRef.current = true;
          setCard(null);
          setExpiredOrInvalid(true);
          setLoading(false);
          return;
        }

        setLoading(false);
        setPollWarning(
          language === "hi"
            ? "ताज़ा स्थिति लोड नहीं हो सकी। 10 सेकंड में फिर प्रयास किया जाएगा।"
            : "Could not refresh status. Retrying in 10 seconds.",
        );
      }
    },
    [client, language, token],
  );

  useEffect(() => {
    if (!token) {
      return undefined;
    }

    stoppedRef.current = false;
    const controller = new AbortController();
    void fetchCard(controller.signal);

    const timerId = window.setInterval(() => {
      if (!stoppedRef.current) {
        void fetchCard(controller.signal);
      }
    }, pollIntervalMs);

    return () => {
      controller.abort();
      window.clearInterval(timerId);
    };
  }, [fetchCard, pollIntervalMs, token]);

  const handleSubmitAck = async (outcome: RescueAckOutcome) => {
    if (!token || ackSubmitting) {
      return;
    }
    if (outcome === "ACK_OK" && !selectedAttestation) {
      setAckNotice(
        language === "hi"
          ? "कृपया पहले चुनें कि आपने बात की या बाहर से मिलकर जांच की।"
          : "Please choose how you checked before confirming they are OK.",
      );
      return;
    }

    setAckSubmitting(true);
    setAckNotice(null);

    try {
      const idempotencyKey = await buildRescueAckIdempotencyKey(token, outcome);
      const result = await client.submitRescueAck(
        token,
        {
          outcome,
          attestation: outcome === "ACK_OK" ? selectedAttestation : null,
        },
        { idempotencyKey },
      );
      setAckResult(result);
      setAckNotice(
        outcome === "ACK_HELP"
          ? language === "hi"
            ? "आपातकालीन मदद का अलर्ट भेजा गया है।"
            : "Emergency help request recorded."
          : language === "hi"
            ? "आपकी पुष्टि दर्ज हो गई है।"
            : "Confirmation recorded.",
      );
      await fetchCard();
    } catch (err) {
      if (
        err instanceof ApiError &&
        (err.status === 401 ||
          err.status === 410 ||
          err.code === "RESCUE_TOKEN_INVALID" ||
          err.code === "RESCUE_EXPIRED")
      ) {
        stoppedRef.current = true;
        setCard(null);
        setExpiredOrInvalid(true);
      } else if (
        err instanceof ApiError &&
        (err.status === 409 || err.code === "ACK_NOT_APPLICABLE")
      ) {
        setAckNotice(
          language === "hi"
            ? "यह कार्रवाई अभी लागू नहीं है। स्थिति ताज़ा की जा रही है।"
            : "This action is no longer applicable for the current cycle state. Refreshing status.",
        );
        await fetchCard();
      } else {
        setAckNotice(
          language === "hi"
            ? "प्रतिक्रिया भेजने में समस्या आई। कृपया फिर प्रयास करें या 112 पर कॉल करें।"
            : "Could not send response. Please try again or call 112.",
        );
      }
    } finally {
      setAckSubmitting(false);
    }
  };

  if (expiredOrInvalid) {
    return (
      <section aria-labelledby="rescue-expired-heading">
        <div className="bk-card bk-card--emergency">
          <h1 id="rescue-expired-heading" className="bk-page-title">
            {language === "hi" ? "बचाव कार्ड" : "Neighbour rescue card"}
          </h1>
          <p className="bk-page-subtitle">
            {getText("TXT_RESCUE_EXPIRED", language)}
          </p>
          <div className="bk-actions-row">
            <a href="tel:112" className="bk-btn-emergency">
              {getText("TXT_BTN_CALL_112", language)}
            </a>
            <Link to="/" className="bk-btn-secondary">
              {language === "hi" ? "ऐप खोलें" : "Open the app"}
            </Link>
          </div>
        </div>
      </section>
    );
  }

  if (loading && !card) {
    return (
      <section aria-labelledby="rescue-loading-heading">
        <div className="bk-card">
          <h1 id="rescue-loading-heading" className="bk-page-title">
            {language === "hi" ? "बचाव कार्ड लोड हो रहा है" : "Loading rescue card"}
          </h1>
          <p className="bk-page-subtitle">
            {language === "hi"
              ? "कृपया प्रतीक्षा करें। यदि किसी को तत्काल मदद की ज़रूरत है, तो 112 पर कॉल करें।"
              : "Please wait. If someone may need urgent help, call 112 now."}
          </p>
          <a href="tel:112" className="bk-btn-emergency">
            {getText("TXT_BTN_CALL_112", language)}
          </a>
        </div>
      </section>
    );
  }

  if (!card) {
    return (
      <section aria-labelledby="rescue-unavailable-heading">
        <div className="bk-card">
          <h1 id="rescue-unavailable-heading" className="bk-page-title">
            {language === "hi" ? "बचाव कार्ड" : "Neighbour rescue card"}
          </h1>
          {pollWarning && <p className="bk-page-subtitle">{pollWarning}</p>}
          <div className="bk-actions-row">
            <a href="tel:112" className="bk-btn-emergency">
              {getText("TXT_BTN_CALL_112", language)}
            </a>
            <Link to="/" className="bk-btn-secondary">
              {language === "hi" ? "ऐप खोलें" : "Open the app"}
            </Link>
          </div>
        </div>
      </section>
    );
  }

  const instructions =
    card.instructionTextIds.length > 0
      ? card.instructionTextIds
      : [...DEFAULT_INSTRUCTION_TEXT_IDS];

  const canAckOk = card.actions.includes("ACK_OK");
  const canAckHelp = card.actions.includes("ACK_HELP");

  return (
    <section aria-labelledby="rescue-heading">
      {card.demo && (
        <div className="bk-demo-banner" role="status">
          <strong>{getText("TXT_DEMO_PREFIX", language)}</strong>
        </div>
      )}

      <div className="bk-card bk-card--emergency">
        <h1 id="rescue-heading" className="bk-page-title">
          {card.ownerDisplayName}
        </h1>
        <p className="bk-page-subtitle">
          {language === "hi"
            ? "पड़ोसी / परिवार बचाव कार्ड — जांच की आवश्यकता है"
            : "Neighbour rescue card — check-in alert"}
        </p>

        {pollWarning && (
          <p className="bk-alert-note" role="status">
            {pollWarning}
          </p>
        )}

        <dl className="bk-kv-list">
          <div className="bk-kv-row">
            <dt>{language === "hi" ? "साइकिल स्थिति" : "Cycle status"}</dt>
            <dd>{card.cycleStatus}</dd>
          </div>
          <div className="bk-kv-row">
            <dt>{language === "hi" ? "चरण" : "Stage"}</dt>
            <dd>{card.stage}</dd>
          </div>
          <div className="bk-kv-row">
            <dt>{language === "hi" ? "घटना शुरू हुई" : "Incident opened"}</dt>
            <dd>{formatIstTimestamp(card.incidentOpenedAt)}</dd>
          </div>
          <div className="bk-kv-row">
            <dt>{language === "hi" ? "आख़िरी ठीक जांच" : "Last OK check-in"}</dt>
            <dd>{formatIstTimestamp(card.lastCheckInOkAt)}</dd>
          </div>
          <div className="bk-kv-row">
            <dt>{language === "hi" ? "जवाब देने वाले" : "Responded roles"}</dt>
            <dd>
              {card.respondedRoles.length > 0
                ? card.respondedRoles.join(", ")
                : language === "hi"
                  ? "अभी कोई नहीं"
                  : "None yet"}
            </dd>
          </div>
        </dl>

        <div className="bk-actions-row">
          <a href="tel:112" className="bk-btn-emergency">
            {getText("TXT_BTN_CALL_112", language)}
          </a>
          {card.ownerCallNumber && (
            <a
              href={`tel:${card.ownerCallNumber}`}
              className="bk-btn-secondary"
            >
              {language === "hi"
                ? `${card.ownerDisplayName} को कॉल करें (${card.ownerCallNumber})`
                : `Call ${card.ownerDisplayName} (${card.ownerCallNumber})`}
            </a>
          )}
        </div>
      </div>

      {card.room !== null && (
        <div className="bk-card" aria-labelledby="rescue-room-heading">
          <h2 id="rescue-room-heading" className="bk-section-title">
            {language === "hi" ? "कमरे का विवरण" : "Room details"}
          </h2>
          <dl className="bk-kv-list">
            <div className="bk-kv-row">
              <dt>{language === "hi" ? "कमरा" : "Room"}</dt>
              <dd>{card.room.roomName}</dd>
            </div>
            <div className="bk-kv-row">
              <dt>{language === "hi" ? "उपयोग" : "Room use"}</dt>
              <dd>{card.room.roomUse}</dd>
            </div>
            <div className="bk-kv-row">
              <dt>{language === "hi" ? "स्थान नोट" : "Location note"}</dt>
              <dd>{card.room.locationNote ?? "—"}</dd>
            </div>
            <div className="bk-kv-row">
              <dt>{language === "hi" ? "अंदर लोग" : "People inside"}</dt>
              <dd>
                {card.room.occupants !== null ? String(card.room.occupants) : "—"}
              </dd>
            </div>
            <div className="bk-kv-row">
              <dt>{language === "hi" ? "हीटिंग स्रोत" : "Heating sources"}</dt>
              <dd>
                {card.room.heatingSources.length > 0
                  ? card.room.heatingSources
                      .map((src) => HEATING_SOURCE_LABELS[src][language])
                      .join(", ")
                  : "—"}
              </dd>
            </div>
          </dl>
        </div>
      )}

      {card.address !== null && (
        <div className="bk-card" aria-labelledby="rescue-address-heading">
          <h2 id="rescue-address-heading" className="bk-section-title">
            {language === "hi" ? "पता" : "Address"}
          </h2>
          <p className="bk-address-line">{card.address.line}</p>
          {card.address.landmark && (
            <p className="bk-address-meta">
              {language === "hi" ? "निशानी: " : "Landmark: "}
              {card.address.landmark}
            </p>
          )}
          <p className="bk-address-meta">
            {language === "hi" ? "पिन कोड: " : "PIN code: "}
            {card.address.pinCode}
          </p>
          <a
            href={buildTextOnlyMapsHref(card.address)}
            className="bk-btn-secondary"
          >
            {language === "hi" ? "मैप में पता खोलें" : "Open address in maps"}
          </a>
        </div>
      )}

      <div className="bk-card" aria-labelledby="rescue-instructions-heading">
        <h2 id="rescue-instructions-heading" className="bk-section-title">
          {language === "hi" ? "बचाव निर्देश" : "Instructions"}
        </h2>
        <ol className="bk-emergency-list">
          {instructions.map((textId, index) => (
            <li
              key={textId}
              className="bk-emergency-step"
              data-text-id={textId}
            >
              <span className="bk-step-num" aria-hidden="true">
                {index + 1}
              </span>
              <p className="bk-step-text">{getText(textId, language)}</p>
            </li>
          ))}
        </ol>
      </div>

      {card.cycleStatus === "HELP_REQUESTED" && (
        <div className="bk-card" role="status">
          <p className="bk-step-text">
            {language === "hi"
              ? "मदद का अनुरोध किया जा चुका है। मामला समाप्त होने पर बंद करने के लिए ऐप में साइन इन करें।"
              : "Help has been requested. Sign in to the app to close the incident when it is over."}
          </p>
        </div>
      )}

      {(ackNotice || ackResult) && (
        <div className="bk-card" role="status">
          {ackNotice && <p className="bk-alert-note">{ackNotice}</p>}
          {ackResult && (
            <p className="bk-page-subtitle">
              {ackResult.cycleStatus} ({ackResult.effect})
            </p>
          )}
        </div>
      )}

      {(canAckOk || canAckHelp) && (
        <div className="bk-card" aria-labelledby="rescue-actions-heading">
          <h2 id="rescue-actions-heading" className="bk-section-title">
            {language === "hi" ? "स्थिति की पुष्टि करें" : "Confirm status"}
          </h2>

          {canAckOk && (
            <fieldset className="bk-fieldset">
              <legend className="bk-fieldset-legend">
                {language === "hi"
                  ? "आपने कैसे जांच की?"
                  : "How did you confirm?"}
              </legend>
              <label className="bk-radio-option">
                <input
                  type="radio"
                  name="rescue-attestation"
                  value="SPOKE_DIRECTLY"
                  checked={selectedAttestation === "SPOKE_DIRECTLY"}
                  onChange={() => setSelectedAttestation("SPOKE_DIRECTLY")}
                />
                <span>
                  {language === "hi" ? "सीधे बात हुई" : "Spoke directly"}
                </span>
              </label>
              <label className="bk-radio-option">
                <input
                  type="radio"
                  name="rescue-attestation"
                  value="CHECKED_IN_PERSON"
                  checked={selectedAttestation === "CHECKED_IN_PERSON"}
                  onChange={() => setSelectedAttestation("CHECKED_IN_PERSON")}
                />
                <span>
                  {language === "hi"
                    ? "खुद जाकर देखा"
                    : "Checked in person"}
                </span>
              </label>
              <button
                type="button"
                className="bk-btn-secondary"
                disabled={ackSubmitting || selectedAttestation === null}
                onClick={() => void handleSubmitAck("ACK_OK")}
              >
                {language === "hi"
                  ? "उन्होंने जवाब दिया और वे ठीक हैं"
                  : "They answered and are OK"}
              </button>
            </fieldset>
          )}

          {canAckHelp && (
            <div className="bk-actions-row">
              <button
                type="button"
                className="bk-btn-emergency"
                disabled={ackSubmitting}
                onClick={() => void handleSubmitAck("ACK_HELP")}
              >
                {language === "hi"
                  ? "आपातकालीन मदद चाहिए"
                  : "Need emergency help"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
