// How amounts are written in each currency (no browser, no engine):
//   node --experimental-strip-types --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

import { THREE_DECIMALS, decimals, halfUnit } from "../src/lib/currency.ts";

// format.ts reads the interface language, and that module wants a page to write it on. So it is bundled in memory with
// a page that has nothing but what is asked of it, and with an English browser whatever the machine is set to.
const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL("../src/lib/format.ts", import.meta.url))],
  bundle: true, format: "esm", write: false, logLevel: "silent",
  banner: { js: 'const document = { documentElement: {} }; const navigator = { language: "en-GB", languages: ["en-GB"] };' },
});
const format = await import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].contents).toString("base64")}`);
// The space between a code and its amount is one that does not break; a plain one is easier to read here.
const plain = (f) => (...args) => f(...args).replace(/\u00a0|\u202f/g, " ");
const [fmtMoney, fmtNumber, formatCell, fmtFig] = ["fmtMoney", "fmtNumber", "formatCell", "fmtFig"].map((n) => plain(format[n]));

test("four currencies have three decimals, and every other code has two", () => {
  assert.deepEqual([...THREE_DECIMALS].sort(), ["BHD", "JOD", "KWD", "OMR"]);
  for (const c of [...THREE_DECIMALS, "kwd"]) assert.equal(decimals(c), 3, c);
  // Intl has IQD with three and JPY with none; the engine keeps both to two
  for (const c of ["GBP", "JPY", "IQD", "LYD", "TND", "XXX", "", null, undefined]) assert.equal(decimals(c), 2, String(c));
  assert.equal(halfUnit("KWD"), 0.0005);
  assert.equal(halfUnit("GBP"), 0.005);
  assert.equal(halfUnit(), 0.005);
});

test("fmtMoney writes the decimals of the currency", () => {
  assert.equal(fmtMoney(1250.5, "KWD"), "KWD 1,250.500");
  assert.equal(fmtMoney(400.253, "KWD"), "KWD 400.253");
  assert.equal(fmtMoney(-400.253, "KWD"), "(KWD 400.253)");
  assert.equal(fmtMoney(400.253, "GBP"), "£400.25");
  assert.equal(fmtMoney(-400.253, "GBP"), "(£400.25)");
  assert.equal(fmtMoney(1250, "JPY"), "JP¥1,250.00");
  assert.equal(fmtMoney(400.253, "IQD"), "IQD 400.25");
  assert.equal(fmtMoney(400.253), "400.25");
  assert.equal(fmtMoney(-400.253), "(400.25)");
  assert.equal(fmtMoney(null, "KWD"), "—");
});

test("fmtMoney takes the decimals when it is told them", () => {
  assert.equal(fmtMoney(-400.253, undefined, decimals("KWD")), "(400.253)");
  assert.equal(fmtMoney(0.126, "KWD", 2), "KWD 0.13");         // what a model costs: two in every currency
});

test("fmtNumber keeps its two decimals unless it is told otherwise", () => {
  assert.equal(fmtNumber(400.253), "400.25");
  assert.equal(fmtNumber(400.253, decimals("KWD")), "400.253");
  assert.equal(fmtNumber(1250.5, decimals("KWD")), "1,250.5");
  assert.equal(fmtNumber(1250, decimals("KWD")), "1,250");
});

test("a cell of a table follows the currency it is given, without its sign", () => {
  const cells = (v, f) => ["KWD", "GBP", "JPY", "IQD", undefined].map((c) => formatCell(v, f, c));
  assert.deepEqual(cells(400.253, "money"), ["400.253", "400.25", "400.25", "400.25", "400.25"]);
  assert.deepEqual(cells(-1250.5, "money"), ["(1,250.500)", "(1,250.50)", "(1,250.50)", "(1,250.50)", "(1,250.50)"]);
  assert.deepEqual(cells(400.253, "number"), ["400.253", "400.25", "400.25", "400.25", "400.25"]);
  assert.deepEqual(cells(1250.5, "number"), Array(5).fill("1,250.5"));
  // these say nothing about an amount
  assert.deepEqual(cells(1.2345, "ratio"), Array(5).fill("1.23"));
  assert.deepEqual(cells(0.12345, "percent"), Array(5).fill("12.3%"));
  assert.deepEqual(cells(12.3456, "days"), Array(5).fill("12.3 days"));
  assert.deepEqual(cells(0.00375, "exact"), Array(5).fill("0.00375"));
  assert.deepEqual(cells(1.2345, undefined), Array(5).fill("1.23"));
  assert.deepEqual(cells("Rent", "text"), Array(5).fill("Rent"));
  assert.deepEqual(cells(null, "money"), Array(5).fill("—"));
});

test("a figure of a file is shown as its Excel format shows it", () => {
  const figs = (v, f) => ["KWD", "GBP", "JPY", "IQD", undefined].map((c) => fmtFig(v, f, c));
  assert.deepEqual(figs(1250.5, "money"), ["1,250.500", "1,250.50", "1,250.50", "1,250.50", "1,250.50"]);
  assert.deepEqual(figs(-400.253, "money"), ["(400.253)", "(400.25)", "(400.25)", "(400.25)", "(400.25)"]);
  assert.deepEqual(figs(5.126, "number"), ["5.126", "5.13", "5.13", "5.13", "5.13"]);
  assert.deepEqual(figs(5.1, "number"), Array(5).fill("5.10"));
  assert.deepEqual(figs(-5, "number"), Array(5).fill("-5.00"));
  assert.deepEqual(figs(1234.6, "integer"), Array(5).fill("1,235"));
  assert.deepEqual(figs(0.125, "percent"), Array(5).fill("12.5%"));
  assert.deepEqual(figs("Rent", "text"), Array(5).fill("Rent"));
  assert.deepEqual(figs(null, "money"), Array(5).fill(""));
});
