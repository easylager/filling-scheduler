const PALETTE = [
  "#1d4e89",
  "#0f6e56",
  "#8a4b08",
  "#7a2f4b",
  "#3d4a9a",
  "#1f6a4a",
  "#8f3d2b",
  "#4e5b2f",
  "#245c6b",
  "#6b3f69",
  "#3f5e1f",
  "#8a5a12",
  "#1e4d6b",
  "#6e2f3a",
  "#2f5d50",
  "#5c4a1f",
  "#3a3f73",
  "#6a4a2f",
  "#1f5e4a",
  "#704030",
];

export function productColor(product: string): string {
  let hash = 0;
  for (const char of product) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
  return PALETTE[hash % PALETTE.length] ?? PALETTE[0];
}
