<script lang="ts">
  // Schnellsuche im Artikel (HELF-537, Nutzer 21.12.2026: "Schnellsuche beim Tippen nur für den Bereich und für den
  // Artikel mit sofortiger Markierung, ohne den Text zu brechen"). Sucht schon beim Tippen, im aktuellen Abschnitt oder im
  // ganzen Artikel, und markiert über die Highlight-Schnittstelle des Browsers: der Text bleibt unberührt, nichts bricht
  // um oder verschiebt sich. Enter springt zum nächsten Treffer, Umschalt+Enter zum vorigen, Escape leert das Feld.
  import { treffer, type Bereich } from "../lib/schnellsuche";

  let { wurzel, abschnitt }: {
    /** der Artikeltext */
    wurzel: HTMLElement | undefined;
    /** Anker der Überschrift des aktuellen Abschnitts; leer heißt Einleitung */
    abschnitt: string;
  } = $props();

  let frage = $state("");
  let bereich = $state<Bereich>("artikel");
  let jetzt = $state(0);
  let funde = $state.raw<Range[]>([]);
  // den Abschnitt beim Tippen festhalten: springt die Suche weiter, wandert der aktuelle Abschnitt sonst mit
  let festerAbschnitt = $state("");

  const MARKE = "schnellsuche", MARKE_JETZT = "schnellsuche-jetzt";
  const kannMarkieren = typeof CSS !== "undefined" && "highlights" in CSS;

  function markieren(): void {
    if (!kannMarkieren) return;
    if (!funde.length) { CSS.highlights.delete(MARKE); CSS.highlights.delete(MARKE_JETZT); return; }
    CSS.highlights.set(MARKE, new Highlight(...funde));
    CSS.highlights.set(MARKE_JETZT, new Highlight(funde[jetzt]));
  }

  /** das nächste Element, das senkrecht rollt (Rollfeld der Seite, am Telefon der Inhalt der Schale) */
  function rollfeldVon(el: HTMLElement): HTMLElement | null {
    for (let e = el.parentElement; e; e = e.parentElement) {
      const s = getComputedStyle(e).overflowY;
      if ((s === "auto" || s === "scroll") && e.scrollHeight > e.clientHeight) return e;
    }
    return null;
  }

  function zeigen(): void {
    const r = funde[jetzt];
    if (!r || !wurzel) return;
    const feld = rollfeldVon(wurzel);
    if (!feld) return;
    const ort = r.getBoundingClientRect(), rahmen = feld.getBoundingClientRect();
    if (ort.top < rahmen.top + 60 || ort.bottom > rahmen.bottom - 60)
      feld.scrollBy({ top: ort.top - rahmen.top - feld.clientHeight / 3, behavior: "auto" });
  }

  function suchen(): void {
    if (!wurzel || frage.trim().length < 2) { funde = []; markieren(); return; }
    funde = treffer(wurzel, frage, bereich, festerAbschnitt);
    jetzt = 0;
    markieren();
    zeigen();
  }

  function weiter(schritt: number): void {
    if (!funde.length) return;
    jetzt = (jetzt + schritt + funde.length) % funde.length;
    markieren();
    zeigen();
  }

  function taste(e: KeyboardEvent): void {
    if (e.key === "Enter") { e.preventDefault(); weiter(e.shiftKey ? -1 : 1); }
    else if (e.key === "Escape") { e.preventDefault(); frage = ""; suchen(); }
  }

  function bereichWaehlen(b: Bereich): void {
    bereich = b;
    festerAbschnitt = abschnitt;
    suchen();
  }

  // neuer Artikel: alte Markierungen weg (die Bereiche zeigen auf Text, den es nicht mehr gibt)
  $effect(() => {
    void wurzel;
    return () => { if (kannMarkieren) { CSS.highlights.delete(MARKE); CSS.highlights.delete(MARKE_JETZT); } };
  });
</script>

<div class="schnellsuche" role="search">
  <label class="feld">
    <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
    <input type="search" placeholder={bereich === "abschnitt" ? "Im Abschnitt suchen" : "Im Artikel suchen"} bind:value={frage}
           aria-label="Im Artikel suchen" autocomplete="off" spellcheck="false"
           onfocus={() => (festerAbschnitt = abschnitt)} oninput={suchen} onkeydown={taste} />
    {#if frage.trim().length >= 2}
      <span class="zahl" aria-live="polite">{funde.length ? `${jetzt + 1}/${funde.length}` : "0"}</span>
    {/if}
  </label>
  <div class="zeile">
    <div class="umschalter" role="group" aria-label="Wo suchen">
      <button aria-pressed={bereich === "abschnitt"} onclick={() => bereichWaehlen("abschnitt")} title="Nur im aktuellen Abschnitt">Abschnitt</button>
      <button aria-pressed={bereich === "artikel"} onclick={() => bereichWaehlen("artikel")} title="Im ganzen Artikel">Artikel</button>
    </div>
    <button class="rund klein" disabled={funde.length < 2} onclick={() => weiter(-1)} title="Voriger Treffer (Umschalt+Enter)" aria-label="Voriger Treffer">
      <i class="fa-solid fa-chevron-up"></i></button>
    <button class="rund klein" disabled={funde.length < 2} onclick={() => weiter(1)} title="Nächster Treffer (Enter)" aria-label="Nächster Treffer">
      <i class="fa-solid fa-chevron-down"></i></button>
  </div>
</div>
