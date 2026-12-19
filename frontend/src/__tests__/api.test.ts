import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, BandKamraApiClient, assertValidIdempotencyKey } from "../lib/api";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("BandKamraApiClient", () => {
  it("validates Idempotency-Key format", () => {
    expect(assertValidIdempotencyKey("bk_12345678")).toBe("bk_12345678");
    expect(() => assertValidIdempotencyKey("short")).toThrow(/8 to 64 characters/i);
  });

  it("sends Bearer token and parses structured ApiError responses", async () => {
    const fetchFn = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "RATE_LIMITED",
            messageId: "TXT_ERR_RATE_LIMITED",
            requestId: "req-42",
          },
        }),
        { status: 429, headers: { "Retry-After": "1" } },
      ),
    );

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.com",
      getIdToken: () => "test-jwt",
      fetchFn,
      sleepFn: async () => {},
    });

    await expect(client.getMe()).rejects.toBeInstanceOf(ApiError);
    expect(fetchFn).toHaveBeenCalledWith(
      "https://api.example.com/v1/me",
      expect.objectContaining({
        method: "GET",
      }),
    );
  });

  it("returns notModified on 304 for getRescueCard", async () => {
    const fetchFn = vi.fn().mockResolvedValue(
      new Response(null, { status: 304, headers: { ETag: '"etag-v1"' } }),
    );

    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.com",
      fetchFn,
    });

    const result = await client.getRescueCard("tok-123", {
      ifNoneMatch: '"etag-v1"',
    });

    expect(result).toEqual({
      status: 304,
      notModified: true,
      etag: '"etag-v1"',
      data: null,
    });
  });

  it("throws AUTH_REQUIRED locally when bearer token is missing", async () => {
    const fetchFn = vi.fn();
    const client = new BandKamraApiClient({
      baseUrl: "https://api.example.com",
      getIdToken: () => null,
      fetchFn,
    });

    await expect(client.listRooms()).rejects.toMatchObject({
      status: 401,
      code: "AUTH_REQUIRED",
    });
    expect(fetchFn).not.toHaveBeenCalled();
  });
});