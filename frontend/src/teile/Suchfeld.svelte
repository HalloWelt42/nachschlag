<script lang="ts">
  // Suchfeld mit Vorschlägen beim Tippen (Entwurf teile/vorschlaege.html): oben Titel aus dem Index der Bücher,
  // darunter passende Stellen aus der Bedeutungssuche (nur, wenn sie antwortet). Pfeiltasten wählen, Enter öffnet;
  // ohne Wahl führt Enter zur Suche mit allen Treffern. `gross`: Form der Startseite und der Suchseite; `taste`: die
  // Taste / setzt die Schreibmarke hierher (das Feld im Kopf; ein großes Feld immer, dann tritt die Kopfsuche zurück).
  import { onMount, tick } from "svelte";
  import { geraet } from "appkern-oberflaeche";
  import { seitensuche } from "../lib/ansicht.svelte";
  import { sucheHolen, vorschlaegeHolen } from "../lib/schnittstelle";
  import { abschnittFuer, suchregeln, suchregelnLaden } from "../lib/suchregeln.svelte";
  import type { Treffer, Vorschlag } from "../lib/typen";
  import { buchName } from "../lib/bibliothek.svelte";
  import { kontextBuch } from "../lib/suchkontext";
  import { lesen, suchen } from "../lib/ziele";
  import Buchmarke from "./Buchmarke.svelte";
  import Sprechknopf from "./Sprechknopf.svelte";

  let { gross = false, taste = false, wert = "", platzhalter = "Begriff, Name oder eine Frage in eigenen Worten" }:
    { gross?: boolean; taste?: boolean; wert?: string; platzhalter?: string } = $props();

  const TITEL_WARTEN_MS = 120;
  const STELLEN_WARTEN_MS = 380;
  const STELLEN_AB_ZEICHEN = 4;

  let frage = $state("");
  let offen = $state(false);
  let gewaehlt = $state(-1);
  let titel = $state.raw<Vorschlag[]>([]);
  let stellen = $state.raw<Treffer[]>([]);
  let feld: HTMLInputElement;
  let titelUhr: ReturnType<typeof setTimeout> | undefined;
  let stellenUhr: ReturnType<typeof setTimeout> | undefined;
  let titelAbruf: AbortController | undefined;
  let stellenAbruf: AbortController | undefined;
  // läuft eine Abfrage (auch die Wartezeit davor): Laufbalken im Feld, "sucht" in der Liste (WIKI-92)
  let titelLaeuft = $state(false);
  let stellenLaeuft = $state(false);
  const laeuft = $derived(titelLaeuft || stellenLaeuft);

  $effect(() => {
    frage = wert;
  });

  // Im Buch: seine Treffer zuerst (ein Tipp auf die Marke sucht für diese Frage in allen gleich)
  let ohneKontext = $state(false);
  const kontext = $derived(ohneKontext ? "" : kontextBuch());
  // Wird das Feld schmal, steht statt Titel, Flagge und "zuerst" nur ein kurzes Label (Titel bis zum ersten Gedankenstrich
  // oder Doppelpunkt); alles Übrige nennt der Hinweis (HELF-537: "nur bei hover mehr infos")
  const kontextName = $derived(kontext ? buchName(kontext) : "");
  const kontextKurz = $derived(kontextName.split(/\s+[-\u2013\u2014:(]\s*|:\s+/)[0] || kontextName);
  $effect(() => {
    void kontextBuch();
    ohneKontext = false;                                  // neuer Ort: wieder mit seinem Buch
  });

  const eintraege = $derived([...titel.map((v) => ({ art: "titel" as const, v })), ...stellen.map((t) => ({ art: "stelle" as const, t }))]);

  function teile(text: string, suche: string): { text: string; treffer: boolean }[] {
    const s = suche.trim().toLowerCase();
    const i = s ? text.toLowerCase().indexOf(s) : -1;
    if (i < 0) return [{ text, treffer: false }];
    return [{ text: text.slice(0, i), treffer: false }, { text: text.slice(i, i + s.length), treffer: true },
            { text: text.slice(i + s.length), treffer: false }].filter((t) => t.text);
  }

  function eingabe() {
    gewaehlt = -1;
    offen = true;
    clearTimeout(titelUhr);
    clearTimeout(stellenUhr);
    const jetzt = frage.trim();
    if (!jetzt) {
      titelAbruf?.abort();
      stellenAbruf?.abort();
      titel = [];
      stellen = [];
      titelLaeuft = stellenLaeuft = false;
      return;
    }
    titelLaeuft = true;
    titelUhr = setTimeout(async () => {
      titelAbruf?.abort();
      const abruf = (titelAbruf = new AbortController());
      try {
        const vorschlaege = await vorschlaegeHolen(jetzt, [], 6, abruf.signal);
        // Titel aus dem Buch, in dem man ist, zuerst; sonst bleibt die Folge des Index
        titel = kontext ? [...vorschlaege.filter((v) => v.buch === kontext), ...vorschlaege.filter((v) => v.buch !== kontext)] : vorschlaege;
      } catch {
        /* abgebrochen oder ohne Antwort: die Liste bleibt, wie sie war */
      } finally {
        if (abruf === titelAbruf) titelLaeuft = false;   // nur die jüngste Abfrage beendet das Laufen
      }
    }, TITEL_WARTEN_MS);
    void suchregelnLaden();
    if (jetzt.length < STELLEN_AB_ZEICHEN || suchregeln.vorschlaege === "titel") {   // Einstellung: nur Titel (WIKI-79)
      stellenAbruf?.abort();
      stellen = [];
      stellenLaeuft = false;
      return;
    }
    stellenLaeuft = true;
    stellenUhr = setTimeout(async () => {
      stellenAbruf?.abort();
      const abruf = (stellenAbruf = new AbortController());
      try {
        let ergebnis = await sucheHolen(jetzt, { wege: "bedeutung", anzahl: 3 }, abruf.signal);
        // läuft die Bedeutungssuche noch, kommen ihre Stellen nach (WIKI-98); die Liste sagt solange "sucht"
        if (ergebnis.bedeutung_ausstehend) ergebnis = await sucheHolen(jetzt, { wege: "bedeutung", anzahl: 3, nachliefern: true }, abruf.signal);
        stellen = ergebnis.nur_index ? [] : ergebnis.treffer;
      } catch {
        if (!abruf.signal.aborted) stellen = [];
      } finally {
        if (abruf === stellenAbruf) stellenLaeuft = false;
      }
    }, STELLEN_WARTEN_MS);
  }

  function schliessen() {
    offen = false;
    gewaehlt = -1;
  }

  function oeffnen(i: number) {
    const e = eintraege[i];
    if (!e) return;
    const gesucht = frage.trim();
    schliessen();
    feld.blur();
    frage = wert;                     // das Feld zeigt wieder, was zur Seite gehört (im Kopf: nichts)
    if (e.art === "titel") {
      const [pfad, anker = ""] = (e.v.weiterleitung || e.v.pfad).split("#");
      lesen(e.v.buch, pfad, {}, anker);
    } else {
      lesen(e.t.buch, e.t.pfad, { frage: gesucht, abschnitt: abschnittFuer(e.t.abschnitt), weg: "bedeutung" });
    }
  }

  function alleTreffer() {
    const gesucht = frage.trim();
    if (!gesucht) return;
    schliessen();
    feld.blur();
    frage = wert;
    suchen(gesucht, kontext);
  }

  function tasten(e: KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      offen = true;
      const n = eintraege.length;
      if (n) gewaehlt = e.key === "ArrowDown" ? (gewaehlt + 1) % n : (gewaehlt - 1 + n) % n;
      // die gewählte Zeile bleibt sichtbar, auch wenn die Liste rollt (WIKI-84)
      void tick().then(() => document.querySelector(".vorschlaege .gewaehlt")?.scrollIntoView({ block: "nearest" }));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (gewaehlt >= 0) oeffnen(gewaehlt);
      else alleTreffer();
    } else if (e.key === "Escape") {
      schliessen();
    }
  }

  // ein großes Feld ist die Suche der Seite: die Kopfsuche tritt zurück, die Taste / gehört dann ihm (WIKI-90)
  onMount(() => {
    if (!gross) return;
    seitensuche.anzahl += 1;
    return () => { seitensuche.anzahl -= 1; };
  });

  onMount(() => {
    if (!taste && !gross) return;
    const schreibmarke = (e: KeyboardEvent) => {
      const ziel = e.target as HTMLElement | null;
      if (e.key !== "/" || ziel?.closest("input, textarea, [contenteditable]")) return;
      e.preventDefault();
      feld.focus();
      feld.select();
    };
    addEventListener("keydown", schreibmarke);
    return () => removeEventListener("keydown", schreibmarke);
  });
</script>

<div class="suchanker" class:grosssuche={gross} class:offen={offen && frage.trim()}>
  <label class="suchfeld" class:sucht={laeuft} aria-busy={laeuft}>
    <i class="fa-solid {laeuft ? 'fa-circle-notch fa-spin' : 'fa-magnifying-glass'}"></i>
    <input name="frage" bind:this={feld} bind:value={frage} type="search" placeholder={platzhalter} autocomplete="off" spellcheck="false"
           aria-label="Suchen" oninput={eingabe} onkeydown={tasten} onfocus={() => (offen = true)} onblur={schliessen} />
    {#if kontext}
      <button type="button" class="buchwahl mit-buch" title="{kontextName}: Treffer aus dieser Quelle zuerst; antippen: alle Quellen gleich"
              onmousedown={(e) => e.preventDefault()} onclick={() => (ohneKontext = true)}>
        <span class="lang"><Buchmarke kennung={kontext} symbol={false} /><span class="zuerst">zuerst</span></span><span class="kurz">{kontextKurz}</span><i
          class="fa-solid fa-xmark"></i></button>
    {:else}
      <span class="buchwahl" title="Gesucht wird in allen Quellen"><i class="fa-solid fa-book"></i>Alle Quellen</span>
    {/if}
    <!-- Spracheingabe (WIKI-42): der Text steht im Feld, wächst beim Sprechen; am Ende läuft die Suche, er bleibt änderbar -->
    <Sprechknopf titel="Frage sprechen" live={(t) => (frage = t)} fertig={(t) => { frage = t; alleTreffer(); }} />
    <!-- Kurzbefehl, sichtbar nur, solange das Feld leer und nicht aktiv ist: im Feld getippt ist / ein Suchbegriff
         (WIKI-93); unsichtbar statt entfernt, damit nichts verrutscht -->
    {#if (taste || gross) && !geraet.mobil}<kbd class:ruht={offen || !!frage} aria-hidden={offen || !!frage}
      title="Kurzbefehl: die Taste / setzt die Schreibmarke ins Suchfeld">/</kbd>{/if}
    <span class="suchlauf" aria-hidden="true"></span>
  </label>
  {#if offen && frage.trim()}
    <!-- Auswahl mit der Maus ohne den Fokus zu verlieren (sonst schließt das Feld vor dem Klick) -->
    <div class="vorschlaege" role="listbox" tabindex="-1" onmousedown={(e) => e.preventDefault()}>
      {#if titel.length}
        <div class="gruppe"><i class="fa-solid fa-book"></i>Artikel</div>
        {#each titel as v, i (v.buch + v.pfad)}
          <div class="vorschlag" class:gewaehlt={gewaehlt === i} role="option" aria-selected={gewaehlt === i} tabindex="-1"
               onclick={() => oeffnen(i)} onkeydown={() => {}} onmouseenter={() => (gewaehlt = i)}>
            <span class="ohne-bild"><i class="fa-solid {v.weiterleitung ? 'fa-share' : 'fa-file-lines'}"></i></span>
            <span>
              <span class="t">{#each teile(v.titel, frage) as t}{#if t.treffer}<em>{t.text}</em>{:else}{t.text}{/if}{/each}</span>
              <span class="u">{v.weiterleitung ? `führt zu ${v.weiterleitung.replace("#", ", Abschnitt ").replaceAll("_", " ")}`
                : v.kurztext || buchName(v.buch)}</span>
            </span>
            <span class="art">{v.weiterleitung ? "Weiterleitung" : "Artikel"}</span>
          </div>
        {/each}
      {/if}
      {#if stellen.length}
        <div class="gruppe"><i class="fa-solid fa-wand-magic-sparkles"></i>Passende Stellen<span class="weg">Bedeutung</span></div>
        {#each stellen as t, j (t.buch + t.pfad + t.abschnitt + j)}
          {@const i = titel.length + j}
          <div class="stelle" class:gewaehlt={gewaehlt === i} role="option" aria-selected={gewaehlt === i} tabindex="-1"
               onclick={() => oeffnen(i)} onkeydown={() => {}} onmouseenter={() => (gewaehlt = i)}>
            <span class="sym"><i class="fa-solid fa-paragraph"></i></span>
            <span><span class="ort"><b>{t.titel}</b>{t.abschnitt ? ` · ${t.abschnitt}` : ""}</span>
              <span class="satz">{@html t.ausschnitt}</span></span>
          </div>
        {/each}
      {/if}
      {#if stellenLaeuft && !stellen.length && titel.length}
        <div class="sucht-zeile"><i class="fa-solid fa-circle-notch fa-spin"></i>Sucht passende Stellen ...</div>
      {/if}
      {#if !titel.length && !stellen.length}
        {#if laeuft}<div class="sucht-zeile"><i class="fa-solid fa-circle-notch fa-spin"></i>Sucht in allen Quellen ...</div>
        {:else}<div class="leer">Kein Titel beginnt so. Enter sucht im Text aller Quellen.</div>{/if}
      {/if}
      <div class="fuss-zeile">
        <span><kbd>↑</kbd> <kbd>↓</kbd> wählen</span><span><kbd>Enter</kbd> öffnen</span><span><kbd>Esc</kbd> schließen</span>
        <span class="rechts" role="button" tabindex="-1" onclick={alleTreffer} onkeydown={() => {}}>Alle Treffer zeigen</span>
      </div>
    </div>
  {/if}
</div>
