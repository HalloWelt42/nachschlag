// Treffer der Schnellsuche im Artikeltext (HELF-537): als Bereiche (Range) über die Textknoten, auch über Grenzen von
// Hervorhebungen hinweg ("Insul<b>in</b>"). Groß- und Kleinschreibung zählt nicht, Leerraum gilt als ein Zeichen.

export type Bereich = "abschnitt" | "artikel";

/** Knöpfe, Marken der Notizen und Formel-Quelltext gehören nicht zum lesbaren Text */
const NICHT_TEXT = "button, .gilt-marke, .notiz-marke, annotation, script, style";
const UEBERSCHRIFT = /^H([2-6])$/;
/** so viele Treffer höchstens; mehr hilft beim Lesen nicht und kostet bei langen Seiten Zeit */
const HOECHSTENS = 500;

/** Grenzen des Abschnitts: von seiner Überschrift bis zur nächsten gleicher oder höherer Ebene (ohne Anker: Einleitung) */
function abschnittsGrenzen(wurzel: HTMLElement, anker: string): { von: Node | null; bis: Node | null } {
  const ueberschriften = [...wurzel.querySelectorAll<HTMLElement>("h2, h3, h4, h5, h6")];
  const start = anker ? wurzel.querySelector<HTMLElement>(`[id="${CSS.escape(anker)}"]`) : null;
  const kopf = start && UEBERSCHRIFT.test(start.tagName) ? start : start?.closest<HTMLElement>("h2, h3, h4, h5, h6") ?? null;
  if (!kopf) return { von: null, bis: ueberschriften[0] ?? null };
  const ebene = Number(kopf.tagName[1]);
  const i = ueberschriften.indexOf(kopf);
  const naechste = ueberschriften.slice(i + 1).find((h) => Number(h.tagName[1]) <= ebene) ?? null;
  return { von: kopf, bis: naechste };
}

function innerhalb(k: Node, von: Node | null, bis: Node | null): boolean {
  if (von && !(von.compareDocumentPosition(k) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
  if (bis && !(bis.compareDocumentPosition(k) & Node.DOCUMENT_POSITION_PRECEDING)) return false;
  return true;
}

export function treffer(wurzel: HTMLElement, frage: string, bereich: Bereich, anker: string): Range[] {
  const gesucht = frage.trim().replace(/\s+/g, " ").toLocaleLowerCase("de");
  if (!gesucht) return [];
  const { von, bis } = bereich === "abschnitt" ? abschnittsGrenzen(wurzel, anker) : { von: null, bis: null };
  const gang = document.createTreeWalker(wurzel, NodeFilter.SHOW_TEXT, {
    acceptNode: (k) => (k.parentElement?.closest(NICHT_TEXT) || !innerhalb(k, von, bis) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  // Text klein geschrieben, Leerraum als ein Zeichen, dazu je Zeichen der Knoten und die Stelle darin
  let text = "";
  const knoten: Text[] = [], stelle: number[] = [];
  for (let k = gang.nextNode() as Text | null; k; k = gang.nextNode() as Text | null) {
    for (let i = 0; i < k.data.length; i++) {
      const leer = /\s/.test(k.data[i]);
      if (leer && text.endsWith(" ")) continue;
      const z = k.data[i].toLocaleLowerCase("de");
      text += leer ? " " : z.length === 1 ? z : k.data[i];        // je Zeichen genau eines, sonst stimmen die Stellen nicht
      knoten.push(k);
      stelle.push(i);
    }
  }
  const funde: Range[] = [];
  for (let i = text.indexOf(gesucht); i >= 0 && funde.length < HOECHSTENS; i = text.indexOf(gesucht, i + gesucht.length)) {
    const ende = i + gesucht.length - 1;
    const r = document.createRange();
    r.setStart(knoten[i], stelle[i]);
    r.setEnd(knoten[ende], stelle[ende] + 1);
    funde.push(r);
  }
  return funde;
}
