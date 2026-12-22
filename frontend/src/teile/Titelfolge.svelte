<script lang="ts">
  // Blättern wie im Buch (Stöbern): die Titel in der Reihenfolge der Quelle als Liste in einem eigenen Rollfeld, die beim
  // Rollen in beide Richtungen nachlädt (HELF-541, Nutzer 22.12.2026: keine Seiten zum Weiterblättern, alles lädt von
  // selbst). Oben der Kolumnentitel wie im Wörterbuch: erster und letzter sichtbarer Titel. Was geladen ist, steht in
  // `stoebern.seite` (bleibt beim Wechsel der Seite erhalten); `erste` und `naechste` sind die Stellen davor und danach.
  import { seitenFehler } from "appkern-oberflaeche";
  import { tick } from "svelte";
  import { seiteHolen, stoebern, type Blatteintrag, type Buchseite } from "../lib/stoebern.svelte";

  let { gewaehlt, onwahl, onlesen }: { gewaehlt: string; onwahl: (pfad: string) => void; onlesen: (pfad: string) => void } = $props();

  /** so weit vor dem Rand lädt es schon nach, damit beim Rollen nichts stockt */
  const VORLAUF = "400px 0px";
  let feld = $state<HTMLDivElement>();
  let oben = $state<HTMLDivElement>();
  let unten = $state<HTMLDivElement>();
  let laedt = $state(false);
  let fehler = $state("");
  let kolumne = $state<[string, string]>(["", ""]);
  /** der Stand nach dem eigenen Nachladen: nur ein anderer ist neu aufgeschlagen */
  let nachgeladen: Buchseite | null = null;

  const seite = $derived(stoebern.seite);
  const eintraege = $derived(seite?.eintraege ?? []);

  function ohneDoppel(alt: Blatteintrag[], neu: Blatteintrag[]): Blatteintrag[] {
    const da = new Set(alt.map((e) => e.pfad));
    return neu.filter((e) => !da.has(e.pfad));
  }

  async function nachladen(richtung: "vor" | "zurueck"): Promise<void> {
    const s = stoebern.seite;
    if (!s || laedt || (richtung === "vor" ? s.naechste < 0 : s.erste <= 0)) return;
    laedt = true;
    try {
      const neu = await seiteHolen(stoebern.buch, richtung === "vor" ? { ab: s.naechste } : { bis: s.erste });
      if (stoebern.seite !== s) return;                      // inzwischen anderswo aufgeschlagen
      const dazu = ohneDoppel(s.eintraege, neu.eintraege);
      // nichts Neues oder die Stelle rückt nicht weiter: in dieser Richtung ist Schluss, was die Quelle auch meldet
      // (sonst fragte das Ende, solange es in Sicht ist, wieder und wieder dasselbe ab)
      const vorbei = !dazu.length || (richtung === "vor" ? neu.naechste >= 0 && neu.naechste <= s.naechste
                                                         : neu.erste >= s.erste);
      if (richtung === "vor") {
        stoebern.seite = { ...s, eintraege: [...s.eintraege, ...dazu], naechste: vorbei ? -1 : neu.naechste };
        nachgeladen = stoebern.seite;                       // als Proxy zurückgelesen, wie der Effekt ihn sieht
      } else {
        // davor eingefügt: die Stelle halten, die gerade zu sehen ist
        const hoehe = feld?.scrollHeight ?? 0;
        stoebern.seite = { ...s, eintraege: [...dazu, ...s.eintraege], erste: vorbei ? 0 : neu.erste };
        nachgeladen = stoebern.seite;
        await tick();
        if (feld) feld.scrollTop += feld.scrollHeight - hoehe;
      }
      fehler = "";
    } catch (f) {
      fehler = seitenFehler(f);
    } finally {
      laedt = false;
    }
  }

  // Anfang oder Ende in Sicht: nachladen. Nach jedem Laden neu beobachten: ein Beobachter meldet nur Wechsel, ein Rand,
  // der nach dem Laden noch in Sicht ist (kurze Liste), sonst nie wieder
  $effect(() => {
    void eintraege.length;
    void laedt;
    if (!feld || !oben || !unten || fehler) return;
    const beobachter = new IntersectionObserver((e) => {
      for (const x of e) if (x.isIntersecting) void nachladen(x.target === unten ? "vor" : "zurueck");
    }, { root: feld, rootMargin: VORLAUF });
    beobachter.observe(unten);
    beobachter.observe(oben);
    return () => beobachter.disconnect();
  });

  // neu aufgeschlagen (Zufallsfund, Buchstabe): den Fund mittig zeigen, einen Buchstaben oben
  $effect(() => {
    const s = seite;
    if (!s || !feld || s === nachgeladen) return;
    void tick().then(() => {
      if (!feld || stoebern.seite !== s) return;
      const ziel = s.hier ? feld.querySelector<HTMLElement>(`[data-pfad="${CSS.escape(s.hier)}"]`) : null;
      feld.scrollTop = ziel ? ziel.offsetTop - (feld.clientHeight - ziel.offsetHeight) / 2 : 0;
      kolumneSetzen();
    });
  });

  /** erster und letzter Titel, die gerade im Rollfeld zu sehen sind */
  function kolumneSetzen(): void {
    if (!feld) return;
    // der haftende Kolumnentitel deckt die obersten Zeilen: sichtbar ist, was unter ihm beginnt
    const kopf = feld.querySelector<HTMLElement>(".lauf")?.offsetHeight ?? 0;
    const von = feld.scrollTop + kopf, bis = feld.scrollTop + feld.clientHeight;
    const zeilen = [...feld.querySelectorAll<HTMLElement>("button[data-pfad]")];
    const erste = zeilen.find((z) => z.offsetTop + z.offsetHeight > von);
    const letzte = [...zeilen].reverse().find((z) => z.offsetTop < bis);
    kolumne = [erste?.dataset.titel ?? "", letzte?.dataset.titel ?? ""];
  }
  let geplant = false;
  function gerollt(): void {
    if (geplant) return;
    geplant = true;
    requestAnimationFrame(() => {
      geplant = false;
      kolumneSetzen();
    });
  }
  $effect(() => {
    void eintraege.length;
    void tick().then(kolumneSetzen);
  });
</script>

<div class="buchseite" bind:this={feld} onscroll={gerollt}>
  {#if eintraege.length}
    <div class="lauf"><span>{kolumne[0]}</span><span>{kolumne[1]}</span></div>
  {/if}
  <div class="rand" bind:this={oben}></div>
  {#each eintraege as e (e.pfad)}
    <button data-pfad={e.pfad} data-titel={e.titel} class:hier={e.pfad === gewaehlt} onclick={() => onwahl(e.pfad)}
            ondblclick={() => onlesen(e.pfad)}>{e.titel}{#if e.pfad === seite?.hier}<span class="art">Zufallsfund</span>{/if}</button>
  {/each}
  <div class="rand" bind:this={unten}></div>
  {#if !eintraege.length && !laedt && !fehler}
    <div class="buchseite-laedt">Diese Quelle hat hier keine Titel zum Blättern.</div>
  {/if}
  {#if fehler}
    <div class="buchseite-fehler"><i class="fa-solid fa-triangle-exclamation"></i>{fehler}
      <button class="knopf klein" onclick={() => (fehler = "")}><i class="fa-solid fa-rotate"></i>Erneut versuchen</button></div>
  {:else if laedt}
    <div class="buchseite-laedt"><i class="fa-solid fa-spinner fa-spin"></i>Lädt weitere …</div>
  {/if}
</div>
