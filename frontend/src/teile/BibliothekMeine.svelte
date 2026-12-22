<script lang="ts">
  import { STAND_AM_ENDE } from "../lib/stand";
  // Reiter Meine Bücher der Bibliothek (WIKI-57, Entwurf 02 HELF-537): eine ruhige Liste, je Buch eine Zeile mit Art,
  // Artikeln, Größe, Abo und kleinen Labels; ein Klick öffnet das Buch, der Knopf Info zeigt daneben die Angaben. Hat eine Art von Buch
  // noch keinen eigenen Baustein, steht das sichtbar daran ("Eigene Ansicht fehlt", mit dem Erzeuger), und oben fasst ein
  // Band zusammen, für welche Erzeuger eine Ansicht fehlt: so sieht man, wo noch gebaut werden muss. Jedes Buch lässt
  // sich ganz löschen (kaputt oder nicht gewollt, WIKI-77), nach einer Rückfrage im Ablauf.
  import { gehe, Rueckfrage, seitenFehler } from "appkern-oberflaeche";
  import { bibliothek, bibliothekLaden, datum, zahl } from "../lib/bibliothek.svelte";
  import { groesse, lader, laderLaden, monat, ZUSTAND } from "../lib/buecherlader.svelte";
  import { abbestellen, abonnieren, bestandAbonnieren, buchLoeschen } from "../lib/schnittstelle";
  import { ART_NAME } from "../lib/arten";
  import { ordnen } from "../lib/buendel";
  import type { Buch } from "../lib/typen";
  import { lesen } from "../lib/ziele";
  import { bilderLabel, buchlabelsLaden } from "../lib/buchlabels.svelte";
  import { onMount } from "svelte";
  import Ladebalken from "./Ladebalken.svelte";
  import Sprachmarke from "./Sprachmarke.svelte";
  import Buchzeichen from "./Buchzeichen.svelte";
  import BedeutungAngaben from "./BedeutungAngaben.svelte";
  import { bedeutungLabel, einbettungLaden } from "../lib/einbettung.svelte";

  const ART = ART_NAME;

  /** Stamm einer Datei (Kennung ohne Stand), wie ihn der Bücherlader für Abos führt. */
  const stamm = (b: Buch) => b.kennung.replace(STAND_AM_ENDE, "");
  const abos = $derived(new Map((lader.stand?.abos ?? []).map((a) => [a.stamm, a])));
  const buecher = $derived([...bibliothek.buecher].sort((a, b) => Number(!!a.archiv) - Number(!!b.archiv)));
  const ohneAnsicht = $derived.by(() => {
    const je = new Map<string, Buch[]>();
    for (const b of bibliothek.buecher.filter((x) => !x.faehigkeiten.lesedesign && !x.archiv)) {
      const e = b.erzeuger.split(/[ ,]/)[0] || "unbekannt";
      je.set(e, [...(je.get(e) ?? []), b]);
    }
    return [...je.entries()];
  });
  const offen = $derived(lader.stand?.bereit ? bibliothek.buecher.filter((b) => !b.archiv && !abos.has(stamm(b))).length : 0);

  let fehler = $state("");
  let arbeitet = $state("");
  let loeschen = $state("");                         // Kennung des Buchs, dessen Löschen gerade gefragt wird
  let gemeldet = $state("");
  let gewaehlt = $state("");
  onMount(() => { void buchlabelsLaden(); void einbettungLaden(); });                         // Kennung des Buchs, dessen Angaben daneben stehen
  const gewaehltesBuch = $derived(bibliothek.buecher.find((b) => b.kennung === gewaehlt));

  interface Merkmal { name: string; symbol: string; an: boolean; hinweis: string }
  /** Was ein Buch kann, als kleine Labels an der Zeile und als Liste in den Angaben (eine Quelle für beide) */
  function merkmale(b: Buch): Merkmal[] {
    return [
      { name: b.faehigkeiten.lesedesign ? "Eigene Ansicht" : "Originalansicht", symbol: b.faehigkeiten.lesedesign ? "fa-book-open-reader" : "fa-person-digging",
        an: b.faehigkeiten.lesedesign, hinweis: b.faehigkeiten.lesedesign ? "gesetzt im Lesesaal" : `kein Baustein für ${b.erzeuger.split(/[ ,]/)[0] || "diesen Erzeuger"}, öffnet wie in der Quelle` },
      { name: "Volltext", symbol: "fa-magnifying-glass", an: b.faehigkeiten.volltext, hinweis: b.faehigkeiten.volltext ? "durchsuchbar im Wortlaut" : "kein Volltextindex" },
      { name: "Titel", symbol: "fa-heading", an: b.faehigkeiten.titelindex, hinweis: b.faehigkeiten.titelindex ? "Vorschläge beim Tippen" : "kein Titelindex" },
      { name: "Bilder", symbol: "fa-image", an: b.faehigkeiten.bilder, hinweis: b.faehigkeiten.bilder ? "Bilder im Buch" : "ohne Bilder" },
      ...((g) => (g ? [{ name: g.name, symbol: "fa-expand", an: true, hinweis: g.hinweis }] : []))(bilderLabel(b.kennung)),
      // Bedeutungssuche im Fundus (HELF-542): eingebettet, Anteil, wartet, ruht oder fehlt
      ...((l) => (l ? [{ name: l.name, symbol: l.an ? "fa-circle-nodes" : "fa-minus", an: l.an, hinweis: l.hinweis }] : []))(bedeutungLabel(b.kennung)),
    ];
  }

  async function loeschenBestaetigt(b: Buch) {
    await tun(b.kennung, async () => {
      const g = await buchLoeschen(b.kennung);
      gemeldet = `${b.titel} gelöscht, ${groesse(g.groesse)} frei${g.abo_beendet ? "; das Abo ist beendet" : ""}.`;
      loeschen = "";
      await bibliothekLaden(true);
    });
  }
  async function tun(schluessel: string, arbeit: () => Promise<unknown>) {
    arbeitet = schluessel;
    try {
      await arbeit();
      fehler = "";
      await laderLaden(true);
    } catch (f) {
      fehler = seitenFehler(f);
    } finally {
      arbeitet = "";
    }
  }
</script>

<div class="bibliothek bib-oben">
  <div class="ordnerzeile">
    <i class="fa-solid fa-folder-open"></i>
    <span>Bücher aus <code>{lader.stand?.platz?.ordner ?? "dem Ordner der Bibliothek"}</code>; neue Dateien erscheinen von selbst.</span>
    <span class="rechts">
      {#if lader.stand?.platz}<span>belegt <b class="zahl">{groesse(lader.stand.platz.buecher)}</b> · frei <b class="zahl">{groesse(lader.stand.platz.frei)}</b></span>{/if}
      {#if offen}<button class="knopf" disabled={!!arbeitet} onclick={() => tun("bestand", bestandAbonnieren)}
                         title="Jedes Buch hier abonnieren; neuere Fassungen laden dann von selbst">
        <i class="fa-solid fa-bell"></i>Alle {offen} abonnieren</button>{/if}
    </span>
  </div>
  {#if fehler}<div class="fehlertext">{fehler}</div>{/if}
  {#if gemeldet}<div class="fundband"><i class="fa-solid fa-check"></i><span>{gemeldet}</span>
    <button class="knopf still" title="Meldung schließen" aria-label="Meldung schließen" onclick={() => (gemeldet = "")}><i class="fa-solid fa-xmark"></i></button></div>{/if}
  {#if lader.stand && !lader.stand.bereit}
    <div class="fundband"><i class="fa-solid fa-circle-info"></i><span>Bücherlader aus: {lader.stand.grund}</span>
      <button class="knopf still" onclick={() => gehe("einstellungen/buecherlader")}>Einstellungen</button></div>
  {/if}
  {#if ohneAnsicht.length}
    <div class="fundband ansicht-fehlt"><i class="fa-solid fa-person-digging"></i>
      <span>Eigene Ansicht fehlt für {ohneAnsicht.reduce((s, [, l]) => s + l.length, 0)} {ohneAnsicht.reduce((s, [, l]) => s + l.length, 0) === 1 ? "Buch" : "Bücher"},
        sie öffnen in der Originalansicht: {ohneAnsicht.map(([e, l]) => `${e} (${l.map((b) => b.titel).join(", ")})`).join("; ")}</span></div>
  {/if}

{#snippet labels(b: Buch)}
  <span class="b-labels">
    {#each merkmale(b) as m (m.name)}<span class="b-label" class:fehlt={!m.an} title={m.hinweis}><i class="fa-solid {m.symbol}"></i>{m.name}</span>{/each}
  </span>
{/snippet}

{#snippet zeile(b: Buch, teil = false)}
  {@const abo = abos.get(stamm(b))}
  <!-- die ganze Zeile öffnet das Buch; Angaben, Abo und Löschen hinter dem Knopf Info (Entwurf 02, HELF-537) -->
  <div class="buchzeile" class:teil class:archiviert={!!b.archiv} class:gewaehlt={gewaehlt === b.kennung} role="row" tabindex="-1"
       onclick={(e) => { if (!(e.target as HTMLElement).closest(".b-info")) lesen(b.kennung, b.startseite); }}
       onkeydown={() => undefined}>
    <span class="b-zeichen" role="cell"><Buchzeichen buch={b} /></span>
    <span class="b-titel" role="cell">
      <button class="b-name" type="button" title="{b.titel} öffnen">{b.titel}</button><Sprachmarke kuerzel={b.sprache} />
      <span class="b-text">{b.beschreibung || ART[b.art]} · Stand {datum(b.stand)}{#if b.archiv} · im Archiv{/if}</span>
      {@render labels(b)}
      {#if abo?.zustand === "laedt"}<span class="b-laedt"><Ladebalken stamm={abo.stamm} /></span>{/if}
    </span>
    <span class="b-art" role="cell">{ART[b.art]}</span>
    <span class="b-zahl" role="cell" data-k="Artikel">{zahl(b.artikel)}</span>
    <span class="b-zahl" role="cell" data-k="Größe">{groesse(b.groesse)}</span>
    <span class="b-abo" role="cell">{#if abo}<span class="abo {ZUSTAND[abo.zustand].klasse}"><i class="fa-solid {ZUSTAND[abo.zustand].symbol}"></i>{ZUSTAND[abo.zustand].text}</span>
      {:else}<span class="abo aus"><i class="fa-solid fa-circle-minus"></i>kein Abo</span>{/if}</span>
    <button class="rund b-info" type="button" class:aktiv={gewaehlt === b.kennung} title="Angaben, Abo und Löschen" aria-label="Angaben zu {b.titel}"
            aria-pressed={gewaehlt === b.kennung} onclick={() => (gewaehlt = gewaehlt === b.kennung ? "" : b.kennung)}><i class="fa-solid fa-circle-info"></i></button>
  </div>
{/snippet}

{#snippet angaben(b: Buch)}
  {@const abo = abos.get(stamm(b))}
  <aside class="detail" aria-label="Angaben zu {b.titel}">
    <div class="detail-kopf"><h2>{b.titel}</h2>
      <button class="rund" type="button" title="Schließen" aria-label="Schließen" onclick={() => (gewaehlt = "")}><i class="fa-solid fa-xmark"></i></button></div>
    <p class="leise">{b.beschreibung || ART[b.art]}</p>
    <code class="b-datei">{b.kennung}.zim</code>
    <BedeutungAngaben kennung={b.kennung} />
    <dl class="werte">
      <dt>Artikel</dt><dd>{zahl(b.artikel)}</dd>
      <dt>Einträge</dt><dd>{zahl(b.eintraege)}</dd>
      <dt>Medien</dt><dd>{zahl(b.medien)}</dd>
      <dt>Größe</dt><dd>{groesse(b.groesse)}</dd>
      <dt>Stand</dt><dd>{datum(b.stand)}</dd>
      <dt>Art</dt><dd>{ART[b.art]}</dd>
      <dt>Erstellt mit</dt><dd>{b.erzeuger || "unbekannt"}</dd>
      <dt>Abo</dt><dd>{#if abo}{ZUSTAND[abo.zustand].text}{#if abo.zustand === "neuer_da"} ({monat(abo.neuester_stand)}){/if}{:else}kein Abo{/if}</dd>
      {#if b.archiv}<dt>Archiv</dt><dd>{b.archiv.grund === "ersetzt" ? "ersetzt durch eine neuere Fassung" : "im Archiv"}</dd>{/if}
    </dl>
    <h3 class="rand-titel">Funktionen</h3>
    <ul class="merkmale">
      {#each merkmale(b) as m (m.name)}<li class:aus={!m.an}><i class="fa-solid {m.an ? 'fa-check' : 'fa-minus'}"></i>{m.name}<span class="leise">{m.hinweis}</span></li>{/each}
    </ul>
    <div class="detail-knoepfe">
      <button class="knopf primaer" type="button" onclick={() => lesen(b.kennung, b.startseite)}><i class="fa-solid fa-book-open"></i>Öffnen</button>
      {#if lader.stand?.bereit && !b.archiv}
        {#if abo}
          <button class="knopf" type="button" disabled={!!arbeitet} title="Keine neuen Fassungen mehr laden; das Buch bleibt"
                  onclick={() => tun(b.kennung, () => abbestellen(abo.stamm))}><i class="fa-solid fa-bell-slash"></i>Abo beenden</button>
        {:else}
          <button class="knopf" type="button" disabled={!!arbeitet} title="Neuere Fassungen von selbst laden"
                  onclick={() => tun(b.kennung, () => abonnieren(stamm(b)))}><i class="fa-solid fa-bell"></i>Abonnieren</button>
        {/if}
      {/if}
      <button class="knopf" type="button" disabled={!!arbeitet} title="Das Buch ganz löschen (Datei, eigener Index)"
              onclick={() => (loeschen = b.kennung)}><i class="fa-solid fa-trash-can"></i>Löschen</button>
    </div>
    {#if loeschen === b.kennung}
      <Rueckfrage frage="{b.titel} ganz löschen?" knopf="Löschen" beschaeftigt={arbeitet === b.kennung}
                  hinweis="Die Datei {b.kennung}.zim ({groesse(b.groesse)}) und ihr eigener Index werden gelöscht; Merkzettel und Notizen bleiben. Ohne weitere Fassung endet das Abo; über den Katalog lässt sich das Buch wieder laden."
                  onabbrechen={() => (loeschen = "")} onja={() => loeschenBestaetigt(b)} />
    {/if}
  </aside>
{/snippet}

  <div class="liste-detail" class:mit-detail={!!gewaehltesBuch}>
    <div class="buchliste" role="table" aria-label="Meine Bücher">
      <div class="buchzeile buch-kopf" role="row"><span role="columnheader"></span><span role="columnheader">Buch</span><span role="columnheader">Art</span>
        <span role="columnheader" class="rechts">Artikel</span><span role="columnheader" class="rechts">Größe</span><span role="columnheader">Abo</span><span role="columnheader"></span></div>
      {#each ordnen(buecher) as e (e.art === "buch" ? e.buch.kennung : e.kennung)}
        {#if e.art === "buch"}{@render zeile(e.buch)}
        {:else}
          <!-- Bündel (WIKI-83): das Gesamtbuch zuerst, die Themen eingerückt darunter -->
          <div class="buendel-zeile" role="row"><i class="fa-solid fa-layer-group"></i><b>{e.titel}</b>
            <span class="leise">Paket aus {(e.gesamt ? 1 : 0) + e.themen.length} Dateien</span></div>
          {#if e.gesamt}{@render zeile(e.gesamt, true)}{/if}
          {#each e.themen as t (t.kennung)}{@render zeile(t, true)}{/each}
        {/if}
      {/each}
    </div>
    {#if gewaehltesBuch}{@render angaben(gewaehltesBuch)}{/if}
  </div>
  {#each bibliothek.fehler as f}<div class="fehlertext buchfehler">{f}</div>{/each}
</div>
