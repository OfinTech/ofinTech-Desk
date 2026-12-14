// The checker, the examples and the fixtures. The engine's own suite holds the same files to the Desk's reader
// (engine/tests/test_agent_studio_sdk.py), so a file accepted or refused here is accepted or refused there.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { CATEGORIES, FORMAT, REFUSALS, SUFFIX, checkAgentFile, fileName } from "../src/index.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const read = (dir) => fs.readdirSync(path.join(here, "..", dir)).map((f) => [f, JSON.parse(fs.readFileSync(path.join(here, "..", dir, f), "utf8"))]);

test("every example is a file the Desk reads", () => {
  const examples = read("examples");
  assert.ok(examples.length >= 3);
  for (const [name, doc] of examples) {
    assert.ok(name.endsWith(SUFFIX), name);
    assert.deepEqual(checkAgentFile(doc), { ok: true, code: null, problems: [] }, name);
  }
});

test("a catalog entry says of itself what the catalog needs, and its file is named by its id", () => {
  const entries = read("examples").filter(([, doc]) => doc.about);
  assert.ok(entries.length >= 1);
  for (const [name, doc] of entries) {
    assert.equal(name, doc.about.id + SUFFIX);
    assert.ok(CATEGORIES.includes(doc.about.category));
    assert.deepEqual(Object.keys(doc.translations).sort(), ["ar", "es", "fr"]);
  }
});

test("every valid fixture is accepted and every invalid one is refused for the reason its name gives", () => {
  for (const [name, doc] of read("fixtures/valid")) assert.equal(checkAgentFile(doc).ok, true, name);
  const invalid = read("fixtures/invalid");
  assert.ok(invalid.length >= 10);
  const seen = new Set();
  for (const [name, doc] of invalid) {
    const want = name.split("--")[0];
    const got = checkAgentFile(doc);
    assert.equal(got.ok, false, name);
    assert.equal(got.code, want, name);
    assert.ok(got.problems.length >= 1, name);
    seen.add(want);
  }
  assert.deepEqual([...seen].sort(), REFUSALS.filter((c) => c !== "agent_file_large").sort());
});

test("what is not a file, and a file that is too large, are said so", () => {
  for (const nothing of [null, 3, "text", [], {}]) assert.equal(checkAgentFile(nothing).code, "agent_file_not_one");
  const large = { format: FORMAT, format_version: 1, config: { schema_version: 1, name: "Big", instructions: "x".repeat(200001) } };
  assert.equal(checkAgentFile(large).code, "agent_file_large");
});

test("a file is named by the letters and digits of its agent's name, in any script", () => {
  assert.equal(fileName("Weekly receivables: ageing!"), "Weekly-receivables-ageing.agent.json");
  assert.equal(fileName("فحص أرصدة الموردين"), "فحص-أرصدة-الموردين.agent.json");
  assert.equal(fileName("!!!"), "agent.agent.json");
  assert.equal(fileName("x".repeat(100)).length, 60 + SUFFIX.length);
});
