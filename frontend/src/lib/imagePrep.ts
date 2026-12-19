export const MAX_IMAGE_DIM_PX = 1568;
export const DEFAULT_JPEG_QUALITY = 0.85;

/**
 * Re-encodes an image file onto a canvas as JPEG, scaling the longest side
 * down to at most 1,568 px. Drawing onto a canvas strips all EXIF metadata.
 */
export async function prepareRoomPhoto(
  file: File,
  maxDimPx: number = MAX_IMAGE_DIM_PX,
  quality: number = DEFAULT_JPEG_QUALITY,
): Promise<{ blob: Blob; width: number; height: number }> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, maxDimPx / Math.max(bitmap.width, bitmap.height));
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;

  const ctx = canvas.getContext("2d");
  if (!ctx) {
    bitmap.close();
    throw new Error("Could not initialize 2D canvas context.");
  }

  ctx.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();

  const blob = await new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(
      (result) => {
        if (result) {
          resolve(result);
        } else {
          reject(new Error("JPEG re-encoding failed."));
        }
      },
      "image/jpeg",
      quality,
    );
  });

  return { blob, width, height };
}