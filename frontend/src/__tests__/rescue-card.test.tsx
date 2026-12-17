// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BandKamraApiClient } from "../lib/api";
import {
  RescueCardPage,
  buildRescueAckIdempotencyKey,
  extractRescueTokenFromHash,
} from "../pages/RescueCardPage";
import type { RescueCardView } from "../types/api";

const SAMPLE_TOKEN = "abcDEF_123-45678901234567890123456789012345";

function makeOpenIncidentCard(
  overrides: Partial<RescueCardView> = {},
): RescueCardView {
  return {
    demo: true,
    ownerDisplayName: "Asha Sharma",
    viewerRole: "BUDDY",
    cycleSeq: 2,
    cycleStatus: "INCIDENT_OPEN",
    stage: "BUDDY",
    incidentOpenedAt: "2026-12-18T19:00:00Z",
    lastCheckInOkAt: "2026-12-18T18:00:00Z",
    respondedRoles: ["FAMILY"],
    room: {
      roomName: "Bedroom 1",
      locationNote: "First floor, back room",
      roomUse: "SLEEPING",
      heatingSources: ["CHARCOAL_ANGITHI"],
      occupants: 3,
    },
    address: {
      line: "42 Lajpat Nagar",
      landmark: "Near Water Tank",
      pinCode: "110024",
    },
    ownerCallNumber: "+919876543210",
    instructionTextIds: [
      "TXT_RESCUE_1",
      "TXT_RESCUE_DO_NOT_ENTER",
      "TXT_RESCUE_3",
      "TXT_RESCUE_4",
      "TXT_RESCUE_5",
    ],
    actions: ["ACK_OK", "ACK_HELP"],
    expiresAt: "2026-12-19T07:00:00Z",
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200, etag?: string): Response {
  const headers = new Headers({
    "Content-Type": "application/json; charset=utf-8",
  });
  if (etag) {
    headers.set("ETag", etag);
  }
  return new Response(JSON.stringify(body), { status, headers });
}

describe("RescueCardPage (/r)", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", `/r#t=${SAMPLE_TOKEN}`);
    localStorage.clear();
    sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.useRealTimers();
    document.querySelector('meta[name="robots"]')?.remove();
  });

  it("extracts #t= token from hash, clears address bar with history.replaceState, sets robots noindex, and avoids persistent storage", async () => {
    expect(extractRescueTokenFromHash(`#t=${SAMPLE_TOKEN}`)).toBe(SAMPLE_TOKEN);
    expect(extractRescueTokenFromHash("")).toBeNull();

    const replaceSpy = vi.spyOn(window.history, "replaceState");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(makeOpenIncidentCard({ demo: false }), 200, '"etag-1"'),
    );
    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.test",
      fetchFn: fetchMock,
      sleepFn: async () => undefined,
    });

    render(
      <MemoryRouter initialEntries={["/r"]}>
        <RescueCardPage language="en" apiClient={client} pollIntervalMs={60_000} />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Asha Sharma")).toBeTruthy();
    });

    expect(replaceSpy).toHaveBeenCalled();
    expect(window.location.hash).toBe("");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);

    const robotsMeta = document.querySelector<HTMLMetaElement>(
      'meta[name="robots"]',
    );
    expect(robotsMeta?.getAttribute("content")).toBe("noindex");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [, reqInit] = fetchMock.mock.calls[0]!;
    const headers = reqInit?.headers as Headers;
    expect(headers.get("Authorization")).toBe(`Rescue ${SAMPLE_TOKEN}`);
  });

  it("renders open incident details, demo prefix, room, address, phone links, and instructions, and supports 304 polling", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(makeOpenIncidentCard(), 200, '"etag-open-1"'),
      )
      .mockResolvedValueOnce(
        new Response(null, { status: 304, headers: { ETag: '"etag-open-1"' } }),
      );

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.test",
      fetchFn: fetchMock,
      sleepFn: async () => undefined,
    });

    render(
      <MemoryRouter initialEntries={["/r"]}>
        <RescueCardPage language="en" apiClient={client} pollIntervalMs={40} />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("DEMO, not a real alert:")).toBeTruthy();
    });

    expect(screen.getByText("Asha Sharma")).toBeTruthy();
    expect(screen.getByText("INCIDENT_OPEN")).toBeTruthy();
    expect(screen.getByText("BUDDY")).toBeTruthy();
    expect(screen.getByText("FAMILY")).toBeTruthy();
    expect(screen.getByText("Bedroom 1")).toBeTruthy();
    expect(screen.getByText("First floor, back room")).toBeTruthy();
    expect(screen.getByText("Charcoal angithi")).toBeTruthy();
    expect(screen.getByText("42 Lajpat Nagar")).toBeTruthy();
    expect(screen.getByText(/Near Water Tank/)).toBeTruthy();
    expect(screen.getByText(/110024/)).toBeTruthy();

    expect(
      screen.getByText(
        "Call 112 now if you think someone inside is unwell or not answering.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByText(
        "Do not enter the room. Fumes from a fire or heater can make you collapse too.",
      ),
    ).toBeTruthy();

    const tel112 = screen.getByRole("link", { name: "Call 112 now" });
    expect(tel112.getAttribute("href")).toBe("tel:112");

    const ownerCall = screen.getByRole("link", {
      name: /Call Asha Sharma \(\+919876543210\)/,
    });
    expect(ownerCall.getAttribute("href")).toBe("tel:+919876543210");

    await waitFor(() => {
      expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
    });

    const [, secondInit] = fetchMock.mock.calls[1]!;
    const secondHeaders = secondInit?.headers as Headers;
    expect(secondHeaders.get("If-None-Match")).toBe('"etag-open-1"');
    // Still displaying the open incident card after 304 Not Modified
    expect(screen.getByText("42 Lajpat Nagar")).toBeTruthy();
  });

  it("hides room, address, and owner phone when incident is resolved", async () => {
    const resolvedCard = makeOpenIncidentCard({
      demo: false,
      cycleStatus: "RESOLVED_OK",
      stage: "NONE",
      respondedRoles: ["SLEEPER"],
      room: null,
      address: null,
      ownerCallNumber: null,
      actions: [],
    });

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse(resolvedCard, 200, '"etag-resolved"'));

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.test",
      fetchFn: fetchMock,
      sleepFn: async () => undefined,
    });

    render(
      <MemoryRouter initialEntries={["/r"]}>
        <RescueCardPage language="en" apiClient={client} pollIntervalMs={60_000} />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("RESOLVED_OK")).toBeTruthy();
    });

    expect(screen.queryByText("42 Lajpat Nagar")).toBeNull();
    expect(screen.queryByText("Bedroom 1")).toBeNull();
    expect(screen.queryByText(/Call Asha Sharma/)).toBeNull();
    expect(screen.getByRole("link", { name: "Call 112 now" })).toBeTruthy();
  });

  it("stops polling and renders expired state on 410 RESCUE_EXPIRED", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: "RESCUE_EXPIRED",
            messageId: "TXT_ERR_RESCUE_EXPIRED",
            requestId: "req-410",
          },
        },
        410,
      ),
    );

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.test",
      fetchFn: fetchMock,
      sleepFn: async () => undefined,
    });

    render(
      <MemoryRouter initialEntries={["/r"]}>
        <RescueCardPage language="en" apiClient={client} pollIntervalMs={30} />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(
        screen.getByText(
          "This rescue link has expired or is no longer active. Call 112 if someone may need help, or open the app.",
        ),
      ).toBeTruthy();
    });

    expect(screen.getByRole("link", { name: "Call 112 now" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the app" })).toBeTruthy();

    await new Promise((r) => setTimeout(r, 80));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("submits ACK_OK with required attestation and {tokenHash16}:ACK_OK idempotency key, and handles 409 ACK_NOT_APPLICABLE", async () => {
    const expectedOkKey = await buildRescueAckIdempotencyKey(
      SAMPLE_TOKEN,
      "ACK_OK",
    );
    expect(expectedOkKey).toMatch(/^[0-9a-f]{16}:ACK_OK$/);

    const fetchMock = vi
      .fn<typeof fetch>()
      // 1. initial GET /v1/rescue
      .mockResolvedValueOnce(
        jsonResponse(makeOpenIncidentCard(), 200, '"etag-1"'),
      )
      // 2. POST /v1/rescue/acks (ACK_OK)
      .mockResolvedValueOnce(
        jsonResponse({
          ackId: "ack_1",
          effect: "APPLIED",
          outcome: "ACK_OK",
          cycleSeq: 2,
          cycleStatus: "RESOLVED_OK",
          replayed: false,
        }),
      )
      // 3. refresh GET /v1/rescue after ACK_OK
      .mockResolvedValueOnce(
        jsonResponse(
          makeOpenIncidentCard({
            cycleStatus: "HELP_REQUESTED",
            actions: ["ACK_HELP"],
          }),
          200,
          '"etag-2"',
        ),
      )
      // 4. POST /v1/rescue/acks (ACK_HELP -> 409 ACK_NOT_APPLICABLE)
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: "ACK_NOT_APPLICABLE",
              messageId: "TXT_ERR_ACK_NOT_APPLICABLE",
              requestId: "req-409",
            },
          },
          409,
        ),
      )
      // 5. refresh GET /v1/rescue after 409
      .mockResolvedValueOnce(
        jsonResponse(
          makeOpenIncidentCard({
            cycleStatus: "HELP_REQUESTED",
            actions: [],
          }),
          200,
          '"etag-3"',
        ),
      );

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.test",
      fetchFn: fetchMock,
      sleepFn: async () => undefined,
    });

    render(
      <MemoryRouter initialEntries={["/r"]}>
        <RescueCardPage language="en" apiClient={client} pollIntervalMs={60_000} />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "They answered and are OK" }),
      ).toBeTruthy();
    });

    const okBtn = screen.getByRole("button", {
      name: "They answered and are OK",
    }) as HTMLButtonElement;
    expect(okBtn.disabled).toBe(true);

    fireEvent.click(screen.getByLabelText("Spoke directly"));
    expect(okBtn.disabled).toBe(false);
    fireEvent.click(okBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(3);
    });

    const [ackUrl, ackInit] = fetchMock.mock.calls[1]!;
    expect(ackUrl).toBe("https://api.example.test/v1/rescue/acks");
    const ackHeaders = ackInit?.headers as Headers;
    expect(ackHeaders.get("Authorization")).toBe(`Rescue ${SAMPLE_TOKEN}`);
    expect(ackHeaders.get("Idempotency-Key")).toBe(expectedOkKey);
    expect(JSON.parse(ackInit?.body as string)).toEqual({
      outcome: "ACK_OK",
      attestation: "SPOKE_DIRECTLY",
    });

    await waitFor(() => {
      expect(
        screen.getByText(
          "Help has been requested. Sign in to the app to close the incident when it is over.",
        ),
      ).toBeTruthy();
    });

    const helpBtn = screen.getByRole("button", {
      name: "Need emergency help",
    });
    fireEvent.click(helpBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(5);
    });

    const expectedHelpKey = await buildRescueAckIdempotencyKey(
      SAMPLE_TOKEN,
      "ACK_HELP",
    );
    const [helpUrl, helpInit] = fetchMock.mock.calls[3]!;
    expect(helpUrl).toBe("https://api.example.test/v1/rescue/acks");
    const helpHeaders = helpInit?.headers as Headers;
    expect(helpHeaders.get("Authorization")).toBe(`Rescue ${SAMPLE_TOKEN}`);
    expect(helpHeaders.get("Idempotency-Key")).toBe(expectedHelpKey);
    expect(JSON.parse(helpInit?.body as string)).toEqual({
      outcome: "ACK_HELP",
      attestation: null,
    });

    expect(
      screen.getByText(
        "This action is no longer applicable for the current cycle state. Refreshing status.",
      ),
    ).toBeTruthy();
  });
});
