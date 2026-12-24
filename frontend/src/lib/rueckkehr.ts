// Wo man war, wenn man mit Zurück wiederkommt (WIKI-108, WIKI-111): eine Seite merkt sich ihren Stand (Rollposition,
// Filter, Treffer) am Eintrag des Verlaufs. Zurück und Vor bringen ihn wieder; derselbe Ort neu aufgerufen beginnt von
// vorn. Der Stand lebt im Tab; was klein ist (`dauerhaft`), übersteht auch ein Neuladen der Seite.
import { verlaufseintrag } from "appkern-oberflaeche";

const ABLAGE = "nachschlag.rueckkehr";
/** So viele Einträge behält der Tab, die ältesten gehen zuerst */
const HOECHSTENS = 50;

type Stand = Record<string, unknown>;

const fluechtig = new Map<string, Stand>();
const dauerhaft = new Map<string, Stand>(gespeichert());

function gespeichert(): [string, Stand][] {
  try {
    return JSON.parse(sessionStorage.getItem(ABLAGE) ?? "[]") as [string, Stand][];
  } catch {
    return [];                                    // ohne Ablage gilt es, solange die Seite lebt
  }
}

function setzen(wo: Map<string, Stand>, eintrag: string, stand: Stand): void {
  const bisher = wo.get(eintrag);
  wo.delete(eintrag);                             // ans Ende: zuletzt benutzt
  wo.set(eintrag, { ...bisher, ...stand });
  if (wo.size > HOECHSTENS) wo.delete(wo.keys().next().value!);
}

if (typeof addEventListener === "function") {
  addEventListener("pagehide", () => {
    try {
      sessionStorage.setItem(ABLAGE, JSON.stringify([...dauerhaft]));
    } catch {
      // Ablage voll oder gesperrt: dann ohne
    }
  });
}

/** Merkt sich etwas an diesem Eintrag des Verlaufs (Vorgabe: der, an dem man ist); übersteht ein Neuladen. */
export function standMerken(stand: Stand, eintrag = verlaufseintrag()): void {
  if (eintrag) setzen(dauerhaft, eintrag, stand);
}

/** Dasselbe für Großes (Treffer einer Suche): nur, solange die Seite lebt. */
export function standHalten(stand: Stand, eintrag = verlaufseintrag()): void {
  if (eintrag) setzen(fluechtig, eintrag, stand);
}

/** Was an diesem Eintrag des Verlaufs gemerkt ist. */
export function standHolen<T extends object>(eintrag = verlaufseintrag()): Partial<T> {
  return { ...dauerhaft.get(eintrag), ...fluechtig.get(eintrag) } as Partial<T>;
}

/** Was an `el` tatsächlich rollt: es selbst oder die nächste rollende Fläche darum (am Telefon der Inhalt der Schale). */
export function rollflaeche(el: HTMLElement | null | undefined): HTMLElement {
  let e: HTMLElement | null = el ?? null;
  while (e && !(/(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight)) e = e.parentElement;
  return e ?? (document.scrollingElement as HTMLElement);
}
