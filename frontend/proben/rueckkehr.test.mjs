// Wiederkommen mit Zurück (WIKI-108, WIKI-111): der Stand gehört zum Eintrag des Verlaufs, nicht zur Adresse.
import assert from "node:assert/strict";
import { test } from "node:test";
import { laden } from "./laden.mjs";

const { standHalten, standHolen, standMerken } = await laden("/src/lib/rueckkehr.ts");

test("jeder Eintrag hat seinen eigenen Stand, spätere Angaben ergänzen ihn", () => {
  standMerken({ roll: 100 }, "a");
  standMerken({ aus: ["x"] }, "a");
  standHalten({ treffer: 1 }, "a");
  standMerken({ roll: 5 }, "b");
  assert.deepEqual(standHolen("a"), { roll: 100, aus: ["x"], treffer: 1 });
  assert.deepEqual(standHolen("b"), { roll: 5 });
  assert.deepEqual(standHolen("neu"), {});
});

test("nur die ältesten Einträge gehen verloren", () => {
  standMerken({ roll: 1 }, "alt");
  for (let i = 0; i < 49; i++) standMerken({ roll: i }, `e${i}`);
  assert.deepEqual(standHolen("alt"), { roll: 1 });
  standMerken({ roll: 1 }, "noch einer");
  assert.deepEqual(standHolen("alt"), {});
  assert.deepEqual(standHolen("e48"), { roll: 48 });
});
