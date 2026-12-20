/** The signed-in room check and demo NightWatch screens, wired to the backend. */
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { VentTimelineChart } from "../components/VentTimelineChart";
import { getIdToken, signIn, signOut } from "../lib/auth";
import { prepareRoomPhoto } from "../lib/imagePrep";
import { apiClient } from "../lib/runtime";
import { MANDATORY_DISCLAIMER_IDS, getText } from "../lib/textlib";
import type {
  AnswerValue,
  CheckView,
  DeclaredSource,
  LanguageCode,
  RoomUse,
  WatchView,
} from "../types/api";
import { CheckPage } from "./CheckPage";

const PRESETS = [
  { id: "PRE_ANGITHI_ROOM", label: "Demo: bedroom with angithi" },
  { id: "PRE_GEYSER_BATHROOM", label: "Demo: bathroom with gas geyser" },
  { id: "PRE_ROOM_HEATER", label: "Demo: bedroom with gas room heater" },
];

const SOURCES: Array<[DeclaredSource, string]> = [
  ["CHARCOAL_ANGITHI", "Coal angithi"],
  ["WOOD_FIRE", "Wood fire"],
  ["KEROSENE_HEATER", "Kerosene heater"],
  ["GAS_HEATER", "Gas heater"],
  ["GAS_GEYSER", "Gas geyser"],
  ["GAS_STOVE", "Gas stove"],
  ["ELECTRIC_ROOM_HEATER", "Electric heater"],
  ["NONE", "None of these"],
];

const column = { display: "flex", flexDirection: "column", gap: "0.75rem" } as const;

function message(err: unknown): string {
  const code = (err as { code?: string })?.code;
  const text = err instanceof Error ? err.message : "Something went wrong.";
  return code && !text.includes(code) ? `${code}: ${text}` : text;
}

function SignedIn({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"loading" | "in" | "out">("loading");
  const [error, setError] = useState("");

  useEffect(() => {
    void getIdToken().then((token) => setState(token ? "in" : "out"));
  }, []);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setError("");
    try {
      await signIn(String(form.get("email")).trim(), String(form.get("password")));
      setState("in");
    } catch (err) {
      setError(message(err));
    }
  };

  if (state === "loading") return <p>Loading…</p>;
  if (state === "out") {
    return (
      <form className="bk-card" style={column} onSubmit={(e) => void submit(e)}>
        <h1 className="bk-page-title">Sign in</h1>
        <label>Email <input name="email" type="email" autoComplete="username" required /></label>
        <label>Password <input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p role="alert">{error}</p>}
        <button type="submit">Sign in</button>
        <Link to="/emergency">{getText("TXT_BTN_EMERGENCY", "en")}</Link>
      </form>
    );
  }
  return (
    <div style={column}>
      {children}
      <button type="button" onClick={() => { signOut(); setState("out"); }}>Sign out</button>
    </div>
  );
}

async function presetBlob(presetId: string): Promise<Blob> {
  const res = await fetch(`/demo/${presetId}.jpg`);
  if (!res.ok) throw new Error("Demo photo not found.");
  return new Blob([await res.arrayBuffer()], { type: "image/jpeg" });
}

function LiveCheck({ lang }: { lang: LanguageCode }) {
  const navigate = useNavigate();
  const [roomUse, setRoomUse] = useState<RoomUse>("SLEEPING");
  const [source, setSource] = useState<DeclaredSource>("CHARCOAL_ANGITHI");

  const submit = async (file: File) => {
    const { blob } = await prepareRoomPhoto(file); // also strips EXIF
    const created = await apiClient.createCheck({ roomUse, declaredSources: [source] });
    await apiClient.uploadPhotoToS3(created.upload, blob);
    const view = await apiClient.analyzeCheck(created.checkId);
    const issue = view.imageIssues[0];
    if (issue) return { retakeReason: `TXT_RETAKE_${issue}` as "TXT_RETAKE_TOO_DARK" };
    navigate(`/checks/${view.checkId}`);
  };

  return (
    <>
      <div className="bk-card" style={column}>
        <label>
          Room used for{" "}
          <select value={roomUse} onChange={(e) => setRoomUse(e.target.value as RoomUse)}>
            <option value="SLEEPING">Sleeping</option>
            <option value="BATHING">Bathing</option>
            <option value="OTHER">Other</option>
          </select>
        </label>
        <label>
          Heat source{" "}
          <select value={source} onChange={(e) => setSource(e.target.value as DeclaredSource)}>
            {SOURCES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
      </div>
      <CheckPage lang={lang} onSubmitPhoto={submit} />
    </>
  );
}

function ResultView({ view, lang, onView }: { view: CheckView; lang: LanguageCode; onView: (v: CheckView) => void }) {
  const [picked, setPicked] = useState<Record<string, AnswerValue>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const a = view.assessment;

  if (view.status === "FAILED" || !a) {
    return (
      <div className="bk-card" style={column} role="alert">
        <strong>{getText("TXT_LEVEL_INCONCLUSIVE", lang)}</strong>
        <span>{view.failureReason}</span>
        <Link to="/check">Try another photo</Link>
        <Link to="/emergency">{getText("TXT_BTN_EMERGENCY", lang)}</Link>
      </div>
    );
  }

  const key = (q: { questionId: string; sourceRef: string | null }) => `${q.questionId}:${q.sourceRef}`;
  const answer = async () => {
    setBusy(true);
    setError("");
    try {
      onView(await apiClient.submitAnswers(view.checkId, {
        answers: a.questions.map((q) => ({ questionId: q.questionId, sourceRef: q.sourceRef, answer: picked[key(q)] as AnswerValue })),
      }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };
  const critical = a.coLevel === "CRITICAL";

  return (
    <section className="bk-card" style={column}>
      <div
        role="status"
        style={{ padding: "0.9rem", borderRadius: "0.5rem", fontWeight: 700, border: "2px solid",
          color: critical ? "#991b1b" : "#92400e", background: critical ? "#fef2f2" : "#fffbeb" }}
      >
        {getText(`TXT_LEVEL_${a.coLevel}`, lang)}
        {a.fireLevel !== "NONE_OBSERVED" && <div>{getText(`TXT_FIRE_${a.fireLevel}`, lang)}</div>}
      </div>

      {a.questions.length > 0 && (
        <div style={column}>
          {a.questions.map((q) => (
            <fieldset key={key(q)}>
              <legend>{getText(q.textId, lang)}</legend>
              {q.options.map((option) => (
                <label key={option} style={{ marginRight: "1rem" }}>
                  <input type="radio" name={key(q)} checked={picked[key(q)] === option}
                    onChange={() => setPicked((p) => ({ ...p, [key(q)]: option }))} />{" "}
                  {getText(`TXT_ANSWER_${option}`, lang)}
                </label>
              ))}
            </fieldset>
          ))}
          <button type="button" disabled={busy || a.questions.some((q) => !picked[key(q)])} onClick={() => void answer()}>
            Update result
          </button>
          {error && <p role="alert">{error}</p>}
        </div>
      )}

      <ul>{a.actionIds.map((id) => <li key={id}>{getText(id, lang)}</li>)}</ul>
      {view.timeline && <VentTimelineChart timeline={view.timeline} language={lang} coLevel={a.coLevel} />}
      <Link to="/emergency">{getText("TXT_BTN_EMERGENCY", lang)}</Link>
      <ul style={{ fontSize: "0.85rem" }}>
        {MANDATORY_DISCLAIMER_IDS.map((id) => <li key={id}>{getText(id, lang)}</li>)}
      </ul>
    </section>
  );
}

function LiveResult({ lang }: { lang: LanguageCode }) {
  const { checkId = "" } = useParams<{ checkId: string }>();
  const [view, setView] = useState<CheckView | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setView(null);
    apiClient.getCheck(checkId).then(setView, (err) => setError(message(err)));
  }, [checkId]);

  if (error) return <p role="alert">{error}</p>;
  return view ? <ResultView view={view} lang={lang} onView={setView} /> : <p>Loading…</p>;
}

function LiveDemo({ lang }: { lang: LanguageCode }) {
  const [sessionId, setSessionId] = useState("");
  const [view, setView] = useState<CheckView | null>(null);
  const [watch, setWatch] = useState<WatchView | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const run = useCallback(async (label: string, task: () => Promise<void>) => {
    setBusy(label);
    setError("");
    try {
      await task();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy("");
    }
  }, []);

  const watchId = watch?.watchId;
  useEffect(() => {
    if (!watchId) return;
    const timer = setInterval(() => {
      apiClient.getWatch(watchId).then(
        (res) => { if ("watchId" in res) setWatch(res as WatchView); },
        () => undefined,
      );
    }, 2000);
    return () => clearInterval(timer);
  }, [watchId]);

  const start = (presetId: string) => run("Checking the demo photo…", async () => {
    setView(null);
    setWatch(null);
    await apiClient.resetDemo();
    const session = await apiClient.createDemoSession({ presetId });
    await apiClient.uploadPhotoToS3(session.upload, await presetBlob(presetId));
    setSessionId(session.sessionId);
    setView(await apiClient.analyzeCheck(session.checkId));
  });

  return (
    <>
      <section className="bk-card" style={column}>
        <h1 className="bk-page-title">{getText("TXT_NAV_DEMO", lang)}</h1>
        <p>{getText("TXT_DEMO_PREFIX", lang)} alerts go only to test contacts.</p>
        {PRESETS.map((p) => (
          <button key={p.id} type="button" disabled={!!busy} onClick={() => void start(p.id)}>{p.label}</button>
        ))}
        {busy && <p role="status">{busy}</p>}
        {error && <p role="alert">{error}</p>}
      </section>

      {view && <ResultView view={view} lang={lang} onView={setView} />}

      {view?.assessment && (
        <section className="bk-card" style={column}>
          <h2>{getText("TXT_NAV_WATCH", lang)}</h2>
          {view.assessment.coLevel === "CRITICAL" && <strong>{getText("TXT_WATCH_IS_NOT_A_FIX", lang)}</strong>}
          {!watch && (
            <button type="button" disabled={!!busy}
              onClick={() => void run("Starting NightWatch…", async () => setWatch(await apiClient.startDemoWatch(sessionId)))}>
              Start demo NightWatch
            </button>
          )}
          {watch && (
            <>
              <p role="status">
                Status: <strong>{watch.status}</strong> · Stage: <strong>{watch.stage}</strong>
                {watch.currentCycle && <> · Check-in: <strong>{watch.currentCycle.status}</strong></>}
              </p>
              <button type="button" disabled={!!busy || watch.stage !== "IDLE"}
                onClick={() => void run("Fast-forwarding…", async () => {
                  await apiClient.fastForwardDemo(sessionId, { target: watch.mode === "SHOWER" ? "NEXT_CHECK" : "02:00" });
                })}>
                {watch.mode === "SHOWER" ? "Fast-forward to end of shower" : "Fast-forward to 2:00 AM"}
              </button>
              <button type="button" disabled={!!busy}
                onClick={() => void run("Resetting…", async () => {
                  await apiClient.resetDemo();
                  setWatch(null);
                  setView(null);
                })}>
                Reset demo
              </button>
            </>
          )}
        </section>
      )}
    </>
  );
}

export const LiveCheckPage = ({ lang }: { lang: LanguageCode }) => <SignedIn><LiveCheck lang={lang} /></SignedIn>;
export const LiveResultPage = ({ lang }: { lang: LanguageCode }) => <SignedIn><LiveResult lang={lang} /></SignedIn>;
export const LiveDemoPage = ({ lang }: { lang: LanguageCode }) => <SignedIn><LiveDemo lang={lang} /></SignedIn>;
