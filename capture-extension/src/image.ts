export function isBlank(pixels: Uint8ClampedArray, stride = 97): boolean {
  if (pixels.length < 4) return true;
  const r = pixels[0]!;
  const g = pixels[1]!;
  const b = pixels[2]!;
  for (let i = 0; i < pixels.length; i += 4 * stride) {
    if (Math.abs(pixels[i]! - r) > 2 || Math.abs(pixels[i + 1]! - g) > 2 || Math.abs(pixels[i + 2]! - b) > 2) {
      return false;
    }
  }
  return true;
}
