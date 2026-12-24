// Treffer einer Quelle zusammenlegen: jede Seite steht einmal in der Liste, an ihrer ersten Stelle (WIKI-112).
import type { Treffer } from "./typen";

export function ohneDoppelte(treffer: Treffer[]): Treffer[] {
  return neueTreffer([], treffer);
}

/** Was aus `dazu` noch nicht in `da` steht, jede Seite einmal. */
export function neueTreffer(da: Treffer[], dazu: Treffer[]): Treffer[] {
  const gesehen = new Set(da.map((t) => t.pfad));
  return dazu.filter((t) => !gesehen.has(t.pfad) && !!gesehen.add(t.pfad));
}
