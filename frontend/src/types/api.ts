/**
 * Band Kamra Architecture Blueprint v3.1 — Normative API & Domain Contracts.
 * Sections 10.10, 10.11, 11.7.5, 14.2–14.9.
 */

export type LanguageCode = "hi" | "en";

export type ErrorCode =
  | "AUTH_REQUIRED"
  | "ACK_SECRET_INVALID"
  | "FORBIDDEN"
  | "DEMO_NOT_PERMITTED"
  | "RESCUE_TOKEN_INVALID"
  | "NOT_FOUND"
  | "VALIDATION_FAILED"
  | "IDEMPOTENCY_KEY_REQUIRED"
  | "CANNOT_INVITE_SELF"
  | "PUSH_ENDPOINT_NOT_ALLOWED"
  | "IDEMPOTENCY_KEY_REUSED"
  | "ANSWER_NOT_EXPECTED"
  | "CHECK_STATE_CONFLICT"
  | "PHOTO_NOT_UPLOADED"
  | "WATCH_ALREADY_ACTIVE"
  | "CONTACT_REQUIRED"
  | "WATCH_NOT_ACTIVE"
  | "WATCH_CANCEL_BLOCKED"
  | "INCIDENT_NOT_OPEN"
  | "ACK_NOT_APPLICABLE"
  | "INVITE_ALREADY_USED"
  | "PARENT_CHECK_INVALID"
  | "ROOM_LIMIT_REACHED"
  | "EMAIL_NOT_VERIFIED"
  | "SMS_NOT_AVAILABLE"
  | "TEST_CONTACT_NOT_ELIGIBLE"
  | "DEMO_NOT_IDLE"
  | "DEMO_TARGET_IN_PAST"
  | "RESCUE_EXPIRED"
  | "CONTACT_LIMIT_REACHED"
  | "ACK_EXPIRED"
  | "INVITE_EXPIRED"
  | "RATE_LIMITED"
  | "CHECK_QUOTA_EXCEEDED"
  | "INTERNAL_ERROR"
  | "DEPENDENCY_UNAVAILABLE";

export interface ErrorDetail {
  field?: string;
  reason?: string;
}

export interface ErrorResponse {
  error: {
    code: ErrorCode;
    messageId: string;
    requestId: string;
    details?: ErrorDetail[];
  };
}

export type RoomUse = "SLEEPING" | "BATHING" | "OTHER";

export type DeclaredSource =
  | "CHARCOAL_ANGITHI"
  | "WOOD_FIRE"
  | "KEROSENE_HEATER"
  | "GAS_HEATER"
  | "GAS_GEYSER"
  | "GAS_STOVE"
  | "ELECTRIC_ROOM_HEATER"
  | "NONE";

export type SizeClass = "SMALL" | "MEDIUM" | "LARGE";

export interface RoomDimensions {
  lengthM: number;
  widthM: number;
  heightM?: number;
}

export interface RoomProfile {
  roomName: string;
  roomUse: RoomUse;
  sizeClass: SizeClass | null;
  dimensions: RoomDimensions | null;
  occupants: number | null;
  heatingSources: DeclaredSource[];
  plannedStartLocal: string | null; // "HH:MM" Asia/Kolkata
  primaryBuddySub: string | null;
  locationNote: string | null; // 0..80 chars
}

export interface RoomView extends RoomProfile {
  roomId: string;
  derivedSizeClass: SizeClass;
  volumeM3: number | null;
  updatedAt: string;
  version: number;
}

export type CoLevel =
  | "CRITICAL"
  | "HIGH"
  | "MODERATE"
  | "LOWER_OBSERVED"
  | "INCONCLUSIVE";

export type FireLevel = "HIGH" | "ADVISORY" | "NONE_OBSERVED";

export type EvidenceStatus =
  | "VISUAL_DETECTED"
  | "VISUAL_POSSIBLE"
  | "VISUAL_LOW"
  | "USER_DECLARED"
  | "USER_CONFIRMED"
  | "USER_DENIED"
  | "UNKNOWN"
  | "NO_VISIBLE_EVIDENCE"
  | "CARRIED_FORWARD"
  | "USER_REMOVED";

export type CheckStatus =
  | "CREATED"
  | "ANALYZING"
  | "NEEDS_CLARIFICATION"
  | "COMPLETE"
  | "FAILED";

export type FailureReason =
  | "PHOTO_INVALID"
  | "PHOTO_REJECTED_BY_MODEL"
  | "MODEL_UNAVAILABLE"
  | "VISION_OUTPUT_INVALID"
  | "ANALYSIS_TIMEOUT";

export type AnswerValue = "YES" | "NO" | "UNSURE";

export type FactDomain = "CO" | "FIRE" | "ROOM";
export type FactLocation = "INSIDE" | "OUTSIDE" | "UNKNOWN" | null;
export type FactActivity = "ACTIVE" | "INACTIVE" | "UNKNOWN" | null;
export type FactOrigin =
  | "VISION"
  | "DECLARED"
  | "ANSWER"
  | "MANUAL"
  | "PROFILE"
  | "CARRIED";

export interface Fact {
  factId: string;
  domain: FactDomain;
  sourceType: string | null;
  evidenceStatus: EvidenceStatus;
  location: FactLocation;
  activity: FactActivity;
  value: string | null;
  origin: FactOrigin;
}

export type QuestionId =
  | "Q_SOURCE_PRESENT"
  | "Q_SOURCE_USE_TONIGHT"
  | "Q_SOURCE_LOCATION"
  | "Q_WINDOW_OPEN_TONIGHT"
  | "Q_SOURCE_REMOVED";

export interface Question {
  questionId: QuestionId;
  sourceRef: string | null;
  textId: string;
  options: AnswerValue[];
}

export interface Assessment {
  rulesVersion: string;
  rulesStatus: "PROVISIONAL";
  coLevel: CoLevel;
  fireLevel: FireLevel;
  coScore: number;
  provisional: boolean;
  firedRules: string[];
  facts: Fact[];
  questions: Question[];
  actionIds: string[];
  noteIds: string[];
  disclaimerIds: string[];
}

export type ComparisonLevelChange =
  | "LOWER"
  | "SAME"
  | "HIGHER"
  | "NOT_COMPARABLE";

export interface Comparison {
  parentCheckId: string;
  parentLevel: CoLevel;
  childLevel: CoLevel;
  levelChange: ComparisonLevelChange;
  resolvedRuleIds: string[];
  remainingRuleIds: string[];
  newRuleIds: string[];
  criticalRemaining: boolean;
  provisional: boolean;
  headlineTextId: string;
}

export interface TimelineInputs {
  volumeM3: number;
  volumeSource: "DIMENSIONS" | "SIZE_CLASS" | "DEFAULT_LARGE";
  lambdaClosed: number;
  lambdaOpening: number;
  startLocal: string;
  horizonMin: number;
}

export interface TimelinePoint {
  tMin: number;
  clockLocal: string;
  closed: number;
  opening: number;
}

export interface TimelineMarker {
  tMin: number;
  clockLocal: string;
  ratioPercent: number;
}

export interface Timeline {
  modelVersion: "vent-timeline.2026-12-17.1";
  illustrative: true;
  provisional: true;
  inputs: TimelineInputs;
  points: TimelinePoint[];
  marker: TimelineMarker | null;
  captionTextId: "TXT_TL_CAPTION_NIGHT" | "TXT_TL_CAPTION_BATH";
  disclaimerTextIds: [
    "TXT_TL_ILLUSTRATIVE",
    "TXT_TL_NOT_A_FIX",
    "TXT_TL_PROVISIONAL",
  ];
}

export interface CheckView {
  checkId: string;
  status: CheckStatus;
  source: "PHOTO" | "MANUAL";
  purpose: "INITIAL" | "AFTER_FIX";
  parentCheckId: string | null;
  demo: boolean;
  roomUse: RoomUse;
  declaredSources: DeclaredSource[];
  roomId: string | null;
  roomProfile: RoomProfile | null;
  assessment: Assessment | null;
  failureReason: FailureReason | null;
  comparison: Comparison | null;
  timeline: Timeline | null;
  imageIssues: string[];
  createdAt: string;
  completedAt: string | null;
  photoDeletedAt: string | null;
}

export type WatchStatus =
  | "SCHEDULED"
  | "ACTIVE"
  | "CANCELLING"
  | "COMPLETED"
  | "CANCELLED"
  | "FAILED";

export type CycleStatus =
  | "AWAITING_CHECKIN"
  | "INCIDENT_OPEN"
  | "HELP_REQUESTED"
  | "NO_RESPONSE"
  | "RESOLVED_OK"
  | "CLOSED";

export type Stage =
  | "IDLE"
  | "SLEEPER_PING_1"
  | "SLEEPER_PING_2"
  | "FAMILY"
  | "BUDDY"
  | "REALERT"
  | "CLOSURE"
  | "NONE";

export type ContactRole = "FAMILY" | "BUDDY";
export type ActorRole = "SLEEPER" | ContactRole;

export type CloseOutcome =
  | "HANDLED"
  | "FALSE_ALARM"
  | "CONFIRMED_OK"
  | "UNCONFIRMED_TIMEOUT"
  | "SYSTEM_FAILURE";

export interface CycleView {
  cycleSeq: number;
  kind: "CHECKIN" | "HELP";
  status: CycleStatus;
  startedAt: string;
  incidentOpenedAt: string | null;
  alertedRoles: ActorRole[];
  resolvedBy: {
    actorRole: string;
    attestation: string | null;
    at: string;
    via: "ACK" | "CANCEL";
  } | null;
  helpRequestedBy: {
    actorRole: string;
    at: string;
  } | null;
  closeOutcome: CloseOutcome | null;
}

export interface WatchContactSummary {
  contactSub: string;
  displayName: string;
  role: ContactRole;
  primary: boolean;
}

export interface WatchSimState {
  simNow: string;
  clockRate: number;
}

export interface WatchView {
  watchId: string;
  mode: "NIGHT" | "SHOWER";
  status: WatchStatus;
  demo: boolean;
  sim: WatchSimState | null;
  endReason: string | null;
  checkId: string | null;
  startAt: string;
  endAt: string | null;
  intervalMin: number | null;
  showerMin: number | null;
  nextCheckAt: string | null;
  stage: Stage;
  currentCycle: CycleView | null;
  contacts: WatchContactSummary[];
  createdAt: string;
}

export type RescueAckOutcome = "ACK_OK" | "ACK_HELP";
export type RescueAttestation = "SPOKE_DIRECTLY" | "CHECKED_IN_PERSON";

export interface RescueRoomSummary {
  roomName: string;
  locationNote: string | null;
  roomUse: RoomUse;
  heatingSources: DeclaredSource[];
  occupants: number | null;
}

export interface AddressInfo {
  line: string;
  landmark: string;
  pinCode: string;
}

export interface RescueCardView {
  demo: boolean;
  ownerDisplayName: string;
  viewerRole: ContactRole;
  cycleSeq: number;
  cycleStatus: CycleStatus;
  stage: Stage;
  incidentOpenedAt: string | null;
  lastCheckInOkAt: string | null;
  respondedRoles: ActorRole[];
  room: RescueRoomSummary | null;
  address: AddressInfo | null;
  ownerCallNumber: string | null;
  instructionTextIds: string[];
  actions: RescueAckOutcome[];
  expiresAt: string;
}

export interface DemoPresetWatchConfig {
  mode: "NIGHT" | "SHOWER";
  simStartLocal: string;
  simEndLocal?: string;
  intervalMin?: 30 | 45 | 60 | 90 | 120;
  showerMin?: number;
}

export interface DemoPreset {
  presetId: string;
  titleTextId: string;
  photoPath: string;
  roomProfile: RoomProfile;
  declaredSources: DeclaredSource[];
  watch: DemoPresetWatchConfig;
  fastForwardTarget: string;
}

/* -------------------------------------------------------------------------- */
/* Endpoint Request & Response Contracts (Sections 14.4 – 14.9)               */
/* -------------------------------------------------------------------------- */

export interface PresignedUpload {
  url: string;
  fields: Record<string, string>;
  maxBytes: 3145728;
  contentType: "image/jpeg";
}

export interface CreateCheckRequest {
  roomUse: RoomUse;
  declaredSources: DeclaredSource[];
  roomId?: string;
  roomProfile?: RoomProfile;
}

export interface CreateCheckResponse {
  checkId: string;
  upload: PresignedUpload;
  uploadExpiresAt: string;
}

export interface CreateAfterFixCheckRequest {
  declaredSources: DeclaredSource[];
}

export interface CreateAfterFixCheckResponse extends CreateCheckResponse {
  parentCheckId: string;
}

export interface AnswerItemRequest {
  questionId: QuestionId | string;
  sourceRef: string | null;
  answer: AnswerValue;
}

export interface SubmitAnswersRequest {
  answers: AnswerItemRequest[];
}

export interface TimelineQueryParams {
  sizeClass?: SizeClass;
  lengthM?: number;
  widthM?: number;
  heightM?: number;
  startLocal?: string;
}

export interface ManualCheckRequest {
  roomUse: RoomUse;
  declaredSources: DeclaredSource[];
  windowOpenTonight: AnswerValue;
  sealing: AnswerValue;
  roomSize?: SizeClass | "UNSURE";
  roomId?: string;
  roomProfile?: RoomProfile;
  replacesCheckId?: string;
}

export interface ListChecksResponse {
  items: CheckView[];
  nextCursor: string | null;
}

export interface ListRoomsResponse {
  items: RoomView[];
}

export type PutRoomRequest = RoomProfile & {
  version?: number;
};

export interface CreateWatchRequest {
  mode: "NIGHT" | "SHOWER";
  checkId?: string;
  startAt?: string;
  endAt?: string;
  intervalMin?: 30 | 45 | 60 | 90 | 120;
  showerMin?: number;
}

export interface ActiveWatchResponse {
  watch: WatchView | null;
}

export interface IncidentView {
  watchId: string;
  ownerDisplayName: string;
  incident: CycleView | null;
  address: AddressInfo | null;
  emergencyTextIds: string[];
  lastCheckInOkAt: string | null;
}

export interface CloseIncidentRequest {
  closeOutcome: "HANDLED" | "FALSE_ALARM";
}

export type AckEffect =
  | "APPLIED"
  | "APPLIED_PENDING_WORKFLOW"
  | "NO_EFFECT_ALREADY_RESOLVED"
  | "NO_EFFECT_STALE";

export interface CloseIncidentResponse {
  cycleSeq: number;
  cycleStatus: "CLOSED";
  effect: AckEffect;
}

export type AckAttestation = "SELF" | RescueAttestation;
export type AckMethod = "TAP" | "NOTIFICATION_ACTION" | "SPOKEN_CODE";

export interface SubmitAckRequest {
  pingId: string;
  outcome: RescueAckOutcome;
  attestation: AckAttestation | null;
  method?: AckMethod;
  ackSecret?: string;
}

export interface AckResult {
  ackId: string;
  effect: AckEffect;
  outcome: RescueAckOutcome;
  cycleSeq: number;
  cycleStatus: CycleStatus;
  replayed: boolean;
}

export interface RescueAckRequest {
  outcome: RescueAckOutcome;
  attestation: RescueAttestation | null;
}

export type PushKind =
  | "CHECKIN"
  | "INCIDENT_FAMILY"
  | "INCIDENT_BUDDY"
  | "INCIDENT_REALERT"
  | "EMERGENCY_HELP"
  | "EMERGENCY_NO_RESPONSE"
  | "RESOLVED"
  | "INCIDENT_CLOSED"
  | "CANCELLED"
  | "WATCH_COMPLETED"
  | "MONITORING_STOPPED";

export interface PushPayloadV1 {
  v: 1;
  kind: PushKind;
  watchId: string;
  cycleSeq: number | null;
  pingId: string | null;
  ackSecret: string | null;
  titleId: string;
  bodyId: string;
  ownerDisplayName: string | null;
  url: string;
  deliveryId: string;
  receiptToken: string;
  sentAt: string;
  demo: boolean;
  rescueUrl: string | null;
}

export interface UserProfileView {
  sub: string;
  displayName: string;
  language: LanguageCode;
  address: AddressInfo | null;
  groups: string[];
}

export interface UpdateProfileRequest {
  displayName: string;
  language: LanguageCode;
  address: AddressInfo | null;
  version: number;
}

export interface DeleteAccountResponse {
  deleted: true;
}

export interface CreateInviteRequest {
  role: ContactRole;
  contactDisplayName: string;
}

export interface CreateInviteResponse {
  inviteCode: string;
  inviteUrl: string;
  expiresAt: string;
}

export interface InvitePreviewResponse {
  ownerDisplayName: string;
  role: ContactRole;
  expiresAt: string;
}

export interface AcceptInviteResponse {
  ownerSub: string;
  ownerDisplayName: string;
  role: ContactRole;
}

export interface ContactItem {
  contactSub: string;
  displayName: string;
  role: ContactRole;
  acceptedAt: string;
  hasPushSubscription: boolean;
}

export interface ListContactsResponse {
  items: ContactItem[];
}

export interface WatchingItem {
  ownerSub: string;
  ownerDisplayName: string;
  role: ContactRole;
  activeWatch: {
    watchId: string;
    status: WatchStatus;
    stage: Stage;
    cycleStatus: CycleStatus;
  } | null;
}

export interface ListWatchingResponse {
  items: WatchingItem[];
}

export interface RegisterPushSubscriptionRequest {
  endpoint: string;
  keys: {
    p256dh: string;
    auth: string;
  };
  userAgent?: string;
  replacesSubId?: string;
}

export interface RegisterPushSubscriptionResponse {
  subId: string;
}

export interface PushReceiptRequest {
  deliveryId: string;
  receiptToken: string;
}

export interface PublicConfigResponse {
  vapidPublicKey: string;
  residencyPolicy: "INDIA_ONLY";
  rulesVersion: string;
  timelineModelVersion: string;
  textLibVersionMin: string;
  emergencyNumber: "112";
  smsAvailable: boolean;
  spokenListenSec: number;
}

export interface UpdateAlertChannelsRequest {
  email: boolean;
  sms: boolean;
  shareCallNumber: boolean;
}

export interface AlertChannelsResponse {
  email: boolean;
  emailMasked: string | null;
  sms: boolean;
  shareCallNumber: boolean;
}

export interface SetTestContactRequest {
  testContact: boolean;
}

export interface SetTestContactResponse {
  contactSub: string;
  testContact: boolean;
}

export interface DemoPresetsResponse {
  version: string;
  items: DemoPreset[];
}

export interface CreateDemoSessionRequest {
  presetId: string;
}

export interface CreateDemoSessionResponse {
  sessionId: string;
  checkId: string;
  upload: PresignedUpload;
  uploadExpiresAt: string;
  photoPath: string;
}

export interface FastForwardDemoRequest {
  target: string; // "HH:MM" | "NEXT_CHECK"
}

export interface FastForwardDemoResponse {
  simNow: string;
  targetSimTime: string;
}

export interface DemoResetResponse {
  deletedItems: number;
}
