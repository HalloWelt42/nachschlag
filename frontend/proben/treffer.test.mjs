// Nachgeladene Treffer (WIKI-112): jede Seite steht einmal in der Liste, in der Reihenfolge, in der sie kam.
import assert from "node:assert/strict";
import { test } from "node:test";
import { laden } from "./laden.mjs";

const { neueTreffer, ohneDoppelte } = await laden("/src/lib/treffer.ts");
const t = (...pfade) => pfade.map((pfad) => ({ pfad }));
const pfade = (l) => l.map((x) => x.pfad);

test("doppelte Seiten fallen weg, die erste Stelle bleibt", () => {
  assert.deepEqual(pfade(ohneDoppelte(t("a", "b", "a", "c", "b"))), ["a", "b", "c"]);
});

test("nachgeladen zählt nur, was noch nicht da ist", () => {
  assert.deepEqual(pfade(neueTreffer(t("a", "b"), t("b", "c", "c", "d"))), ["c", "d"]);
  assert.deepEqual(neueTreffer(t("a"), t("a")), []);
});
