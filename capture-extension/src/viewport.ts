export interface Size {
  width: number;
  height: number;
}

export function sizeMatches(inner: Size, target: Size): boolean {
  return inner.width === target.width && inner.height === target.height;
}
