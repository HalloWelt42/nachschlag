// Der Text einer Notiz vom ersten Anschlag bis auf den Server (WIKI-115, WIKI-116). Ein Entwurf gehört zu genau einer
// Notiz und lebt unabhängig vom Editor, der ihn zeigt:
//
// - Gespeichert wird der Reihe nach, nie zweimal zugleich: das erste Speichern legt die Notiz an, alle weiteren ändern
//   sie. Die Kennung steht vorher fest, darum legt auch ein Versuch, dessen Antwort verloren ging, nichts doppelt an.
// - Was nicht gespeichert werden konnte, bleibt hier stehen und wird nachgeholt. Wer dieselbe Notiz wieder öffnet,
//   bekommt über `Notizentwuerfe.zu` denselben Entwurf mit seinem Text zurück.
import type { Notiz, NotizNeu } from "./meins.svelte";

export interface Notizwege {
  anlegen(neu: NotizNeu): Promise<unknown>;
  aendern(id: string, text: string): Promise<unknown>;
  loeschen(id: string): Promise<unknown>;
  /** Grund für Menschen; `nochmal`: ein späterer Versuch kann gelingen (keine Verbindung, Server gestört). */
  fehler(f: unknown): { text: string; nochmal: boolean };
}

const SPEICHERN_NACH_MS = 700;
const NACHHOLEN_NACH_MS = 10_000;

export class Notizentwurf {
  text = $state("");
  id = $state("");                       // leer, solange es die Notiz auf dem Server nicht gibt
  speichert = $state(false);
  gespeichertUm = $state(0);
  fehler = $state("");
  readonly vorlage: NotizNeu | null;

  #wege: Notizwege;
  #gemeldet: (e: Notizentwurf) => void;
  #kennung: string | undefined;
  #gesichert: string;                    // der Text, wie ihn der Server kennt
  #laeuft: Promise<boolean> | null = null;
  #wecker: ReturnType<typeof setTimeout> | undefined;
  #verworfen = false;
  #noetig = false;                       // auch ohne Text anlegen

  constructor(notiz: Notiz | null, vorlage: NotizNeu | null, wege: Notizwege, gemeldet: (e: Notizentwurf) => void = () => {}) {
    this.vorlage = vorlage;
    this.id = notiz?.id ?? "";
    this.text = notiz?.text ?? vorlage?.text ?? "";
    this.#gesichert = this.text;
    this.#kennung = globalThis.crypto?.randomUUID?.();
    this.#wege = wege;
    this.#gemeldet = gemeldet;
  }

  /** Steht hier Text, den der Server noch nicht hat? */
  get offen(): boolean {
    return !this.#verworfen && this.text !== this.#gesichert && (this.id !== "" || this.text.trim() !== "");
  }

  /** Der Text hat sich geändert: gleich danach speichern. */
  geaendert(): void {
    this.#gemeldet(this);
    this.#spaeter(SPEICHERN_NACH_MS);
  }

  /** Alles speichern, was aussteht, auch was währenddessen dazukommt. True: der Server hat alles. */
  sichern(): Promise<boolean> {
    clearTimeout(this.#wecker);
    this.#laeuft ??= this.#derReiheNach().finally(() => {
      this.#laeuft = null;
      this.#gemeldet(this);
    });
    return this.#laeuft;
  }

  /** Die Notiz auf jeden Fall anlegen, auch ohne Text (ein Bild braucht sie); gibt ihre Kennung zurück, leer: ging nicht. */
  async anlegen(): Promise<string> {
    this.#noetig = true;
    await this.sichern();
    this.#noetig = false;
    return this.id;
  }

  /** Die Notiz löschen; ein Speichern, das noch läuft, wird abgewartet, sonst käme sie danach zurück. */
  async loeschen(): Promise<void> {
    clearTimeout(this.#wecker);
    this.#verworfen = true;
    await this.#laeuft;
    try {
      if (this.id) await this.#wege.loeschen(this.id);
      this.#gemeldet(this);
    } catch (f) {
      this.#verworfen = false;
      this.fehler = this.#wege.fehler(f).text;
      throw f;
    }
  }

  #spaeter(ms: number): void {
    clearTimeout(this.#wecker);
    this.#wecker = setTimeout(() => void this.sichern(), ms);
  }

  async #derReiheNach(): Promise<boolean> {
    while (this.offen || (this.#noetig && !this.id && !this.#verworfen)) if (!(await this.#einmal(this.text))) return false;
    return true;
  }

  async #einmal(inhalt: string): Promise<boolean> {
    this.speichert = true;
    try {
      if (this.id) await this.#wege.aendern(this.id, inhalt);
      else if (this.vorlage) {
        const neu = await this.#wege.anlegen({ ...this.vorlage, id: this.#kennung, text: inhalt }) as Notiz;
        this.id = neu.id;
      }
      this.#gesichert = inhalt;
      this.gespeichertUm = Date.now();
      this.fehler = "";
      return true;
    } catch (f) {
      const grund = this.#wege.fehler(f);
      this.fehler = grund.text;
      if (grund.nochmal) this.#spaeter(NACHHOLEN_NACH_MS);
      return false;
    } finally {
      this.speichert = false;
    }
  }
}

/** Die Entwürfe der App; gehalten wird jeder, solange er etwas hat, das der Server noch nicht kennt. */
export class Notizentwuerfe {
  #offene = new Set<Notizentwurf>();
  #wege: Notizwege;
  #stand: (offen: boolean) => void;

  /** `stand`: ob gerade etwas ungespeichert ist (dann lädt sich die App nicht von selbst neu). */
  constructor(wege: Notizwege, stand: (offen: boolean) => void = () => {}) {
    this.#wege = wege;
    this.#stand = stand;
  }

  /** Der Entwurf zu einer Notiz oder zu einer neuen: der ungespeicherte von vorhin, sonst ein frischer. */
  zu(notiz: Notiz | null, vorlage: NotizNeu | null): Notizentwurf {
    for (const e of this.#offene) {
      if (notiz ? e.id === notiz.id : !!vorlage && !e.id && gleicheStelle(e.vorlage, vorlage)) return e;
    }
    return new Notizentwurf(notiz, vorlage, this.#wege, (e) => this.#merken(e));
  }

  #merken(e: Notizentwurf): void {
    if (e.offen) this.#offene.add(e);
    else this.#offene.delete(e);
    this.#stand(this.#offene.size > 0);
  }
}

function gleicheStelle(a: NotizNeu | null, b: NotizNeu): boolean {
  return !!a && a.buch === b.buch && a.pfad === b.pfad && a.zitat === b.zitat && a.davor === b.davor;
}
