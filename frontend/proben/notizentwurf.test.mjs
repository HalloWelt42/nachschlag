// WIKI-115, WIKI-116: der Text einer Notiz geht nicht verloren und legt nichts doppelt an.
import assert from "node:assert/strict";
import test from "node:test";
import { laden } from "./laden.mjs";

const { Notizentwuerfe } = await laden("/src/lib/notizentwurf.svelte.ts");
const VORLAGE = { buch: "wp", pfad: "Saturn", titel: "Saturn", bild: "", abschnitt: "", zitat: "", davor: "", text: "" };

/** Ein Server, dessen Antworten die Probe einzeln freigibt. */
function server() {
  const s = { notizen: new Map(), aufrufe: [], wartend: [], offen: false, zugleich: 0, hoechstens: 0 };
  const weg = (art, tun) => (...werte) => new Promise((ja, nein) => {
    s.aufrufe.push([art, ...werte]);
    s.hoechstens = Math.max(s.hoechstens, ++s.zugleich);
    s.wartend.push((fehler) => { s.zugleich -= 1; if (fehler) nein(fehler); else ja(tun(...werte)); });
  });
  s.wege = {
    anlegen: weg("anlegen", (n) => { const id = n.id; s.notizen.set(id, n.text); return { ...n, id }; }),
    aendern: weg("aendern", (id, text) => { s.notizen.set(id, text); return { id, text }; }),
    loeschen: weg("loeschen", (id) => s.notizen.delete(id)),
    fehler: (f) => ({ text: f.message, nochmal: false }),
  };
  s.antworten = async (fehler) => { s.wartend.shift()(fehler); await new Promise((r) => setTimeout(r)); };
  s.liste = new Notizentwuerfe(s.wege, (offen) => (s.offen = offen));
  return s;
}
const tippen = (e, text) => { e.text = text; e.geaendert(); };

test("langsames Anlegen und Weitertippen ergeben eine Notiz mit dem letzten Text", async () => {
  const s = server(), e = s.liste.zu(null, VORLAGE);
  tippen(e, "R");
  const erst = e.sichern();
  tippen(e, "Ringe");
  const dann = e.sichern();                       // zweites Speichern, bevor das Anlegen geantwortet hat
  assert.equal(s.aufrufe.length, 1);
  await s.antworten();
  await s.antworten();
  assert.deepEqual([await erst, await dann], [true, true]);
  assert.deepEqual(s.aufrufe.map((a) => a[0]), ["anlegen", "aendern"]);
  assert.deepEqual([...s.notizen.values()], ["Ringe"]);
  assert.equal(s.hoechstens, 1);
  assert.equal(s.offen, false);
});

test("Schließen wartet auf das laufende Speichern", async () => {
  const s = server(), e = s.liste.zu({ id: "a", text: "alt" }, null);
  tippen(e, "neu");
  let zu = false;
  const schliessen = e.sichern().then(() => (zu = true));
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(zu, false);
  await s.antworten();
  await schliessen;
  assert.equal(s.notizen.get("a"), "neu");
});

test("nach einem Fehler steht der Text beim Wiederöffnen da und lässt sich speichern", async () => {
  for (const [notiz, vorlage] of [[{ id: "a", text: "alt" }, null], [null, VORLAGE]]) {
    const s = server(), e = s.liste.zu(notiz, vorlage);
    tippen(e, "wichtig");
    const p = e.sichern();
    await s.antworten(new Error("weg"));
    assert.equal(await p, false);
    assert.equal(e.fehler, "weg");
    assert.equal(s.offen, true);
    const wieder = s.liste.zu(notiz, vorlage && { ...vorlage });
    assert.equal(wieder.text, "wichtig");
    const q = wieder.sichern();
    await s.antworten();
    assert.equal(await q, true);
    assert.equal(wieder.fehler, "");
    assert.deepEqual([...s.notizen.values()], ["wichtig"]);
    assert.equal(s.offen, false);
  }
});

test("ein wiederholtes Anlegen nennt dieselbe Kennung", async () => {
  const s = server(), e = s.liste.zu(null, VORLAGE);
  tippen(e, "eins");
  const p = e.sichern();
  await s.antworten(new Error("Zeit"));
  await p;
  const q = e.sichern();
  await s.antworten();
  await q;
  assert.equal(s.aufrufe[0][1].id, s.aufrufe[1][1].id);
  assert.ok(s.aufrufe[0][1].id);
});

test("die Antwort einer anderen Notiz ändert den Entwurf nicht", async () => {
  const s = server(), a = s.liste.zu(null, VORLAGE), b = s.liste.zu({ id: "b", text: "B" }, null);
  tippen(a, "A");
  const p = a.sichern();
  await s.antworten();
  await p;
  assert.deepEqual([b.id, b.text], ["b", "B"]);
  assert.notEqual(a.id, "b");
});

test("ein Bild legt die Notiz ohne Text an, zugleich nur einmal", async () => {
  const s = server(), e = s.liste.zu(null, VORLAGE);
  const p = Promise.all([e.anlegen(), e.anlegen()]);
  await s.antworten();
  const [x, y] = await p;
  assert.equal(x, y);
  assert.equal(s.aufrufe.length, 1);
});

test("Löschen wartet auf das Speichern, danach kommt nichts zurück", async () => {
  const s = server(), e = s.liste.zu({ id: "a", text: "alt" }, null);
  tippen(e, "neu");
  void e.sichern();
  const weg = e.loeschen();
  tippen(e, "noch mehr");
  await s.antworten();
  await s.antworten();
  await weg;
  assert.equal(s.notizen.size, 0);
  assert.equal(await e.sichern(), true);
  assert.deepEqual(s.aufrufe.map((a) => a[0]), ["aendern", "loeschen"]);
  assert.equal(s.offen, false);
});
