// Labels der Bibliothek, die nicht im Buch selbst stehen (HELF-537): was der Bildholer zu einem Buch (Datei mit Fassung)
// schon an großen Bildern hat. Einmal je Minute geholt; antwortet der Bildholer nicht, gibt es keine Labels (nur zeigen,
// was da ist). Später kommt hier der Stand der Einbettung je Buch und Fassung dazu.
import { hole } from "appkern-oberflaeche";

export interface Buchbilder { geholt: number; offen: number; fehlt: number }

export const buchlabels = $state<{ bilder: Record<string, Buchbilder> }>({ bilder: {} });

const GILT_MS = 60_000;
let zuletzt = 0;

export async function buchlabelsLaden(neu = false): Promise<void> {
  if (!neu && Date.now() - zuletzt < GILT_MS) return;
  zuletzt = Date.now();
  try {
    buchlabels.bilder = await hole<Record<string, Buchbilder>>("/bilder/buecher");
  } catch {
    // ohne Bildholer keine Labels
  }
}

const zahl = (n: number) => n.toLocaleString("de-DE");

/** Das Label der großen Bilder eines Buchs, oder null, wenn der Bildholer zu ihm nichts hat */
export function bilderLabel(kennung: string): { name: string; hinweis: string } | null {
  const b = buchlabels.bilder[kennung];
  if (!b || !(b.geholt || b.offen)) return null;
  const teile = [`${zahl(b.geholt)} große Bilder geholt`];
  if (b.offen) teile.push(`${zahl(b.offen)} vorgemerkt`);
  if (b.fehlt) teile.push(`${zahl(b.fehlt)} in der Quelle nicht zu haben`);
  return { name: `Großbilder ${zahl(b.geholt)}`, hinweis: teile.join(", ") };
}
