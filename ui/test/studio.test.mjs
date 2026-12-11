// Agent Studio's own rules, apart from its pages (no browser, no engine):
//   node --experimental-strip-types --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CHANNELS, EVERY, KINDS, KIND_WORDS, LIMITS, MINUTES, MONTH_DAYS, PROBLEM_CODES, STATE_WORDS, STEP_WORDS, channelWord, choiceOf,
  chosen, clock, clockIn, cronOf, draftProblems, emptyConfig, grouped, listed, matches, problemWords, readConfig, reasonWords, recipientsWords,
  questionWords, refusalWords, reviewedFirst, rulesWords, sameConfig, scheduleWords, toSave, weekdayName, zoneOf,
} from "../src/lib/studio.ts";

// a translator that changes nothing but fills the placeholders, so a test reads the English the page is written in
const tr = (text, vars) => Object.entries(vars || {}).reduce((out, [k, v]) => out.split(`{${k}}`).join(String(v)), text);
const ability = (id, over = {}) => ({ id, title: `Title of ${id}`, group: "finance", group_title: "Ledger and calculations",
  description: "", kind: "read", needs_approval: false, sends_out: false, min_role: "viewer", enabled: true, state: null, ...over });

test("every timetable the form offers is written as cron and read back as the same choice", () => {
  let checked = 0;
  for (const [every] of EVERY) {
    if (every === "custom") continue;
    for (const hour of [0, 8, 23]) for (const minute of MINUTES) for (const weekday of [0, 3, 6]) for (const monthDay of [1, 15, 28]) {
      const choice = { every, weekday, monthDay, hour, minute, cron: "" };
      const back = choiceOf(cronOf(choice));
      assert.equal(back.every, every);
      assert.deepEqual([back.hour, back.minute], [hour, minute]);
      if (every === "week") assert.equal(back.weekday, weekday);
      if (every === "month") assert.equal(back.monthDay, monthDay);
      assert.equal(cronOf(back), cronOf(choice));        // and written again, it is the same expression
      checked += 1;
    }
  }
  assert.equal(checked, 5 * 3 * 4 * 3 * 3);
});

test("the working week is said in full, because it is not the same week everywhere", () => {
  assert.equal(cronOf({ every: "mon_fri", weekday: 1, monthDay: 1, hour: 8, minute: 0, cron: "" }), "0 8 * * 1-5");
  assert.equal(cronOf({ every: "sun_thu", weekday: 1, monthDay: 1, hour: 8, minute: 0, cron: "" }), "0 8 * * 0-4");
  assert.equal(scheduleWords({ type: "schedule", cron: "30 7 * * 0-4" }, tr, "en-GB"), "Sunday to Thursday at 07:30");
  assert.equal(scheduleWords({ type: "schedule", cron: "0 8 * * 1-5" }, tr, "en-GB"), "Monday to Friday at 08:00");
});

test("a timetable the form does not offer is kept exactly and shown as it is", () => {
  for (const cron of ["*/15 * * * *", "0 8 * * MON", "0 8 1,15 * *", "0 8 31 * *", "0 8 * 6 *", "0 8 1 * 1", "0 8-10 * * *", "nonsense",
    "0 8 * *", "61 8 * * *", "0 24 * * *"]) {
    const c = choiceOf(cron);
    assert.equal(c.every, "custom", cron);
    assert.equal(cronOf(c), cron);
  }
  assert.equal(choiceOf("  0   8  *  * 1 ").cron, "0 8 * * 1");                 // spaces are not part of it
  assert.equal(choiceOf("0 8 * * 7").weekday, 0);                             // cron's other name for Sunday
  assert.equal(scheduleWords({ type: "schedule", cron: "*/15 * * * *" }, tr, "en-GB"), "On a timetable of its own: */15 * * * *");
});

test("when an agent runs is a sentence, with the time zone only when one was chosen", () => {
  assert.equal(scheduleWords({ type: "manual" }, tr, "en-GB"), "When its owner starts it");
  assert.equal(scheduleWords(null, tr, "en-GB"), "When its owner starts it");
  assert.equal(scheduleWords({ type: "schedule", cron: "0 8 * * *" }, tr, "en-GB"), "Every day at 08:00");
  assert.equal(scheduleWords({ type: "schedule", cron: "15 17 * * 4" }, tr, "en-GB"), "Every Thursday at 17:15");
  assert.equal(scheduleWords({ type: "schedule", cron: "0 9 1 * *", timezone: "Asia/Riyadh" }, tr, "en-GB"),
    "On day 1 of every month at 09:00 (Asia/Riyadh)");
  assert.equal(clock(7, 5), "07:05");
});

test("a timetable and its next run are read on the same clock, whatever the reader's own", () => {
  const sunday = Date.UTC(2026, 11, 13, 4, 30) / 1000;                          // 04:30 UTC is 07:30 in Riyadh
  const riyadh = clockIn(sunday, "Asia/Riyadh", "en-GB");
  assert.ok(riyadh.includes("07:30") && riyadh.includes("Sun") && riyadh.includes("13"), riyadh);
  assert.ok(clockIn(sunday, "UTC", "en-GB").includes("04:30"));
  assert.ok(clockIn(sunday, "America/New_York", "en-GB").includes("23:30"));    // and the evening before in New York
  assert.ok(clockIn(sunday, "Not/AZone", "en-GB").length > 0);                  // an unknown zone still shows a time
  assert.equal(zoneOf({ type: "schedule", cron: "0 8 * * *", timezone: "Asia/Riyadh" }, "Europe/Paris"), "Asia/Riyadh");
  assert.equal(zoneOf({ type: "schedule", cron: "0 8 * * *" }, "Europe/Paris"), "Europe/Paris");   // without one: the workspace's
  assert.equal(zoneOf({ type: "manual" }, "Europe/Paris"), "Europe/Paris");
  assert.equal(zoneOf(null, ""), "UTC");
});

test("weekdays are named in the language asked for, Sunday first", () => {
  assert.deepEqual([0, 1, 6, 7].map((d) => weekdayName(d, "en-GB")), ["Sunday", "Monday", "Saturday", "Sunday"]);
  const arabic = weekdayName(1, "ar-SA-u-nu-latn");
  assert.ok(arabic && arabic !== "Monday" && [...arabic].some((ch) => ch.codePointAt(0) >= 0x0600 && ch.codePointAt(0) <= 0x06ff), arabic);
});

test("a stored document that is not what it should be is still readable by the page", () => {
  for (const junk of [null, undefined, "text", 7, [], { name: 5, responsibilities: "one", abilities: [1, "ok", null],
    schedule: { type: "schedule" }, output: { recipients: "the-world", channels: ["fax"] }, review: { before_delivery: "yes" } }]) {
    const c = readConfig(junk);
    assert.equal(typeof c.name, "string");
    assert.ok(Array.isArray(c.responsibilities) && Array.isArray(c.abilities) && Array.isArray(c.knowledge));
    assert.deepEqual([c.schedule, c.output, c.review], [{ type: "manual" }, { recipients: "me", channels: ["in_app"] }, { before_delivery: null }]);
  }
  assert.deepEqual(readConfig({ abilities: [1, "ok", null] }).abilities, ["ok"]);
  const kept = { schema_version: 1, name: "Cash watch", description: "Every morning", responsibilities: ["Read the bank balance"],
    instructions: "Round nothing.", abilities: ["ledger_summary"], knowledge: ["cash-flow"],
    schedule: { type: "schedule", cron: "0 8 * * 0-4", timezone: "Asia/Riyadh" },
    output: { recipients: "admins", channels: ["in_app", "email"] }, review: { before_delivery: true } };
  assert.deepEqual(readConfig(kept), kept);
  assert.deepEqual(readConfig({ output: { channels: ["email", "in_app", "email"] } }).output.channels, ["in_app", "email"]);
});

test("what is saved is the person's words, without the rows they left empty", () => {
  const draft = { ...emptyConfig(), name: "  Cash watch ", description: " d ", responsibilities: ["", "  Read the balance  ", "   "],
    instructions: "\n Round nothing. \n", abilities: ["b", "a", "b"], knowledge: ["k", "k"],
    schedule: { type: "schedule", cron: " 0  8 * * 1 ", timezone: "" } };
  const saved = toSave(draft);
  assert.deepEqual([saved.name, saved.description, saved.responsibilities, saved.instructions],
    ["Cash watch", "d", ["Read the balance"], "Round nothing."]);
  assert.deepEqual([saved.abilities, saved.knowledge], [["a", "b"], ["k"]]);
  assert.deepEqual(saved.schedule, { type: "schedule", cron: "0 8 * * 1", timezone: null });
  assert.deepEqual(draft.abilities, ["b", "a", "b"]);                          // the draft itself is not changed
  // an untouched form, or one with a row added and left empty, has nothing to save
  assert.ok(sameConfig(emptyConfig(), { ...emptyConfig(), responsibilities: ["", "", ""] }));
  assert.ok(!sameConfig(emptyConfig(), { ...emptyConfig(), name: "x" }));
});

test("a result for other people is read first unless its owner said otherwise", () => {
  const to = (recipients, before_delivery = null) => ({ ...emptyConfig(), output: { recipients, channels: ["in_app"] }, review: { before_delivery } });
  assert.equal(reviewedFirst(to("me")), false);
  for (const r of ["admins", "editors", "everyone"]) assert.equal(reviewedFirst(to(r)), true, r);
  assert.equal(reviewedFirst(to("everyone", false)), false);
  assert.equal(reviewedFirst(to("me", true)), true);
});

test("the form says what is missing before anything is sent", () => {
  const codes = (draft, abilities = []) => draftProblems(draft, abilities).map((p) => p.code);
  assert.deepEqual(codes(emptyConfig()), ["no_name", "no_work", "no_abilities"]);
  const named = { ...emptyConfig(), name: "Cash watch" };
  assert.deepEqual(codes({ ...named, instructions: "Check totals." }), ["no_abilities"]);       // instructions alone are work
  assert.deepEqual(codes({ ...named, responsibilities: ["  "], abilities: ["a"] }), ["no_work"]);   // an empty row is not
  const catalog = [ability("a"), ability("b", { state: "role_too_low" }), ability("c", { state: "sealed" })];
  const full = { ...named, responsibilities: ["Read the balance"], abilities: ["a", "b", "c", "gone"] };
  assert.deepEqual(draftProblems(full, catalog).map((p) => [p.code, p.name]),
    [["role_too_low", "b"], ["sealed", "c"], ["unknown_ability", "gone"]]);
  assert.deepEqual(codes({ ...full, abilities: ["a"] }, catalog), []);
  assert.deepEqual(codes({ ...full, abilities: ["gone"] }, []), []);           // the catalog has not loaded: nothing is called gone
  assert.deepEqual(codes({ ...full, abilities: ["a"], instructions: "Use {{today}}" }, catalog), ["placeholder"]);
});

test("every problem the engine or the form can name has words of its own", () => {
  for (const code of PROBLEM_CODES) {
    const words = problemWords({ field: "f", code, message: "THE ENGINE'S ENGLISH", name: "calc_x" }, "Add up figures", tr);
    assert.ok(words && words !== "THE ENGINE'S ENGLISH", code);
    assert.ok(!words.includes("{name}"), code);
    assert.ok(!words.includes("calc_x"), code);                                 // the catalog's title, not the tool's name
  }
  assert.equal(problemWords({ field: "f", code: "something_new", message: "Said by the engine." }, undefined, tr), "Said by the engine.");
  assert.ok(problemWords({ field: "f", code: "sealed", message: "", name: "send_email" }, undefined, tr).includes("send_email"));
});

test("the words for kinds, states, steps, audiences and channels cover what the engine can send", () => {
  assert.deepEqual([...KINDS].sort(), Object.keys(KIND_WORDS).sort());
  assert.deepEqual(Object.keys(STATE_WORDS).sort(), ["active", "archived", "draft", "paused", "ready"]);
  assert.deepEqual(Object.keys(STEP_WORDS).sort(), ["deliver", "review", "work"]);
  assert.equal(recipientsWords("me", true, tr), "Only me");
  assert.equal(recipientsWords("me", false, tr), "Only its owner");            // "me" is the owner's word, not a reader's
  assert.equal(new Set(["me", "admins", "editors", "everyone"].map((r) => recipientsWords(r, false, tr))).size, 4);
  assert.equal(new Set(CHANNELS.map((c) => channelWord(c, tr))).size, 4);
  assert.equal(listed(["the app", "e-mail", "Telegram"], "en-GB"), "the app, e-mail and Telegram");
  assert.equal(listed(["the app"], "en-GB"), "the app");
  assert.equal(listed(["a", "b"], "not a locale"), "a, b");                     // a locale the browser refuses still lists them
  assert.equal(new Set(["role_too_low", "ability_off", "sealed", "not_available", "unknown_ability"].map((s) => reasonWords(s, tr))).size, 5);
  for (const code of ["not_agent_owner", "agent_incomplete", "agent_archived", "agent_not_active", "agent_not_paused",
    "agent_not_archived", "agent_changed", "agent_unknown_names", "agent_unreadable", "agent_not_compilable"]) {
    assert.ok(refusalWords(code, tr), code);
  }
  assert.equal(refusalWords("rate_limited", tr), null);                         // anything else keeps the engine's own message
});

test("abilities are listed by group in the catalog's order, and found by the words in their title", () => {
  const catalog = [ability("a", { group: "data", group_title: "Datasets", title: "Read a dataset" }),
    ability("b", { group: "data", group_title: "Datasets", title: "List the datasets" }),
    ability("c", { title: "Add up figures", kind: "calculate" }), ability("d", { group: "data", group_title: "Datasets" })];
  assert.deepEqual(grouped(catalog).map((g) => [g.group, g.items.map((a) => a.id)]), [["data", ["a", "b"]], ["finance", ["c"]], ["data", ["d"]]]);
  assert.deepEqual(grouped(catalog, (a) => a.kind === "calculate").map((g) => g.items.map((a) => a.id)), [["c"]]);
  assert.ok(matches(catalog[0], "dataset read") && matches(catalog[0], "  DATA ") && matches(catalog[2], "ledger"));
  assert.ok(!matches(catalog[0], "dataset invoice") && matches(catalog[0], ""));
  assert.deepEqual(chosen(["c", "zz", "a"], catalog), { found: [catalog[0], catalog[2]], gone: ["zz"] });
});

test("every question of a proposed draft and every reason for the plain rules has words", () => {
  const titles = new Map([["ageing_report", "Read what customers owe"], ["gmail_send", "Send an e-mail from Gmail"]]);
  const said = new Set();
  for (const code of ["check_abilities", "choose_abilities", "abilities_to_choose", "abilities_not_usable", "abilities_not_yet",
    "check_timetable", "no_timetable", "result_for_others", "not_taken"]) {
    const words = questionWords({ code, step: 2, names: ["ageing_report", "gmail_send", "unknown_one"], count: 3 }, titles, tr, "en-GB");
    assert.ok(words && words !== code && !words.includes("{names}") && !words.includes("{n}"), code);
    said.add(words);
  }
  assert.equal(said.size, 9);
  // an ability is named by the catalog's title, and by its id only when the catalog has none
  assert.ok(questionWords({ code: "abilities_to_choose", step: 2, names: ["gmail_send", "unknown_one"] }, titles, tr, "en-GB")
    .endsWith("Send an e-mail from Gmail and unknown_one."));
  assert.equal(questionWords({ code: "something_new", step: 0 }, titles, tr, "en-GB"), "something_new");
  assert.equal(new Set(["no_model", "sealed", "model_failed"].map((w) => rulesWords(w, tr))).size, 3);
  assert.equal(rulesWords("no_api_key", tr), rulesWords("no_model", tr));
  assert.equal(rulesWords("unreadable_reply", tr), rulesWords("model_failed", tr));
});

test("the limits are whole numbers a field can count against", () => {
  for (const [k, v] of Object.entries(LIMITS)) assert.ok(Number.isInteger(v) && v > 0, k);
  assert.equal(MONTH_DAYS.length, 28);
});
