<script lang="ts">
  // Kategorien (HELF-541, Entwurf Lesesaal Fassung 2): je Art ein Katalog der Artikel aller Bücher dieser Art, von selbst
  // eingeordnet (Job "Kategorien ordnen"). Oben die Arten, darunter die Oberkategorien mit ihren größten
  // Unterkategorien; eine Kategorie zeigt Pfad, Unterkategorien und die Artikel ihres ganzen Asts aus allen Büchern, mit
  // Filter je Buch. Unsicher Eingeordnetes ist ein Vorschlag: Passt oder Passt nicht gilt für das Buch über alle
  // Fassungen. Der Pfad: /kategorien/<art>/<kennung der Kategorie>.
  import { gehe, navigation, toast } from "appkern-oberflaeche";
  import { onMount } from "svelte";
  import { ART_NAME, ART_SYMBOL } from "../lib/arten";
  import { bibliothekLaden, buchName, zahl } from "../lib/bibliothek.svelte";
  import { katalogBaumHolen, katalogEntscheiden, katalogKategorieHolen, katalogStandHolen } from "../lib/schnittstelle";
  import type { Art, Katalogartikel, Katalogbaum, Kategorieansicht, Katalogstand } from "../lib/typen";
  import { lesenZiel } from "../lib/ziele";

  const SEITE = 50;
  /** so viele Unterkategorien zeigt eine Kategorie, bevor "weitere" den Rest aufklappt */
  const UNTER_ZUERST = 12;
  onMount(() => void bibliothekLaden());

  let stand = $state<Katalogstand | null>(null);
  let baum = $state<Katalogbaum | null>(null);
  let ansicht = $state<Kategorieansicht | null>(null);
  let fehler = $state("");
  let buch = $state("");
  let laedt = $state(false);
  let alleUnter = $state(false);

  const art = $derived((navigation.teile[0] ?? stand?.arten[0]?.art ?? "") as Art | "");
  const kennung = $derived(navigation.teile.slice(1).join("/"));
  const artStand = $derived(stand?.arten.find((a) => a.art === art));
  const kennungsweg = (k: string) => k.split("/").map(encodeURIComponent).join("/");
  const zu = (k = "") => gehe(`kategorien/${art}${k ? "/" + kennungsweg(k) : ""}`);

  async function standLaden(): Promise<void> {
    try {
      stand = await katalogStandHolen();
    } catch (f) {
      fehler = f instanceof Error ? f.message : String(f);
    }
  }
  onMount(() => void standLaden());

  // Übersicht oder Kategorie, sobald Art und Kennung feststehen; der Filter je Buch gilt nur in einer Kategorie
  $effect(() => {
    const a = art, k = kennung;
    if (!a) return;
    buch = "";
    alleUnter = false;
    void laden(a, k);
  });

  async function laden(a: Art, k: string, ab = 0, nurBuch = ""): Promise<void> {
    laedt = true;
    fehler = "";
    try {
      if (!k) {
        ansicht = null;
        baum = await katalogBaumHolen(a);
      } else {
        const neu = await katalogKategorieHolen(a, k, { buch: nurBuch, ab, anzahl: SEITE });
        ansicht = ab && ansicht ? { ...neu, artikel: [...ansicht.artikel, ...neu.artikel] } : neu;
      }
    } catch (f) {
      fehler = f instanceof Error ? f.message : String(f);
    } finally {
      laedt = false;
    }
  }

  function filtern(b: string): void {
    buch = b;
    if (art) void laden(art, kennung, 0, b);
  }

  async function entscheiden(a: Katalogartikel, urteil: "ja" | "nein"): Promise<void> {
    if (!art) return;
    try {
      await katalogEntscheiden(art, { buch: a.buch, pfad: a.pfad, kategorie: a.kategorie, urteil });
      toast(urteil === "ja" ? `"${a.titel}" bleibt in dieser Kategorie.` : `"${a.titel}" ist aus dieser Kategorie genommen.`, "gut");
      await Promise.all([laden(art, kennung, 0, buch), standLaden()]);
    } catch (f) {
      toast(`Nicht gespeichert: ${f instanceof Error ? f.message : String(f)}`, "warn");
    }
  }

  const zuletzt = (iso: string) => iso ? new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";

  $effect(() => {
    navigation.titel = ansicht?.name ?? (art ? ART_NAME[art] : "Kategorien");
  });
</script>

<div class="inhalt-stufe">
  <div class="rollfeld">
    <div class="katalog">
      {#if stand && stand.arten.length}
        <nav class="katalog-arten" aria-label="Arten">
          {#each stand.arten as a (a.art)}
            <a href="/kategorien/{a.art}" aria-current={a.art === art ? "true" : undefined} title="{ART_NAME[a.art]}: {zahl(a.artikel)} Artikel"
               onclick={(e) => { e.preventDefault(); gehe(`kategorien/${a.art}`); }}>
              <i class="fa-solid {ART_SYMBOL[a.art]}"></i><span>{ART_NAME[a.art]}</span><span class="zahl">{zahl(a.artikel)}</span></a>
          {/each}
        </nav>
      {:else if stand}
        <p class="leer-hinweis">Der Katalog entsteht von selbst, sobald ein Buch einen eigenen Index hat; der Job heißt Kategorien ordnen.
          {#if !stand.an}Er ist in den Einstellungen ausgeschaltet.{/if}</p>
      {/if}
      {#if fehler}<p class="fehlertext">{fehler}</p>{/if}

      {#if art && !kennung && baum && artStand}
        <p class="katalog-stand">
          <span><i class="fa-solid {stand?.laeuft ? 'fa-rotate fa-spin' : 'fa-circle-check'}"></i>
            <span class="zahl">{Math.round(100 * (1 - artStand.ohne / Math.max(1, artStand.artikel)))} %</span> eingeordnet{#if stand?.laeuft}, ordnet gerade{:else if artStand.zuletzt}, zuletzt {zuletzt(artStand.zuletzt)}{/if}</span>
          {#if artStand.ohne}<a href="/kategorien/{art}/ohne" onclick={(e) => { e.preventDefault(); zu("ohne"); }}>Ohne Einordnung <span class="zahl">{zahl(artStand.ohne)}</span></a>{/if}
          {#if artStand.vorschlaege}<a href="/kategorien/{art}/vorschlaege" onclick={(e) => { e.preventDefault(); zu("vorschlaege"); }}>Vorschläge <span class="zahl">{zahl(artStand.vorschlaege)}</span></a>{/if}
        </p>
        <div class="katalog-raster">
          {#each baum.ober as o (o.kennung)}
            <section class="katalog-ober">
              <h2><a href="/kategorien/{art}/{kennungsweg(o.kennung)}" onclick={(e) => { e.preventDefault(); zu(o.kennung); }}>
                <i class="fa-solid {o.symbol || 'fa-folder'}"></i><span title={o.name}>{o.name}</span></a><span class="zahl">{zahl(o.artikel)}</span></h2>
              <ul>
                {#each o.unter as u (u.kennung)}
                  <li><a href="/kategorien/{art}/{kennungsweg(u.kennung)}" onclick={(e) => { e.preventDefault(); zu(u.kennung); }}>
                    <span>{u.name}</span><span class="zahl">{zahl(u.artikel)}</span></a></li>
                {/each}
              </ul>
              {#if o.weitere}<a class="katalog-weitere" href="/kategorien/{art}/{kennungsweg(o.kennung)}"
                                onclick={(e) => { e.preventDefault(); zu(o.kennung); }}>{zahl(o.weitere)} weitere</a>{/if}
            </section>
          {/each}
        </div>
      {:else if art && kennung && ansicht}
        <ol class="katalog-pfad">
          <li><a href="/kategorien/{art}" onclick={(e) => { e.preventDefault(); zu(); }}>{ART_NAME[art]}</a></li>
          {#each ansicht.pfad as p, i (p.kennung)}
            <li aria-current={i === ansicht.pfad.length - 1 ? "page" : undefined}>
              <a href="/kategorien/{art}/{kennungsweg(p.kennung)}" onclick={(e) => { e.preventDefault(); zu(p.kennung); }}>{p.name}</a></li>
          {/each}
        </ol>
        {#if ansicht.unter.length}
          <ul class="katalog-unter">
            {#each alleUnter ? ansicht.unter : ansicht.unter.slice(0, UNTER_ZUERST) as u (u.kennung)}
              <li><a href="/kategorien/{art}/{kennungsweg(u.kennung)}" onclick={(e) => { e.preventDefault(); zu(u.kennung); }}>
                <span>{u.name}</span><span class="zahl">{zahl(u.artikel)}</span></a></li>
            {/each}
            {#if ansicht.unter.length > UNTER_ZUERST}
              <li><button class="katalog-weitere" onclick={() => (alleUnter = !alleUnter)}>{alleUnter ? "weniger" : `${zahl(ansicht.unter.length - UNTER_ZUERST)} weitere`}</button></li>
            {/if}
          </ul>
        {/if}
        <div class="katalog-listenkopf">
          <h2>Artikel <span class="zahl">{zahl(ansicht.gesamt)}</span></h2>
          {#if ansicht.buecher.length > 1 || buch}
            <div class="segment" role="group" aria-label="Buch">
              <button class:aktiv={!buch} onclick={() => filtern("")}>Alle <span class="zahl">{zahl(ansicht.buecher.reduce((s, b) => s + b.artikel, 0))}</span></button>
              {#each ansicht.buecher as b (b.buch)}
                <button class:aktiv={buch === b.buch} onclick={() => filtern(b.buch)}>{buchName(b.buch)} <span class="zahl">{zahl(b.artikel)}</span></button>
              {/each}
            </div>
          {/if}
        </div>
        <ol class="katalog-artikel">
          {#each ansicht.artikel as a (a.buch + "\n" + a.pfad)}
            <li class:unsicher={a.vorschlag}>
              <a class="katalog-titel" href="/{lesenZiel(a.buch, a.pfad)}" onclick={(e) => { e.preventDefault(); gehe(lesenZiel(a.buch, a.pfad)); }}>{a.titel}</a>
              <span class="katalog-meta">{buchName(a.buch)}{#if a.etikett} · {a.etikett}{/if}</span>
              {#if a.vorschlag}
                <span class="katalog-vorschlag">
                  <span class="katalog-marke" title="Unsicher eingeordnet ({Math.round(a.sicherheit * 100)} %): {a.herkunft === "wiki" ? "weiter Weg über die Kategorien des Wikis" : "nur ein Teil des Etiketts passte"}">Vorschlag</span>
                  <button class="knopf rund" title="Passt: bleibt in dieser Kategorie" aria-label="Passt" onclick={() => entscheiden(a, "ja")}><i class="fa-solid fa-check"></i></button>
                  <button class="knopf rund" title="Passt nicht: aus dieser Kategorie nehmen" aria-label="Passt nicht" onclick={() => entscheiden(a, "nein")}><i class="fa-solid fa-xmark"></i></button>
                </span>
              {/if}
            </li>
          {:else}
            {#if !laedt}<li class="leer-hinweis">Hier steht kein Artikel.</li>{/if}
          {/each}
        </ol>
        {#if ansicht.artikel.length < ansicht.gesamt}
          <div class="katalog-mehr"><button class="knopf" disabled={laedt}
            onclick={() => art && laden(art, kennung, ansicht?.artikel.length ?? 0, buch)}>Weitere {Math.min(SEITE, ansicht.gesamt - ansicht.artikel.length)}</button></div>
        {/if}
      {/if}
    </div>
  </div>
</div>
