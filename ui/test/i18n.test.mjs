// The dictionaries themselves (no browser, no engine):
//   node --experimental-strip-types --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import ar from "../src/i18n/ar.ts";
import es from "../src/i18n/es.ts";
import fr from "../src/i18n/fr.ts";

// What a translation looks like after a tool that could not write its letters: question marks where the letters
// were. Three in a row, or one between two letters, unless the English has the same (an address with a query).
const LOST = /\?{3}|\p{L}\?\p{L}/u;

test("no translation has question marks where its letters were", () => {
  for (const [lang, table] of [["ar", ar], ["es", es], ["fr", fr]]) {
    const damaged = Object.entries(table).filter(([key, value]) => LOST.test(value) && !LOST.test(key)).map(([key]) => key);
    assert.deepEqual(damaged, [], `${lang}.ts`);
  }
});

test("an Arabic translation of a sentence is written in Arabic", () => {
  // a sentence, not a name, a code or a pattern of placeholders: four words or more with letters of their own
  const arabic = (text) => [...text].some((ch) => ch.codePointAt(0) >= 0x0600 && ch.codePointAt(0) <= 0x06ff);
  const sentence = (key) => key.replace(/\{[^}]*\}/g, " ").split(/\s+/).filter((w) => /[a-z]{4}/i.test(w)).length >= 4;
  const untranslated = Object.entries(ar).filter(([key, value]) => sentence(key) && !arabic(value)).map(([key]) => key);
  assert.deepEqual(untranslated, []);
});
