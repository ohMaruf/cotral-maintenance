export interface Size {
  width: number;
  height: number;
}

export function correctedOuterSize(outer: Size, inner: Size, target: Size): Size {
  return {
    width: outer.width + target.width - inner.width,
    height: outer.height + target.height - inner.height,
  };
}

export function sizeMatches(inner: Size, target: Size): boolean {
  return inner.width === target.width && inner.height === target.height;
}
