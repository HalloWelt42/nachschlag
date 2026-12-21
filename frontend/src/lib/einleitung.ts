// Infobox im Einleitungstext (HELF-537, Nutzer 21.12.2026: "in den ersten Text einbetten"): Der Artikel beginnt mit
// seinem ersten richtigen Absatz, darunter steht die Infobox (Bild zuoberst, dann die Angaben), danach geht der Text
// weiter. Nie seitlich schwebend. Die Infobox ist Teil des Textes, Markierungen und Vorlesen überspringen sie.

/** so viele Zeichen braucht ein Absatz, damit er als Einleitung zählt (Hinweise wie "Dieser Artikel behandelt" nicht) */
const EINLEITUNG_MINDESTENS = 80;

const roh = (s: string) => s.replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim();

function escapen(s: string): string {
  return s.replace(/[&<>"]/g, (z) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[z]!);
}

/** Markup der Infobox; `html` ist vom Baustein gesäubert */
export function infobox(titel: string, html: string, code: boolean): string {
  return `<aside class="steckbrief"><div class="steckbrief-kopf${code ? " code-titel" : ""}">${escapen(titel)}</div>${html}</aside>`;
}

/** Text des Artikels mit der Infobox hinter dem ersten Absatz der Einleitung; ohne solchen Absatz steht sie vorn */
export function mitInfobox(text: string, kasten: string): string {
  const absatz = /<p[\s>][\s\S]*?<\/p>/g;
  for (let m = absatz.exec(text); m; m = absatz.exec(text)) {
    // eine Überschrift davor heißt: die Einleitung ist vorbei
    if (/<h[2-6][\s>]/.test(text.slice(0, m.index))) break;
    if (roh(m[0]).length >= EINLEITUNG_MINDESTENS) {
      const ende = m.index + m[0].length;
      return text.slice(0, ende) + kasten + text.slice(ende);
    }
  }
  return kasten + text;
}
