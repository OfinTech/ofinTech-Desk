// The SDK is data and a checker. Nothing in it opens a connection, runs a process or reads a file at run time.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");

test("the source opens no connection, runs nothing and imports nothing", () => {
  for (const f of fs.readdirSync(src)) {
    const text = fs.readFileSync(path.join(src, f), "utf8");
    for (const word of ["fetch(", "XMLHttpRequest", "WebSocket", "child_process", "eval(", "new Function", "require(", "import("]) {
      assert.ok(!text.includes(word), `${f} holds ${word}`);
    }
    assert.ok(!/^import /m.test(text), `${f} imports something`);
  }
});
