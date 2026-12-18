// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { MAX_IMAGE_DIM_PX, prepareRoomPhoto } from "../lib/imagePrep";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("prepareRoomPhoto", () => {
  it("scales oversized images down so the longest edge is <= 1568 px and outputs JPEG", async () => {
    const closeMock = vi.fn();
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockResolvedValue({ width: 3136, height: 1568, close: closeMock }),
    );

    const drawImageMock = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: drawImageMock,
    } as unknown as CanvasRenderingContext2D);

    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => {
      cb(new Blob(["jpeg-bytes"], { type: "image/jpeg" }));
    });

    const file = new File(["raw"], "room.png", { type: "image/png" });
    const result = await prepareRoomPhoto(file);

    expect(result.width).toBe(MAX_IMAGE_DIM_PX);
    expect(result.height).toBe(784);
    expect(result.blob.type).toBe("image/jpeg");
    expect(drawImageMock).toHaveBeenCalledTimes(1);
    expect(closeMock).toHaveBeenCalledTimes(1);
  });

  it("does not upscale images already within 1568 px", async () => {
    const closeMock = vi.fn();
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockResolvedValue({ width: 800, height: 600, close: closeMock }),
    );
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => {
      cb(new Blob(["jpeg-bytes"], { type: "image/jpeg" }));
    });

    const file = new File(["raw"], "small.jpg", { type: "image/jpeg" });
    const result = await prepareRoomPhoto(file);

    expect(result.width).toBe(800);
    expect(result.height).toBe(600);
  });
});