// Einbettung der Bücher im Fundus (HELF-542, Stufe 6): Stand je Buch für das Label in der Liste und den Abschnitt
// "Bedeutungssuche" in den Angaben, dazu Vorschau, Schalten und Umsortieren. Der Fundus nennt ein Buch beim Stamm (Kennung
// ohne Stand); alle Fassungen eines Buchs teilen sich also Label und Abschnitt. Ohne Fundus gibt es keine Labels.
import { hole } from "appkern-oberflaeche";
import { STAND_AM_ENDE } from "./stand";

export type Zustand = "an" | "ruht" | "aus";
export type Wohin = "vorn" | "vor" | "zurueck" | "ende";

export interface Einbettungsfassung {
  fassung: string; zustand: "laeuft" | "fertig" | "abgeloest" | "gestoppt"; artikel: number | null; zugefuehrt: number | null;
  abschnitte: number | null; eingebettet: number | null; anteil: number | null; restdauer_s: number | null; fertig: string | null;
}
export interface Bucheinbettung {
  buch: string; titel: string; zustand: Zustand; grund: string; fassungen: Einbettungsfassung[];
  ort: { sammlung: string; collection: string; speicher: "gross" | "klein"; modell: string; dimension: number | null } | null;
  groesse_bytes: number | null; form: string; platz: number | null;
  lauf: "rechnet" | "wartet" | "zurueckgestellt" | "fertig" | "angehalten" | ""; anteil: number | null; ende: string | null;
  verschiebbar: boolean;
}
export interface Einbettungsstand { eingestellt: boolean; erreichbar: boolean; meldung: string; buecher: Bucheinbettung[] }
export interface Vorschau {
  buch: string; titel: string; bisher: Zustand; zustand: Zustand | null; uebernehmen: string; moeglich: boolean; grund: string;
  folgen: string[]; sammlung: string; collection: string; artikel: number | null; abschnitte: number | null; geschaetzt: boolean;
  groesse_bytes: number | null; rechenzeit_s: number | null; frei_gb: number | null; reserve_gb: number; bestaetigung: string;
  gilt_bis: string | null;
}

export const einbettung = $state<{ stand: Einbettungsstand | null }>({ stand: null });

const GILT_MS = 60_000;
let zuletzt = 0;
const senden = (method: string, daten: unknown) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(daten) });

export async function einbettungLaden(neu = false): Promise<void> {
  if (!neu && Date.now() - zuletzt < GILT_MS) return;
  zuletzt = Date.now();
  try {
    einbettung.stand = await hole<Einbettungsstand>("/einbettung");
  } catch {
    einbettung.stand = null;                               // ohne Fundus keine Labels
  }
}

/** Stamm einer Kennung, so wie der Fundus das Buch nennt */
export const stammVon = (kennung: string) => kennung.replace(STAND_AM_ENDE, "");

export function einbettungVon(kennung: string): Bucheinbettung | null {
  if (!einbettung.stand?.erreichbar) return null;
  const stamm = stammVon(kennung);
  return einbettung.stand.buecher.find((b) => b.buch === stamm) ?? null;
}

/** Die Bücher in der Reihe, nach Platz */
export const reihe = (): Bucheinbettung[] =>
  (einbettung.stand?.buecher ?? []).filter((b) => b.platz !== null).sort((a, b) => (a.platz ?? 0) - (b.platz ?? 0));

const zahl = (n: number) => n.toLocaleString("de-DE");
export const prozent = (a: number | null) => `${Math.floor((a ?? 0) * 100)} %`;
export const uhrzeit = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("de-DE", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" }) : "";

/** Label der Liste (eine Quelle für Zeile und Funktionen): eingebettet, Anteil, wartet, ruht oder fehlt */
export function bedeutungLabel(kennung: string): { name: string; an: boolean; hinweis: string } | null {
  const e = einbettungVon(kennung);
  if (!e) return null;
  const eingebettet = e.fassungen.reduce((s, f) => s + (f.eingebettet ?? 0), 0);
  if (e.zustand === "aus") return { name: "Bedeutung", an: false, hinweis: "nicht eingebettet, in den Angaben einschalten" };
  if (e.zustand === "ruht") return { name: "Bedeutung ruht", an: true, hinweis: `durchsuchbar, ${zahl(eingebettet)} Abschnitte, nichts kommt dazu` };
  if (e.lauf === "fertig" || (e.anteil ?? 0) >= 1) return { name: "Bedeutung", an: true, hinweis: `${zahl(eingebettet)} Abschnitte eingebettet` };
  if (!eingebettet && e.lauf !== "rechnet") return { name: "Bedeutung wartet", an: true, hinweis: `Platz ${e.platz ?? "?"} in der Reihe${e.ende ? `, fertig etwa ${uhrzeit(e.ende)}` : ""}` };
  return { name: `Bedeutung ${prozent(e.anteil)}`, an: true, hinweis: `${zahl(eingebettet)} Abschnitte, Platz ${e.platz ?? "?"} in der Reihe` };
}

export const vorschauHolen = (buch: string, wunsch: { zustand?: Zustand; uebernehmen?: string }) =>
  hole<Vorschau>(`/einbettung/${encodeURIComponent(buch)}/vorschau`, senden("POST", wunsch));

async function nachher(antwort: Promise<Einbettungsstand>): Promise<void> {
  einbettung.stand = await antwort;
  zuletzt = Date.now();
}
export const schalten = (buch: string, zustand: Zustand, bestaetigung = "") =>
  nachher(hole<Einbettungsstand>(`/einbettung/${encodeURIComponent(buch)}`, senden("PUT", { zustand, bestaetigung })));
export const uebernehmen = (buch: string, fassung: string, bestaetigung: string) =>
  nachher(hole<Einbettungsstand>(`/einbettung/${encodeURIComponent(buch)}/fassungen/${encodeURIComponent(fassung)}/uebernehmen`,
    senden("POST", { bestaetigung })));
export const verschieben = (buch: string, wohin: Wohin) =>
  nachher(hole<Einbettungsstand>(`/einbettung/${encodeURIComponent(buch)}/verschieben`, senden("POST", { wohin })));
