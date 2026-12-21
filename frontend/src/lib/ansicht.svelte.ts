// Leseansicht je Gerät (WIKI-7; HELF-537, Entwurf 02 Lesesaal): A Standard mit Inhalt links und Randspalte rechts
// (Notizen, Recherche, Über diesen Artikel), C Fokus (nur der Artikel mit Bildern, Werkzeuge schwebend unten, Inhalt
// als Tafel). Die frühere Wissensleiste (B) ging in der Randspalte auf; eine gemerkte B gilt als Standard.
import type { Vorleseumfang } from "./mitlesen";

export type Leseansicht = "a" | "c";
export const ANSICHTEN: { wert: Leseansicht; titel: string }[] = [{ wert: "a", titel: "Standard" }, { wert: "c", titel: "Fokus" }];
const SCHLUESSEL = "nachschlag.leseansicht";

function gemerkt(): Leseansicht {
  try {
    const w = localStorage.getItem(SCHLUESSEL);
    return ANSICHTEN.some((a) => a.wert === w) ? (w as Leseansicht) : "a";
  } catch {
    return "a";
  }
}

export const leseansicht = $state({ wert: gemerkt() });

export function ansichtMerken(wert: string): void {
  if (!ANSICHTEN.some((a) => a.wert === wert)) return;
  leseansicht.wert = wert as Leseansicht;
  try {
    localStorage.setItem(SCHLUESSEL, wert);
  } catch {
    // ohne Speicher gilt die Wahl nur jetzt
  }
}

// Startseite je Gerät (WIKI-7, Entwürfe start-a und start-b): A mit der Suche in der Mitte, B wie ein Magazin mit dem
// Artikel für heute aus den eigenen Themen (die Suche steht dann nur im Kopf)
export type Startansicht = "a" | "b";
export const STARTANSICHTEN: { wert: Startansicht; titel: string }[] = [
  { wert: "a", titel: "Suche zuerst" }, { wert: "b", titel: "Magazin" }];
const START_SCHLUESSEL = "nachschlag.startansicht";

function gemerkterStart(): Startansicht {
  try {
    return localStorage.getItem(START_SCHLUESSEL) === "b" ? "b" : "a";
  } catch {
    return "a";
  }
}

export const startansicht = $state({ wert: gemerkterStart() });

export function startansichtMerken(wert: string): void {
  if (!STARTANSICHTEN.some((a) => a.wert === wert)) return;
  startansicht.wert = wert as Startansicht;
  try {
    localStorage.setItem(START_SCHLUESSEL, wert);
  } catch {
    // ohne Speicher gilt die Wahl nur jetzt
  }
}


// Große Suchfelder auf der Seite (Start "Suche zuerst", Suchseite, WIKI-90): solange eins da ist, entfällt die Suche im
// Kopf (sie wäre doppelt), und die Taste / setzt die Schreibmarke ins große Feld. Am Telefon hat der Kopf keine Suche.
export const seitensuche = $state({ anzahl: 0 });

// Was der Vorlese-Knopf liest, je Gerät (WIKI-102): der Abschnitt, in dem man liest, oder der ganze Artikel; eine
// Markierung liest die Leiste an der Markierung
export const VORLESEUMFAENGE: { wert: Vorleseumfang; titel: string }[] = [
  { wert: "abschnitt", titel: "Abschnitt" }, { wert: "alles", titel: "Ganzer Artikel" }];
const UMFANG_SCHLUESSEL = "nachschlag.vorleseumfang";

function umfangGemerkt(): Vorleseumfang {
  try {
    const w = localStorage.getItem(UMFANG_SCHLUESSEL);
    return VORLESEUMFAENGE.some((u) => u.wert === w) ? (w as Vorleseumfang) : "abschnitt";
  } catch {
    return "abschnitt";
  }
}

export const vorleseumfang = $state({ wert: umfangGemerkt() });

export function umfangMerken(wert: string): void {
  if (!VORLESEUMFAENGE.some((u) => u.wert === wert)) return;
  vorleseumfang.wert = wert as Vorleseumfang;
  try {
    localStorage.setItem(UMFANG_SCHLUESSEL, wert);
  } catch {
    // ohne Speicher gilt die Wahl nur jetzt
  }
}
