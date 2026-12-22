<script lang="ts">
  // Abschnitt "Bedeutungssuche" in den Angaben eines Buchs (HELF-542 Stufe 6, Entwurf 03): Schalter An, Ruht, Aus; der
  // Stand der Einbettung; die Reihe der Bücher zum Umsortieren. Vor jedem Wechsel stehen die Folgen aus der Vorschau des
  // Fundus da; was Eingebettetes entfernt, löst erst Gedrückthalten aus (das Zeichen der Vorschau gilt einmal, zehn Minuten).
  import { HaltenTaste, seitenFehler } from "appkern-oberflaeche";
  import { groesse } from "../lib/buecherlader.svelte";
  import {
    einbettung, einbettungVon, prozent, reihe, schalten, uebernehmen, uhrzeit, verschieben, vorschauHolen,
    type Vorschau, type Wohin, type Zustand,
  } from "../lib/einbettung.svelte";

  let { kennung }: { kennung: string } = $props();

  const e = $derived(einbettungVon(kennung));
  const plaetze = $derived(reihe());
  const zahl = (n: number | null | undefined) => (n ?? 0).toLocaleString("de-DE");
  const ZUSTAENDE: { wert: Zustand; titel: string }[] = [{ wert: "an", titel: "An" }, { wert: "ruht", titel: "Ruht" }, { wert: "aus", titel: "Aus" }];
  const LAUF: Record<string, string> = {
    rechnet: "Wird gerade eingebettet", zurueckgestellt: "Zurückgestellt", fertig: "Fertig eingebettet", angehalten: "Angehalten",
  };
  const TUN: Record<Zustand, string> = { an: "Einschalten", ruht: "Ruhen lassen", aus: "Ausschalten" };

  let vorschau = $state<Vorschau | null>(null);
  let wunsch = $state<{ zustand?: Zustand; uebernehmen?: string } | null>(null);
  let laedt = $state(false);
  let fehler = $state("");

  // eine Vorschau gilt für ein Buch: wechselt das Buch, ist sie weg
  $effect(() => { void kennung; vorschau = null; wunsch = null; fehler = ""; });

  const aktuell = $derived(e?.fassungen.find((f) => f.zustand === "laeuft") ?? e?.fassungen[0] ?? null);
  const gestoppt = $derived(e?.fassungen.find((f) => f.zustand === "gestoppt") ?? null);
  const fassungsname = (f: string) => (e ? f.replace(`${e.buch}_`, "") : f);

  function dauer(s: number | null): string {
    if (s === null) return "";
    const min = Math.max(1, Math.round(s / 60));
    return min < 60 ? `etwa ${min} Min` : `etwa ${Math.floor(min / 60)} Std ${min % 60} Min`;
  }

  async function fragen(w: { zustand?: Zustand; uebernehmen?: string }) {
    if (!e || laedt) return;
    if (w.zustand === e.zustand) { vorschau = null; wunsch = null; return; }
    wunsch = w; vorschau = null; fehler = ""; laedt = true;
    try {
      vorschau = await vorschauHolen(e.buch, w);
    } catch (f) {
      fehler = seitenFehler(f); wunsch = null;
    } finally {
      laedt = false;
    }
  }

  async function ausfuehren() {
    if (!e || !vorschau || !wunsch) return;
    laedt = true; fehler = "";
    try {
      if (wunsch.uebernehmen) await uebernehmen(e.buch, wunsch.uebernehmen, vorschau.bestaetigung);
      else if (wunsch.zustand) await schalten(e.buch, wunsch.zustand, vorschau.bestaetigung);
      vorschau = null; wunsch = null;
    } catch (f) {
      fehler = seitenFehler(f);
    } finally {
      laedt = false;
    }
  }

  async function schieben(wohin: Wohin) {
    if (!e || laedt) return;
    laedt = true; fehler = "";
    try { await verschieben(e.buch, wohin); } catch (f) { fehler = seitenFehler(f); } finally { laedt = false; }
  }

  const frage = $derived(!vorschau || !e ? "" : wunsch?.uebernehmen
    ? `Fassung ${fassungsname(wunsch.uebernehmen)} trotzdem übernehmen?`
    : wunsch?.zustand === "aus" ? `${e.titel} aus der Bedeutungssuche nehmen?`
    : wunsch?.zustand === "an" ? `${e.titel} in die Bedeutungssuche aufnehmen?` : `${e.titel} ruhen lassen?`);
</script>

{#if einbettung.stand?.eingestellt}
  <div class="bed-teil">
    <h3 class="rand-titel">Bedeutungssuche</h3>
    {#if !einbettung.stand.erreichbar}
      <p class="leise">Der Fundus antwortet nicht ({einbettung.stand.meldung}). Ohne ihn sucht Nachschlag nur im Wortlaut.</p>
    {:else if !e}
      <p class="leise">Der Fundus kennt dieses Buch noch nicht. Er sieht neue Bücher der Bibliothek beim nächsten Abgleich.</p>
    {:else}
      <div class="bed">
        {#if einbettung.stand.meldung}<span class="bed-hinweis">{einbettung.stand.meldung}</span>{/if}
        <div class="segment" role="radiogroup" aria-label="Bedeutungssuche">
          {#each ZUSTAENDE as z (z.wert)}
            <button type="button" role="radio" aria-checked={(wunsch?.zustand ?? e.zustand) === z.wert} disabled={laedt}
                    class:aktiv={(wunsch?.zustand ?? e.zustand) === z.wert} onclick={() => fragen({ zustand: z.wert })}>{z.titel}</button>
          {/each}
        </div>

        {#if vorschau && wunsch}
          <div class="bed-folgen" role="alertdialog" aria-label={frage}>
            <b>{frage}</b>
            {#if !vorschau.moeglich}<p class="fehlertext">{vorschau.grund}</p>{/if}
            {#if vorschau.folgen.length}<ul>{#each vorschau.folgen as f (f)}<li>{f}</li>{/each}</ul>{/if}
            <dl class="werte">
              {#if vorschau.sammlung}<dt>Sammlung</dt><dd>{vorschau.sammlung}</dd>{/if}
              {#if vorschau.collection}<dt>Collection</dt><dd>{vorschau.collection}</dd>{/if}
              {#if vorschau.artikel !== null}<dt>Artikel</dt><dd>{zahl(vorschau.artikel)}</dd>{/if}
              {#if vorschau.abschnitte !== null}<dt>Abschnitte</dt><dd>{vorschau.geschaetzt ? "etwa " : ""}{zahl(vorschau.abschnitte)}{vorschau.geschaetzt ? " (geschätzt)" : ""}</dd>{/if}
              {#if vorschau.groesse_bytes !== null}<dt>{wunsch.zustand === "aus" ? "Platz frei" : "Platz"}</dt>
                <dd>{groesse(vorschau.groesse_bytes)}{vorschau.frei_gb !== null ? ` · frei ${zahl(Math.round(vorschau.frei_gb))} GB` : ""}</dd>{/if}
              {#if vorschau.rechenzeit_s !== null}<dt>{wunsch.zustand === "aus" ? "Neu rechnen" : "Rechenzeit"}</dt><dd>{dauer(vorschau.rechenzeit_s)}</dd>{/if}
            </dl>
            <div class="bed-knoepfe">
              <button class="knopf still" type="button" disabled={laedt} onclick={() => { vorschau = null; wunsch = null; }}>Abbrechen</button>
              {#if vorschau.moeglich}
                {#if vorschau.bestaetigung}
                  <HaltenTaste klasse="knopf gefahr" titel="Gedrückt halten, bis die Fläche voll ist" gesperrt={laedt} onausgeloest={ausfuehren}>
                    <i class="fa-solid fa-trash-can"></i>Halten: endgültig {wunsch.uebernehmen ? "übernehmen" : "entfernen"}
                  </HaltenTaste>
                {:else}
                  <button class="knopf primaer" type="button" disabled={laedt} onclick={ausfuehren}>
                    <i class="fa-solid {laedt ? 'fa-circle-notch fa-spin' : 'fa-circle-nodes'}"></i>{wunsch.uebernehmen ? "Übernehmen" : TUN[wunsch.zustand ?? "an"]}</button>
                {/if}
              {/if}
            </div>
            {#if vorschau.gilt_bis}<span class="bed-hinweis">Die Vorschau gilt bis {uhrzeit(vorschau.gilt_bis)}. Danach fragt Nachschlag den Fundus neu.</span>{/if}
          </div>
        {:else if e.zustand !== "aus"}
          <div class="bed-zeile">
            <span>{e.lauf === "wartet" ? `Wartet auf Platz ${e.platz} der Reihe` : (LAUF[e.lauf] ?? (e.zustand === "ruht" ? "Ruht" : ""))}</span>
            {#if e.ende && e.lauf !== "fertig"}<span class="leise">fertig etwa <span class="zahl">{uhrzeit(e.ende)}</span></span>{/if}
          </div>
          <div class="bed-balken" role="progressbar" aria-label="Eingebettet" aria-valuenow={Math.floor((e.anteil ?? 0) * 100)}
               aria-valuemin={0} aria-valuemax={100} title="{prozent(e.anteil)} eingebettet"><span style:width="{(e.anteil ?? 0) * 100}%"></span></div>
          <dl class="werte">
            {#if aktuell}
              <dt>Fassung</dt><dd><span class="zahl">{fassungsname(aktuell.fassung)}</span>{#if aktuell.zustand === "laeuft" && aktuell.artikel}
                · zugeführt <span class="zahl">{zahl(aktuell.zugefuehrt)}</span> von <span class="zahl">{zahl(aktuell.artikel)}</span> Artikeln{/if}</dd>
              <dt>Eingebettet</dt><dd><span class="zahl">{zahl(aktuell.eingebettet)}</span> von <span class="zahl">{zahl(aktuell.abschnitte)}</span> Abschnitten</dd>
            {/if}
            {#if e.ort}<dt>Speicher</dt><dd>{e.ort.speicher === "klein" ? "klein" : "groß"}{e.form ? ` · ${e.form}` : ""}{e.groesse_bytes ? ` · ${groesse(e.groesse_bytes)}` : ""}</dd>{/if}
          </dl>
          {#if gestoppt}
            <div class="bed-zeile">
              <span class="fehlt"><i class="fa-solid fa-hand"></i>Fassung {fassungsname(gestoppt.fassung)} angehalten: zu viel hätte sich geändert</span>
              <button class="knopf still" type="button" disabled={laedt} onclick={() => fragen({ uebernehmen: gestoppt.fassung })}>Prüfen und übernehmen</button>
            </div>
          {/if}
        {/if}

        {#if e.platz !== null && !vorschau}
          <h3 class="rand-titel">Reihe der Bücher</h3>
          <ol class="bed-reihe">
            {#each plaetze as p (p.buch)}
              <li class:dieses={p.buch === e.buch}><span class="nr">{p.platz}</span><span>{p.titel}</span>
                <span class="st">{p.lauf === "fertig" ? "fertig" : p.lauf === "rechnet" ? "rechnet" : p.zustand === "ruht" ? "ruht" : "wartet"} {prozent(p.anteil)}</span></li>
            {/each}
          </ol>
          <div class="bed-knoepfe">
            <button class="knopf still" type="button" title="An den Anfang der Reihe" disabled={laedt || !e.verschiebbar || e.platz === 1} onclick={() => schieben("vorn")}><i class="fa-solid fa-angles-up"></i>Nach vorn</button>
            <button class="knopf still" type="button" title="Einen Platz nach vorn" disabled={laedt || !e.verschiebbar || e.platz === 1} onclick={() => schieben("vor")}><i class="fa-solid fa-angle-up"></i>Vor</button>
            <button class="knopf still" type="button" title="Einen Platz nach hinten" disabled={laedt || !e.verschiebbar || e.platz === plaetze.length} onclick={() => schieben("zurueck")}><i class="fa-solid fa-angle-down"></i>Zurück</button>
            <button class="knopf still" type="button" title="Ans Ende der Reihe" disabled={laedt || !e.verschiebbar || e.platz === plaetze.length} onclick={() => schieben("ende")}><i class="fa-solid fa-angles-down"></i>Ans Ende</button>
          </div>
          <span class="bed-hinweis">{e.verschiebbar ? "" : "Umsortieren geht, sobald der Fundus die Quellen der Bücher nennt. "}Die anderen
            Quellen des Fundus stehen in seinem Steuerstand.</span>
        {/if}
        {#if fehler}<p class="fehlertext">{fehler}</p>{/if}
      </div>
    {/if}
  </div>
{/if}
