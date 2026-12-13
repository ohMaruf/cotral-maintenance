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

export function framesMatch(a: Uint8ClampedArray, b: Uint8ClampedArray, stride = 31, tolerance = 2): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  let n = 0;
  for (let i = 0; i < a.length; i += 4 * stride) {
    diff += Math.abs(a[i]! - b[i]!) + Math.abs(a[i + 1]! - b[i + 1]!) + Math.abs(a[i + 2]! - b[i + 2]!);
    n += 3;
  }
  return n > 0 && diff / n <= tolerance;
}
