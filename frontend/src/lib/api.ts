import type {
  AcceptInviteResponse,
  ActiveWatchResponse,
  AckResult,
  AlertChannelsResponse,
  CheckView,
  CloseIncidentRequest,
  CloseIncidentResponse,
  CreateAfterFixCheckRequest,
  CreateAfterFixCheckResponse,
  CreateCheckRequest,
  CreateCheckResponse,
  CreateDemoSessionRequest,
  CreateDemoSessionResponse,
  CreateInviteRequest,
  CreateInviteResponse,
  CreateWatchRequest,
  DeleteAccountResponse,
  DemoPresetsResponse,
  DemoResetResponse,
  ErrorCode,
  ErrorDetail,
  ErrorResponse,
  FastForwardDemoRequest,
  FastForwardDemoResponse,
  IncidentView,
  InvitePreviewResponse,
  ListChecksResponse,
  ListContactsResponse,
  ListRoomsResponse,
  ListWatchingResponse,
  ManualCheckRequest,
  PresignedUpload,
  PublicConfigResponse,
  PushReceiptRequest,
  PutRoomRequest,
  RegisterPushSubscriptionRequest,
  RegisterPushSubscriptionResponse,
  RescueAckRequest,
  RescueCardView,
  RoomView,
  SetTestContactRequest,
  SetTestContactResponse,
  SubmitAckRequest,
  SubmitAnswersRequest,
  Timeline,
  TimelineQueryParams,
  UpdateAlertChannelsRequest,
  UpdateProfileRequest,
  UserProfileView,
  WatchView,
} from "../types/api";

const IDEMPOTENCY_KEY_RE = /^[A-Za-z0-9:_-]{8,64}$/;
const RETRY_BASE_DELAYS_MS = [500, 1000, 2000] as const;
const RETRYABLE_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);

export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode;
  readonly messageId: string;
  readonly requestId: string;
  readonly details?: ErrorDetail[];
  readonly retryAfterSec?: number;

  constructor(params: {
    status: number;
    code: ErrorCode;
    messageId: string;
    requestId: string;
    details?: ErrorDetail[];
    retryAfterSec?: number;
    message?: string;
  }) {
    super(params.message ?? `${params.code} (${params.status})`);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.messageId = params.messageId;
    this.requestId = params.requestId;
    this.details = params.details;
    this.retryAfterSec = params.retryAfterSec;
  }
}

export interface ConditionalResult<T> {
  status: 200 | 304;
  notModified: boolean;
  etag: string | null;
  data: T | null;
}

export interface RequestOptions {
  idempotencyKey?: string;
  ifNoneMatch?: string;
  signal?: AbortSignal;
}

export interface ApiClientConfig {
  baseUrl?: string;
  getIdToken?: () => Promise<string | null> | string | null;
  fetchFn?: typeof fetch;
  sleepFn?: (ms: number) => Promise<void>;
}

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

export function generateIdempotencyKey(prefix = "bk"): string {
  const safePrefix = prefix.replace(/[^A-Za-z0-9:_-]/g, "").slice(0, 16) || "bk";
  const rawUuid =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID().replace(/-/g, "")
      : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 14)}`;
  const key = `${safePrefix}_${rawUuid}`.slice(0, 64);
  if (!IDEMPOTENCY_KEY_RE.test(key)) {
    throw new Error(`Generated invalid Idempotency-Key: ${key}`);
  }
  return key;
}

export function assertValidIdempotencyKey(key: string): string {
  if (!IDEMPOTENCY_KEY_RE.test(key)) {
    throw new Error(
      "Idempotency-Key must be 8 to 64 characters matching [A-Za-z0-9:_-].",
    );
  }
  return key;
}

function parseRetryAfterMs(headerValue: string | null): number | null {
  if (!headerValue) {
    return null;
  }
  const seconds = Number(headerValue);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.min(seconds * 1000, 10_000);
  }
  const targetMs = Date.parse(headerValue);
  if (Number.isFinite(targetMs)) {
    return Math.max(0, Math.min(targetMs - Date.now(), 10_000));
  }
  return null;
}

function computeJitteredBackoffMs(
  retryIndex: number,
  retryAfterHeader: string | null,
): number {
  const retryAfterMs = parseRetryAfterMs(retryAfterHeader);
  if (retryAfterMs !== null) {
    // Add small positive jitter (up to +250ms) to avoid thundering herd.
    return retryAfterMs + Math.floor(Math.random() * 250);
  }
  const baseMs =
    RETRY_BASE_DELAYS_MS[retryIndex] ??
    RETRY_BASE_DELAYS_MS[RETRY_BASE_DELAYS_MS.length - 1] ??
    2000;
  // Equal jitter in [0.5 * baseMs, 1.0 * baseMs] around 0.5s, 1s, 2s schedule.
  return Math.round(baseMs * (0.5 + Math.random() * 0.5));
}

function isErrorResponsePayload(value: unknown): value is ErrorResponse {
  if (!value || typeof value !== "object") {
    return false;
  }
  const record = value as Record<string, unknown>;
  if (!record.error || typeof record.error !== "object") {
    return false;
  }
  const err = record.error as Record<string, unknown>;
  return (
    typeof err.code === "string" &&
    typeof err.messageId === "string" &&
    typeof err.requestId === "string"
  );
}

async function parseError(response: Response): Promise<ApiError> {
  const retryAfterRaw = response.headers.get("Retry-After");
  const retryAfterParsed = retryAfterRaw ? Number(retryAfterRaw) : NaN;
  const retryAfterSec = Number.isFinite(retryAfterParsed)
    ? retryAfterParsed
    : undefined;

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (isErrorResponsePayload(body)) {
    return new ApiError({
      status: response.status,
      code: body.error.code,
      messageId: body.error.messageId,
      requestId: body.error.requestId,
      details: body.error.details,
      retryAfterSec,
    });
  }

  const fallbackCode: ErrorCode =
    response.status === 401
      ? "AUTH_REQUIRED"
      : response.status === 403
        ? "FORBIDDEN"
        : response.status === 404
          ? "NOT_FOUND"
          : response.status === 429
            ? "RATE_LIMITED"
            : response.status === 503
              ? "DEPENDENCY_UNAVAILABLE"
              : "INTERNAL_ERROR";

  return new ApiError({
    status: response.status,
    code: fallbackCode,
    messageId: `TXT_ERR_${fallbackCode}`,
    requestId: response.headers.get("x-amzn-requestid") ?? "unknown",
    retryAfterSec,
  });
}

type AuthMode =
  | { kind: "bearer" }
  | { kind: "optional_bearer" }
  | { kind: "rescue"; token: string }
  | { kind: "none" };

interface InternalRequestInit {
  method: "GET" | "POST" | "PUT" | "DELETE";
  path: string;
  auth: AuthMode;
  body?: unknown;
  idempotencyRequired?: boolean;
  idempotent?: boolean;
  options?: RequestOptions;
}

export class BandKamraApiClient {
  private readonly baseUrl: string;
  private readonly getIdToken?: () => Promise<string | null> | string | null;
  private readonly fetchFn: typeof fetch;
  private readonly sleepFn: (ms: number) => Promise<void>;

  constructor(config: ApiClientConfig = {}) {
    const envBase =
      typeof import.meta !== "undefined" && import.meta.env
        ? import.meta.env.VITE_API_BASE_URL
        : "";
    this.baseUrl = (config.baseUrl ?? envBase ?? "").replace(/\/+$/, "");
    this.getIdToken = config.getIdToken;
    this.fetchFn = config.fetchFn ?? ((...args) => fetch(...args));
    this.sleepFn = config.sleepFn ?? defaultSleep;
  }

  private async resolveAuthHeader(auth: AuthMode): Promise<string | null> {
    if (auth.kind === "none") {
      return null;
    }
    if (auth.kind === "rescue") {
      if (!auth.token) {
        throw new ApiError({
          status: 401,
          code: "RESCUE_TOKEN_INVALID",
          messageId: "TXT_ERR_RESCUE_TOKEN_INVALID",
          requestId: "client",
        });
      }
      return `Rescue ${auth.token}`;
    }
    const token = this.getIdToken ? await this.getIdToken() : null;
    if (!token) {
      if (auth.kind === "bearer") {
        throw new ApiError({
          status: 401,
          code: "AUTH_REQUIRED",
          messageId: "TXT_ERR_AUTH_REQUIRED",
          requestId: "client",
        });
      }
      return null;
    }
    return `Bearer ${token}`;
  }

  private async executeRaw(init: InternalRequestInit): Promise<Response> {
    const headers = new Headers();
    const authHeader = await this.resolveAuthHeader(init.auth);
    if (authHeader) {
      headers.set("Authorization", authHeader);
    }

    if (init.options?.ifNoneMatch) {
      headers.set("If-None-Match", init.options.ifNoneMatch);
    }

    let idempotencyKey = init.options?.idempotencyKey;
    if (init.idempotencyRequired) {
      idempotencyKey = assertValidIdempotencyKey(
        idempotencyKey ?? generateIdempotencyKey(),
      );
      headers.set("Idempotency-Key", idempotencyKey);
    } else if (idempotencyKey) {
      headers.set("Idempotency-Key", assertValidIdempotencyKey(idempotencyKey));
    }

    let serializedBody: string | undefined;
    if (init.body !== undefined) {
      headers.set("Content-Type", "application/json; charset=utf-8");
      serializedBody = JSON.stringify(init.body);
    }

    const canRetry =
      init.method === "GET" ||
      init.method === "PUT" ||
      init.method === "DELETE" ||
      Boolean(init.idempotent) ||
      Boolean(idempotencyKey);

    const maxRetries = canRetry ? RETRY_BASE_DELAYS_MS.length : 0;
    const url = `${this.baseUrl}${init.path}`;

    for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
      let response: Response;
      try {
        response = await this.fetchFn(url, {
          method: init.method,
          headers,
          body: serializedBody,
          signal: init.options?.signal,
        });
      } catch (err) {
        if (init.options?.signal?.aborted || attempt >= maxRetries) {
          throw err;
        }
        await this.sleepFn(computeJitteredBackoffMs(attempt, null));
        continue;
      }

      if (
        RETRYABLE_STATUS_CODES.has(response.status) &&
        attempt < maxRetries &&
        !init.options?.signal?.aborted
      ) {
        await this.sleepFn(
          computeJitteredBackoffMs(attempt, response.headers.get("Retry-After")),
        );
        continue;
      }

      return response;
    }

    throw new Error("Exhausted API retry attempts unexpectedly.");
  }

  private async requestJson<T>(init: InternalRequestInit): Promise<T> {
    const response = await this.executeRaw(init);
    if (!response.ok) {
      throw await parseError(response);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  private async requestConditional<T>(
    init: InternalRequestInit,
  ): Promise<ConditionalResult<T>> {
    const response = await this.executeRaw(init);
    const etag = response.headers.get("ETag") ?? init.options?.ifNoneMatch ?? null;

    if (response.status === 304) {
      return {
        status: 304,
        notModified: true,
        etag,
        data: null,
      };
    }

    if (!response.ok) {
      throw await parseError(response);
    }

    const data = (await response.json()) as T;
    return {
      status: 200,
      notModified: false,
      etag,
      data,
    };
  }

  /* ------------------------------------------------------------------------ */
  /* 14.4 Room checks & Room profiles                                         */
  /* ------------------------------------------------------------------------ */

  createCheck(
    body: CreateCheckRequest,
    options?: RequestOptions,
  ): Promise<CreateCheckResponse> {
    return this.requestJson({
      method: "POST",
      path: "/v1/checks",
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  analyzeCheck(checkId: string, options?: RequestOptions): Promise<CheckView> {
    return this.requestJson({
      method: "POST",
      path: `/v1/checks/${encodeURIComponent(checkId)}/analyze`,
      auth: { kind: "bearer" },
      body: {},
      idempotent: true,
      options,
    });
  }

  submitAnswers(
    checkId: string,
    body: SubmitAnswersRequest,
    options?: RequestOptions,
  ): Promise<CheckView> {
    return this.requestJson({
      method: "POST",
      path: `/v1/checks/${encodeURIComponent(checkId)}/answers`,
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  createAfterFixCheck(
    checkId: string,
    body: CreateAfterFixCheckRequest,
    options?: RequestOptions,
  ): Promise<CreateAfterFixCheckResponse> {
    return this.requestJson({
      method: "POST",
      path: `/v1/checks/${encodeURIComponent(checkId)}/after-fix`,
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  getTimeline(
    checkId: string,
    query: TimelineQueryParams = {},
    options?: RequestOptions,
  ): Promise<Timeline> {
    const search = new URLSearchParams();
    if (query.sizeClass !== undefined) search.set("sizeClass", query.sizeClass);
    if (query.lengthM !== undefined) search.set("lengthM", String(query.lengthM));
    if (query.widthM !== undefined) search.set("widthM", String(query.widthM));
    if (query.heightM !== undefined) search.set("heightM", String(query.heightM));
    if (query.startLocal !== undefined) search.set("startLocal", query.startLocal);
    const qs = search.toString();
    return this.requestJson({
      method: "GET",
      path: `/v1/checks/${encodeURIComponent(checkId)}/timeline${qs ? `?${qs}` : ""}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  createManualCheck(
    body: ManualCheckRequest,
    options?: RequestOptions,
  ): Promise<CheckView> {
    return this.requestJson({
      method: "POST",
      path: "/v1/checks/manual",
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  getCheck(checkId: string, options?: RequestOptions): Promise<CheckView> {
    return this.requestJson({
      method: "GET",
      path: `/v1/checks/${encodeURIComponent(checkId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  listChecks(
    params: { limit?: number; cursor?: string } = {},
    options?: RequestOptions,
  ): Promise<ListChecksResponse> {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.cursor !== undefined) search.set("cursor", params.cursor);
    const qs = search.toString();
    return this.requestJson({
      method: "GET",
      path: `/v1/checks${qs ? `?${qs}` : ""}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  deleteCheck(checkId: string, options?: RequestOptions): Promise<void> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/checks/${encodeURIComponent(checkId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  listRooms(options?: RequestOptions): Promise<ListRoomsResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/rooms",
      auth: { kind: "bearer" },
      options,
    });
  }

  putRoom(
    roomId: string,
    body: PutRoomRequest,
    options?: RequestOptions,
  ): Promise<RoomView> {
    return this.requestJson({
      method: "PUT",
      path: `/v1/rooms/${encodeURIComponent(roomId)}`,
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  deleteRoom(roomId: string, options?: RequestOptions): Promise<void> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/rooms/${encodeURIComponent(roomId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  /* ------------------------------------------------------------------------ */
  /* 14.5 Watches                                                             */
  /* ------------------------------------------------------------------------ */

  createWatch(
    body: CreateWatchRequest,
    options?: RequestOptions,
  ): Promise<WatchView> {
    return this.requestJson({
      method: "POST",
      path: "/v1/watches",
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  getActiveWatch(options?: RequestOptions): Promise<ActiveWatchResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/watches/active",
      auth: { kind: "bearer" },
      options,
    });
  }

  getWatch(watchId: string, options?: RequestOptions): Promise<WatchView> {
    return this.requestJson({
      method: "GET",
      path: `/v1/watches/${encodeURIComponent(watchId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  cancelWatch(watchId: string, options?: RequestOptions): Promise<WatchView> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/watches/${encodeURIComponent(watchId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  requestHelp(watchId: string, options?: RequestOptions): Promise<AckResult> {
    return this.requestJson({
      method: "POST",
      path: `/v1/watches/${encodeURIComponent(watchId)}/help`,
      auth: { kind: "bearer" },
      body: {},
      idempotencyRequired: true,
      options,
    });
  }

  getIncident(watchId: string, options?: RequestOptions): Promise<IncidentView> {
    return this.requestJson({
      method: "GET",
      path: `/v1/watches/${encodeURIComponent(watchId)}/incident`,
      auth: { kind: "bearer" },
      options,
    });
  }

  closeIncident(
    watchId: string,
    body: CloseIncidentRequest,
    options?: RequestOptions,
  ): Promise<CloseIncidentResponse> {
    return this.requestJson({
      method: "POST",
      path: `/v1/watches/${encodeURIComponent(watchId)}/incident/close`,
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  /* ------------------------------------------------------------------------ */
  /* 14.6 Acknowledgements                                                    */
  /* ------------------------------------------------------------------------ */

  submitAck(
    body: SubmitAckRequest,
    options?: RequestOptions,
  ): Promise<AckResult> {
    const defaultKey = `${body.pingId}:${body.outcome}`;
    return this.requestJson({
      method: "POST",
      path: "/v1/acks",
      auth: body.ackSecret ? { kind: "optional_bearer" } : { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options: {
        ...options,
        idempotencyKey: options?.idempotencyKey ?? defaultKey,
      },
    });
  }

  /* ------------------------------------------------------------------------ */
  /* 14.7 Account, contacts, push & public config                             */
  /* ------------------------------------------------------------------------ */

  getMe(options?: RequestOptions): Promise<UserProfileView> {
    return this.requestJson({
      method: "GET",
      path: "/v1/me",
      auth: { kind: "bearer" },
      options,
    });
  }

  updateMe(
    body: UpdateProfileRequest,
    options?: RequestOptions,
  ): Promise<UserProfileView> {
    return this.requestJson({
      method: "PUT",
      path: "/v1/me",
      auth: { kind: "bearer" },
      body,
      options,
    });
  }

  deleteMe(options?: RequestOptions): Promise<DeleteAccountResponse> {
    return this.requestJson({
      method: "DELETE",
      path: "/v1/me",
      auth: { kind: "bearer" },
      options,
    });
  }

  updateAlertChannels(
    body: UpdateAlertChannelsRequest,
    options?: RequestOptions,
  ): Promise<AlertChannelsResponse> {
    return this.requestJson({
      method: "PUT",
      path: "/v1/me/alert-channels",
      auth: { kind: "bearer" },
      body,
      options,
    });
  }

  createInvite(
    body: CreateInviteRequest,
    options?: RequestOptions,
  ): Promise<CreateInviteResponse> {
    return this.requestJson({
      method: "POST",
      path: "/v1/invites",
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  getInvite(
    code: string,
    options?: RequestOptions,
  ): Promise<InvitePreviewResponse> {
    return this.requestJson({
      method: "GET",
      path: `/v1/invites/${encodeURIComponent(code)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  acceptInvite(
    code: string,
    options?: RequestOptions,
  ): Promise<AcceptInviteResponse> {
    return this.requestJson({
      method: "POST",
      path: `/v1/invites/${encodeURIComponent(code)}/accept`,
      auth: { kind: "bearer" },
      body: {},
      idempotencyRequired: true,
      options,
    });
  }

  listContacts(options?: RequestOptions): Promise<ListContactsResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/contacts",
      auth: { kind: "bearer" },
      options,
    });
  }

  deleteContact(contactSub: string, options?: RequestOptions): Promise<void> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/contacts/${encodeURIComponent(contactSub)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  setTestContact(
    contactSub: string,
    body: SetTestContactRequest,
    options?: RequestOptions,
  ): Promise<SetTestContactResponse> {
    return this.requestJson({
      method: "PUT",
      path: `/v1/contacts/${encodeURIComponent(contactSub)}/test`,
      auth: { kind: "bearer" },
      body,
      options,
    });
  }

  listWatching(options?: RequestOptions): Promise<ListWatchingResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/watching",
      auth: { kind: "bearer" },
      options,
    });
  }

  stopWatching(ownerSub: string, options?: RequestOptions): Promise<void> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/watching/${encodeURIComponent(ownerSub)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  registerPushSubscription(
    body: RegisterPushSubscriptionRequest,
    options?: RequestOptions,
  ): Promise<RegisterPushSubscriptionResponse> {
    return this.requestJson({
      method: "POST",
      path: "/v1/push/subscriptions",
      auth: { kind: "bearer" },
      body,
      options,
    });
  }

  deletePushSubscription(subId: string, options?: RequestOptions): Promise<void> {
    return this.requestJson({
      method: "DELETE",
      path: `/v1/push/subscriptions/${encodeURIComponent(subId)}`,
      auth: { kind: "bearer" },
      options,
    });
  }

  sendPushReceipt(
    body: PushReceiptRequest,
    options?: RequestOptions,
  ): Promise<void> {
    return this.requestJson({
      method: "POST",
      path: "/v1/push/receipts",
      auth: { kind: "none" },
      body,
      options,
    });
  }

  getPublicConfig(options?: RequestOptions): Promise<PublicConfigResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/config/public",
      auth: { kind: "none" },
      options,
    });
  }

  /* ------------------------------------------------------------------------ */
  /* 14.8 Neighbour Rescue Card (Authorization: Rescue <token>)               */
  /* ------------------------------------------------------------------------ */

  getRescueCard(
    rescueToken: string,
    options?: RequestOptions,
  ): Promise<ConditionalResult<RescueCardView>> {
    return this.requestConditional<RescueCardView>({
      method: "GET",
      path: "/v1/rescue",
      auth: { kind: "rescue", token: rescueToken },
      options,
    });
  }

  submitRescueAck(
    rescueToken: string,
    body: RescueAckRequest,
    options?: RequestOptions,
  ): Promise<AckResult> {
    return this.requestJson({
      method: "POST",
      path: "/v1/rescue/acks",
      auth: { kind: "rescue", token: rescueToken },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  /* ------------------------------------------------------------------------ */
  /* 14.9 Demo Mode                                                           */
  /* ------------------------------------------------------------------------ */

  listDemoPresets(options?: RequestOptions): Promise<DemoPresetsResponse> {
    return this.requestJson({
      method: "GET",
      path: "/v1/demo/presets",
      auth: { kind: "bearer" },
      options,
    });
  }

  createDemoSession(
    body: CreateDemoSessionRequest,
    options?: RequestOptions,
  ): Promise<CreateDemoSessionResponse> {
    return this.requestJson({
      method: "POST",
      path: "/v1/demo/sessions",
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  startDemoWatch(
    sessionId: string,
    options?: RequestOptions,
  ): Promise<WatchView> {
    return this.requestJson({
      method: "POST",
      path: `/v1/demo/sessions/${encodeURIComponent(sessionId)}/watch`,
      auth: { kind: "bearer" },
      body: {},
      idempotencyRequired: true,
      options,
    });
  }

  fastForwardDemo(
    sessionId: string,
    body: FastForwardDemoRequest,
    options?: RequestOptions,
  ): Promise<FastForwardDemoResponse> {
    return this.requestJson({
      method: "POST",
      path: `/v1/demo/sessions/${encodeURIComponent(sessionId)}/fast-forward`,
      auth: { kind: "bearer" },
      body,
      idempotencyRequired: true,
      options,
    });
  }

  resetDemo(options?: RequestOptions): Promise<DemoResetResponse> {
    return this.requestJson({
      method: "POST",
      path: "/v1/demo/reset",
      auth: { kind: "bearer" },
      body: {},
      idempotencyRequired: true,
      options,
    });
  }

  /* ------------------------------------------------------------------------ */
  /* S3 Presigned POST Photo Upload (Section 7.5 & 14.4)                      */
  /* ------------------------------------------------------------------------ */

  async uploadPhotoToS3(upload: PresignedUpload, photoBlob: Blob): Promise<void> {
    if (photoBlob.size < 1024 || photoBlob.size > upload.maxBytes) {
      throw new Error(
        `Photo size (${photoBlob.size} bytes) must be between 1024 and ${upload.maxBytes} bytes.`,
      );
    }
    const formData = new FormData();
    for (const [key, value] of Object.entries(upload.fields)) {
      formData.append(key, value);
    }
    formData.append("file", photoBlob, "room.jpg");

    const response = await this.fetchFn(upload.url, {
      method: "POST",
      body: formData,
    });
    if (!response.ok) {
      throw new Error(`Photo upload failed with HTTP ${response.status}.`);
    }
  }
}

export function createApiClient(config?: ApiClientConfig): BandKamraApiClient {
  return new BandKamraApiClient(config);
}
