// Agent Studio's own rules, apart from its pages (no browser, no engine):
//   node --experimental-strip-types --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CHANNELS, EVERY, KINDS, KIND_WORDS, LIMITS, MINUTES, MONTH_DAYS, PROBLEM_CODES, STATE_WORDS, STEP_WORDS, channelWord, choiceOf,
  chosen, clock, clockIn, cronOf, draftProblems, emptyConfig, grouped, listed, matches, problemWords, readConfig, reasonWords, recipientsWords,
  questionWords, refusalWords, reviewedFirst, rulesWords, sameConfig, scheduleWords, toSave, weekdayName, zoneOf,
  LEFT_OUT, TEST_DAYS, TEST_LIMITS, callWords, cutWords, leftOutWords, limitWords, orderWords, testDataWords,
  RUN_PASSED_OVER, RUN_REASONS, RUN_WAITING, RUN_WORKING, missedWords, onSlotClock, runReasonWords, slotParts, slotWords,
  lengthWords, testReasonWords,
  APPROVAL_NOTE_CHARS, APPROVAL_ROUNDS, CONSEQUENCE_CODES, LIFECYCLE, RUN_EVENTS, VOID_REASONS, approvalEventWords,
  approvalStandsWords, approvalTag, callSeenWords, consequenceWords, feedWords, partWords, roleWord, runEventWords, stillWords,
  HELD_REASONS, figuresWords, heldWords,
  OUTCOMES, PLAN_STEP_WORDS, TEAM_LIMITS, TEAM_RUN_LIMITS, TEAM_STEP_REASONS, TEAM_STEP_STATES, emptyTeam, newStepId, outcomeWords,
  planDepth, readPlan, stepName, stepsBefore, teamProblems, teamStepReasonWords, teamStepWords, usualLimits, whenWords,
  ASKED_FOR, CHECKPOINT_KINDS, COMPARISONS, FIGURE_WORDS, HISTORY_KEPT, HISTORY_TYPING_MS, MESSAGE_CHARS, RESULT_KINDS, STEP_KINDS,
  TELLING_KINDS, UNITS, comparisonWords, conditionsAgainst, emptyHistory, figureWords, historyChange, historyRedo, historyUndo, kindWords,
  planCatalog, planRows, planWaits, readWhen, sourceOf, stepFinished, tidySteps, unitWords,
  SAVED_KINDS, savedFromAddress, savedKindWords, savedThingWords,
  DECIDES, FEED_WORKSPACE, HISTORY_ACTIONS, STOP_NOTE_CHARS, STOP_REASONS, abilityStandsWords, decidesWords, historyWords, stopWords,
  POLICY_AGAINST, POLICY_CHECK, POLICY_LEFT_OUT, POLICY_READ_AS, POLICY_UNCLEAR, approvedRule, policyCheckWords, policyConflictWords,
  policyLeftOutWords, policyPlace, policyPlaceWords, policyReadWords, policySourceWords, policyUnclearWords, rulesChars,
  POLICY_RULES_HEADING_CHARS,
  MEMORY_AGES, MEMORY_LEFT_OUT, MEMORY_WHY, figuresFromMemoryWords, memoryAgeWords, memoryLeftOutWords, memoryNothingWords, memoryUse,
  memoryUseWords, memoryWhyWords,
  PERFORMANCE_ABOUT, PERFORMANCE_DAYS, PERFORMANCE_SUGGESTIONS, costWords, decisionsWords, noAccuracyWords, repeatedErrorWords, spanWords,
  suggestionWords, tookWords,
  AGENT_FILE, FILE_LEFT_OUT, fileLeftOutWords, parseAgentFile,
  CATALOG_CATEGORIES, CATALOG_SOURCES, catalogCounts, catalogFromAddress, catalogShown, catalogSourceWords, categoryWords, signatureWords,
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
    schedule: { type: "schedule", cron: "0 8 * * 0-4", timezone: "Asia/Riyadh", missed: "skip" },
    output: { recipients: "admins", channels: ["in_app", "email"] }, review: { before_delivery: true } };
  assert.deepEqual(readConfig(kept), kept);
  // a timetable kept before it could say what to do with a run it could not start on time, or one that says
  // something else, is read as the rule every timetable has unless told otherwise
  for (const missed of [undefined, "run", "twice", 7]) {
    assert.equal(readConfig({ schedule: { type: "schedule", cron: "0 8 * * *", missed } }).schedule.missed, "run", String(missed));
  }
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
  assert.deepEqual(saved.schedule, { type: "schedule", cron: "0 8 * * 1", timezone: null, missed: "run" });
  assert.equal(toSave({ ...draft, schedule: { ...draft.schedule, missed: "skip" } }).schedule.missed, "skip");
  assert.deepEqual(toSave({ ...draft, schedule: { type: "manual", missed: "skip" } }).schedule, { type: "manual" });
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

test("every limit of a test, every reason an ability is left out and every way a call went has words of its own", () => {
  for (const code of TEST_LIMITS) {
    const said = limitWords(code, tr);
    assert.notEqual(said, code);
    assert.ok(said.endsWith("."), code);
  }
  assert.equal(new Set(TEST_LIMITS.map((c) => limitWords(c, tr))).size, TEST_LIMITS.length);
  assert.equal(limitWords("a_limit_added_later", tr), "a_limit_added_later");       // shown as it is, never hidden
  for (const reason of LEFT_OUT) assert.notEqual(leftOutWords(reason, tr), reason);
  assert.equal(new Set(LEFT_OUT.map((r) => leftOutWords(r, tr))).size, LEFT_OUT.length);
  const call = (over) => ({ name: "x", title: "X", status: "ok", ran: "copy", kind: "read", arguments: {}, what: null, error: null, ms: 1, ...over });
  assert.equal(callWords(call({}), tr), "Read from the copy");
  assert.equal(callWords(call({ kind: "calculate" }), tr), "Calculated");
  assert.equal(callWords(call({ kind: "create" }), tr), "Done on the copy only");
  assert.equal(callWords(call({ ran: "stand_in", kind: "write" }), tr), "Held: a real run waits for approval here");
  assert.equal(callWords(call({ ran: "stand_in", kind: "create" }), tr), "Not done: a real run does this at once");
  assert.equal(callWords(call({ ran: "stand_in", kind: "read" }), tr), "Not read in a test");
  assert.equal(callWords(call({ ran: "stand_in", kind: "read_outside" }), tr), "Not read in a test");
  // a call that was refused or that failed is never said to have been done, whatever else its row says
  assert.equal(callWords(call({ status: "refused", ran: null, kind: null }), tr), "Refused: not one of its abilities");
  assert.equal(callWords(call({ status: "error", ran: "stand_in", kind: "write" }), tr), "Failed");
  assert.equal(callWords(call({ status: "error", ran: "copy", kind: "read" }), tr), "Failed");
});

test("what a test was tried on is said with its days, and its refusals have words", () => {
  const day = (iso) => `<${iso}>`;
  assert.equal(testDataWords({ kind: "sample", company: "Alpha", from: null, to: "2026-11-30" }, tr, day), "the sample company");
  assert.equal(testDataWords({ kind: "workspace", company: null, from: "2026-11-01", to: "2026-11-30" }, tr, day),
    "this workspace's data, <2026-11-01> to <2026-11-30>");
  const set = (by) => ({ name: "Ledger", rows: 1, kept: 1, later: 0, undated: 0, in_period: 1, by });
  assert.deepEqual(["posting_date", "earliest_date", "no_date", null].map((by) => cutWords(set(by), tr)),
    ["cut on the posting date", "cut on the earliest date in each row", "kept whole: it has no date column", ""]);
  assert.deepEqual([orderWords("DMY", tr), orderWords("MDY", tr)], ["day first", "month first"]);
  assert.deepEqual(TEST_DAYS, [7, 30, 90]);
  for (const code of ["test_running", "tests_busy", "test_period", "test_too_large", "no_sample"]) assert.ok(refusalWords(code, tr), code);
});

test("a run's time on the timetable is shown as its own clock had it, never moved to the reader's", () => {
  assert.deepEqual(slotParts("2026-10-25T01:30[Europe/London]"),
    { year: 2026, month: 10, day: 25, hour: 1, minute: 30, zone: "Europe/London" });
  // the same words whatever zone this machine is in: the time is the timetable's, with its zone beside it
  const shown = slotWords("2026-12-14T08:00[Asia/Riyadh]", "en-GB");
  assert.ok(shown.includes("08:00") && shown.includes("14") && shown.includes("Dec") && shown.includes("2026"), shown);
  assert.ok(shown.endsWith("(Asia/Riyadh)"), shown);
  assert.ok(slotWords("2026-12-14T08:00[Asia/Riyadh]", "ar-SA-u-nu-latn-ca-gregory").endsWith("(Asia/Riyadh)"));
  // when a run on a timetable really started is said on that same clock: 02:27 in Riyadh is 23:27 the day before in UTC
  const started = Date.UTC(2026, 11, 11, 23, 27) / 1000;
  const late = onSlotClock(started, "2026-12-11T20:00[UTC]", "en-GB");
  assert.ok(late.includes("23:27") && late.includes("11") && late.endsWith("(UTC)"), late);
  assert.ok(onSlotClock(started, "2026-12-11T23:00[Asia/Riyadh]", "en-GB").includes("02:27"));
  assert.equal(onSlotClock(started, null, "en-GB"), null);
  // a run started by hand has none, and something that is not a slot is not shown as one
  for (const not of [null, undefined, "", "2026-12-14T08:00", "2026-12-14 08:00[Asia/Riyadh]", "08:00[Asia/Riyadh]", "x[UTC]"]) {
    assert.equal(slotParts(not), null, String(not));
    assert.equal(slotWords(not, "en-GB"), null, String(not));
  }
});

test("every reason a run was ended or passed over has words, and one that ran out of time says the time it had", () => {
  const said = RUN_REASONS.map((code) => runReasonWords(code, tr));
  assert.ok(said.every(Boolean));
  assert.equal(new Set(said).size, RUN_REASONS.length);                    // no two reasons are said the same way
  assert.deepEqual([...RUN_REASONS], ["busy", "owner_cannot_act", "missed", "superseded", "not_active", "deleted", "deadline",
    "cancelled", "undecided", "cannot_start", "missing_data", "budget_reached", "agent_changed", "recipients_changed", "data_changed",
    "content_changed", "unverifiable", "team_ended", "team_step_failed", "team_limit_calls", "team_limit_budget",
    "team_limit_time", "team_path", "workspace_stopped", "server_stopped"]);
  for (const none of [null, undefined, "", "something_new"]) assert.equal(runReasonWords(none, tr), null);
  assert.equal(runReasonWords("deadline", tr, 86400), "It had not finished 24 hours after it started, so it was ended.");
  assert.equal(testReasonWords("deadline", tr, 600), "The test had not finished 10 minutes after it started, so it was ended.");
  // where the time is not known, none is said
  for (const said of [runReasonWords("deadline", tr), testReasonWords("deadline", tr, null)]) assert.ok(!/\d|day|hour/.test(said), said);
  assert.equal(runReasonWords("cancelled", tr, 86400), runReasonWords("cancelled", tr));
  // a length that was set is said exactly, in the largest unit that can say it
  assert.deepEqual([604800, 86400, 90000, 5400, 3600, 300, 90, 60, 100001].map((n) => lengthWords(n, tr)),
    ["7 days", "24 hours", "25 hours", "90 minutes", "60 minutes", "5 minutes", "90 seconds", "60 seconds", "100001 seconds"]);
  assert.equal(testReasonWords("cancelled", tr), runReasonWords("cancelled", tr));
  assert.equal(testReasonWords(null, tr), null);
  // the states a run can be stopped in, and the two only an agent's run has
  assert.deepEqual([RUN_WORKING, RUN_WAITING, RUN_PASSED_OVER], [["running", "waiting", "waiting_approval"], "scheduled", "skipped"]);
  for (const code of ["agent_running", "run_ended", "run_busy"]) assert.ok(refusalWords(code, tr), code);
});

test("what a timetable does with a run it could not start on time is said in a sentence", () => {
  const timed = (missed) => ({ type: "schedule", cron: "0 8 * * *", timezone: null, missed });
  assert.ok(missedWords(timed("run"), tr).includes("started once"));
  assert.ok(missedWords(timed("skip"), tr).includes("left out"));
  assert.equal(missedWords(timed(undefined), tr), missedWords(timed("run"), tr));
  assert.equal(missedWords({ type: "manual" }, tr), missedWords(timed("run"), tr));
});

test("an approval that no longer stands says why, before anybody presses anything and when it is refused", () => {
  assert.deepEqual([...VOID_REASONS], ["agent_changed", "recipients_changed", "data_changed", "content_changed", "unverifiable"]);
  for (const why of VOID_REASONS) {
    assert.ok(RUN_REASONS.includes(why), why);                               // each is also why its run ended
    assert.ok(stillWords(why, tr).startsWith("This can no longer be approved:"), why);
    assert.equal(refusalWords(`approval_${why}`, tr), runReasonWords(why, tr));
    assert.ok(runReasonWords(why, tr).endsWith("Nothing was sent."), why);
  }
  assert.equal(new Set(VOID_REASONS.map((why) => stillWords(why, tr))).size, VOID_REASONS.length);
  for (const none of [null, undefined, "", "cancelled", "something_new"]) assert.equal(stillWords(none, tr), null);
  // the approvals' own refusals, and one this page has no words for, which is left to the engine's sentence
  for (const code of ["approval_not_yours", "approval_rounds", "approval_decided", "approval_expired"]) assert.ok(refusalWords(code, tr), code);
  assert.equal(refusalWords("approval_something_new", tr), null);
  assert.ok(refusalWords("approval_rounds", tr).includes("three times"));
  assert.deepEqual([APPROVAL_ROUNDS, APPROVAL_NOTE_CHARS], [3, 1000]);
});

test("how an approval stands, what approving does and who it reaches are said in the reader's words", () => {
  const card = (status, over = {}) => ({ status, expired: false, sent_back: false, ...over });
  assert.deepEqual(approvalTag(card("pending"), tr), ["waiting", "amber"]);
  assert.deepEqual(approvalTag(card("pending", { expired: true }), tr), ["its time ran out", ""]);
  for (const given of ["approved", "executing", "executed"]) assert.deepEqual(approvalTag(card(given), tr), ["approved", "green"]);
  assert.deepEqual(approvalTag(card("rejected"), tr), ["rejected", "red"]);
  assert.deepEqual(approvalTag(card("rejected", { sent_back: true }), tr), ["sent back for changes", "amber"]);
  assert.deepEqual(approvalTag(card("expired"), tr), ["closed", ""]);
  // every code the engine can give says something of its own, and a code this page does not know says the least
  const said = CONSEQUENCE_CODES.map((does) => consequenceWords(does, 3, tr));
  assert.equal(new Set(said).size, CONSEQUENCE_CODES.length);
  assert.ok(said.every((s) => s.startsWith("Approving ")));
  assert.equal(consequenceWords("something_new", 1, tr), consequenceWords("acts", 1, tr));
  assert.ok(consequenceWords("delivers", 5, tr).endsWith(": 5."));
  assert.ok(consequenceWords("sends_email", 2, tr).includes("outside the Desk: 2") && consequenceWords("sends_email", 2, tr).includes("cannot be taken back"));
  assert.ok(consequenceWords("prepares_draft", 1, tr).includes("Nothing is sent"));
  assert.deepEqual(["owner", "admin", "editor", "viewer", "nobody"].map((r) => roleWord(r, tr)), ["owner", "admin", "editor", "viewer", "viewer"]);
  // a part of an action goes by a name a person knows, and one this page has no name for keeps the ability's own
  assert.deepEqual(["result", "to", "cc", "subject", "body", "message", "connection_id"].map((k) => partWords(k, tr)),
    ["The result", "To", "Copy to", "Subject", "Message", "Message", "connection_id"]);
  // what happened to it: each sentence leaves the person's name for the page to set apart
  const happened = (kind, reason) => approvalEventWords({ at: 1, kind, by: "Sara", text: null, reason }, tr);
  assert.deepEqual(["comment", "changes", "approved", "rejected"].map((k) => happened(k).includes("{name}")), [true, true, true, true]);
  assert.equal(happened("asked"), "The agent asked for it.");
  assert.equal(happened("closed", "data_changed"), runReasonWords("data_changed", tr));
  assert.equal(happened("closed", null), "It was closed when its run ended.");
});

test("what a run did is said one event at a time, and never in a model's words", () => {
  assert.deepEqual([...RUN_EVENTS], ["started", "called", "asked", "approved", "rejected", "changes", "closed", "result", "held",
    "delivered", "retry", "ended"]);
  const say = (e) => runEventWords({ at: 1, ...e }, tr);
  assert.equal(say({ kind: "started", how: "timetable" }), "Started on its timetable.");
  assert.equal(say({ kind: "started", how: "timetable", late: 900 }), "Started on its timetable, late.");
  assert.equal(say({ kind: "started", how: "try", attempt: 2 }), "Started again: try 2.");
  assert.equal(say({ kind: "started", how: "hand", by: "Sara" }), "Started by {name}.");
  assert.equal(say({ kind: "started", how: "hand", by: null }), "Started by its owner.");
  // a call is told by the ability's title, which the engine gives; how it went is the page's to say
  assert.equal(say({ kind: "called", status: "ok" }), "{title}.");
  assert.ok(say({ kind: "called", status: "refused" }).includes("not one of its abilities"));
  assert.ok(say({ kind: "called", status: "error" }).includes("failed"));
  assert.ok(say({ kind: "called", status: "rejected" }).includes("not done"));
  assert.deepEqual(["ok", "refused", "rejected", "error"].map((s) => callSeenWords(s, tr)),
    ["Done", "Refused: not one of its abilities", "Not done", "Failed"]);
  assert.equal(say({ kind: "asked", what: "review" }), "It asked for its result to be read before delivery.");
  assert.equal(say({ kind: "asked", what: "action" }), "Asked for approval: {title}.");
  assert.equal(say({ kind: "delivered", count: 5 }), "Delivered to the people it is for: 5.");
  assert.equal(say({ kind: "closed", reason: "undecided" }), runReasonWords("undecided", tr));
  assert.equal(say({ kind: "closed", reason: null }), "The approval was closed when the run ended.");
  assert.deepEqual(["done", "failed", "rejected", "skipped", "stopped"].map((status) => say({ kind: "ended", status })),
    ["Done.", "It failed.", "Rejected: nothing was delivered.", "It did not run.", "It was stopped."]);
  // every kind of event says something, and no two kinds say the same
  const each = RUN_EVENTS.map((kind) => say({ kind, how: "timetable", status: "ok", what: "review" }));
  assert.ok(each.every(Boolean));
  assert.equal(new Set(each).size, RUN_EVENTS.length);
});

test("the feed says who did what to which agent, and how an approval stands", () => {
  assert.deepEqual([...LIFECYCLE], ["created", "changed", "restored", "switched_on", "paused", "resumed", "archived", "unarchived",
    "deleted", "reviewed", "run_stopped"]);
  const agent = { id: "ag_1", name: "Overdue invoices", deleted: false };
  const done = LIFECYCLE.map((did) => feedWords({ at: 1, kind: "agent", agent, did, by: "Sara" }, tr));
  assert.equal(new Set(done).size, LIFECYCLE.length);
  assert.ok(done.every((s) => s.includes("{name}") && s.includes("{agent}")));
  const ran = (over) => feedWords({ at: 1, kind: "run", agent, ...over }, tr);
  assert.equal(ran({ how: "timetable" }), "{agent} ran on its timetable.");
  assert.equal(ran({ how: "try", attempt: 3 }), "{agent} was started again: try 3.");
  assert.equal(ran({ how: "hand", by: "Sara" }), "{name} ran {agent}.");
  assert.equal(ran({ how: "hand", by: null }), "{agent} ran.");
  assert.equal(ran({ how: "team", by: "Sara" }), "{agent} ran as a step of a team's plan.");      // nobody started it by hand
  assert.ok(feedWords({ at: 1, kind: "approval", agent, what: "review" }, tr).includes("read before delivery"));
  assert.equal(feedWords({ at: 1, kind: "approval", agent, what: "action", title: "Send an e-mail" }, tr), "{agent} asked for approval: {title}.");
  assert.deepEqual(["pending", "approved", "executed", "rejected", "changes", "expired"].map((s) => approvalStandsWords(s, tr)),
    ["waiting for a decision", "approved by {name}", "approved by {name}", "rejected by {name}", "{name} asked for changes", "closed"]);
  // what was done to every agent at once names nobody's agent, and each is said in a sentence of its own
  const all = FEED_WORKSPACE.map((did) => feedWords({ at: 1, kind: "workspace", agent: null, did, by: "Sara" }, tr));
  assert.equal(new Set(all).size, FEED_WORKSPACE.length);
  assert.ok(all.every((s) => !s.includes("{agent}")));
  assert.ok(feedWords({ at: 1, kind: "workspace", agent: null, did: "stopped_by_operator", by: null }, tr).startsWith("The operator"));
});

test("a stop, a second person and an agent's history are said in words, and a history entry names its version", () => {
  assert.deepEqual([...STOP_REASONS], ["workspace_stopped", "server_stopped"]);
  assert.notEqual(stopWords("workspace_stopped", tr), stopWords("server_stopped", tr));
  for (const code of ["agents_stopped", "agent_governance_needs_two", "agent_version_not_reviewed", "agent_review_own",
    "approval_needs_another"]) assert.ok(refusalWords(code, tr), code);
  assert.ok(refusalWords("approval_needs_another", tr).includes("still reject"));
  assert.deepEqual(DECIDES.map((d) => decidesWords(d, tr)).length, 2);
  assert.ok(decidesWords("another_admin", tr).includes("not its owner"));
  // an ability's state is said of its owner, since a reader may be somebody else
  assert.equal(abilityStandsWords(null, tr), null);
  assert.ok(abilityStandsWords("role_too_low", tr).includes("its owner"));
  assert.equal(abilityStandsWords("ability_off", tr), reasonWords("ability_off", tr));
  // every action of the history has words; one the page does not know is left to its name
  const entry = (action, detail = null) => historyWords({ at: 1, action, by: { id: "u", name: "Sara" }, detail }, tr);
  assert.ok(HISTORY_ACTIONS.every((a) => entry(a, { version: 2 })));
  assert.equal(new Set(HISTORY_ACTIONS.map((a) => entry(a, { version: 2 }))).size, HISTORY_ACTIONS.length);
  assert.equal(entry("agent.update", { version: 4 }), "{name} saved version 4.");
  assert.equal(entry("agent.restore", { version: 5, restored_from: 2 }), "{name} brought back version 2 as version 5.");
  assert.equal(entry("agent.update"), "{name} saved version ?.");
  assert.equal(entry("agent.something_new"), null);
  assert.equal(STOP_NOTE_CHARS, 200);
});

test("a figure found in nothing the agent read is named wherever the result is read, and never said to be checked", () => {
  // nothing to say: no result yet, or a result with no figure in it
  assert.equal(figuresWords(undefined, tr), null);
  assert.equal(figuresWords({ in_result: 0, not_traced: [], not_traced_count: 0 }, tr), null);
  // every figure was found: a quiet line, not a warning
  assert.deepEqual(figuresWords({ in_result: 3, not_traced: [], not_traced_count: 0 }, tr),
    { text: "Figures in the result: 3. Each was found in what was read to produce it.", warn: false, list: "" });
  // some were not: a warning that names them, and says how many more there are than it names
  const some = figuresWords({ in_result: 4, not_traced: ["999,999.99", "12%"], not_traced_count: 2 }, tr);
  assert.deepEqual([some.warn, some.list], [true, "999,999.99, 12%"]);
  assert.ok(some.text.includes("{list}") && some.text.startsWith("Figures in the result: 4."));
  assert.equal(figuresWords({ in_result: 60, not_traced: ["1", "2"], not_traced_count: 55 }, tr).list, "1, 2 (+53)");
  assert.equal(figuresWords({ in_result: 2, not_traced: ["7"] }, tr).list, "7");          // an engine that sent no count
  // no check is kept with the result: that is a warning too, and it is never the quiet line
  const none = figuresWords(null, tr);
  assert.deepEqual([none.warn, none.list], [true, ""]);
  assert.ok(none.text.includes("could not be checked"));
  // why a result waits although its agent delivers without a reading: one sentence for each of the engine's reasons
  assert.deepEqual([...HELD_REASONS], ["figures_not_traced", "figures_not_checked"]);
  const why = HELD_REASONS.map((code) => heldWords(code, tr));
  assert.ok(why.every((s) => s.startsWith("This agent delivers without a reading.")));
  assert.equal(new Set(why).size, HELD_REASONS.length);
  assert.deepEqual([heldWords(null, tr), heldWords(undefined, tr), heldWords("something_new", tr)], ["", "", ""]);
  // and the account of the run says it in the past, differently for the two
  const told = HELD_REASONS.map((reason) => runEventWords({ at: 1, kind: "held", reason }, tr));
  assert.ok(told[0].includes("were not found in what it read") && told[1].includes("could not be checked"));
});

// ---- a team: a plan of steps, each done by one of its owner's own agents ------------------------------------------
const AG = (n) => `ag_${String(n).padStart(20, "0")}`;
const step = (id, agent, over = {}) => ({ id, kind: agent ? "agent" : "review", agent_id: agent || null, title: "", needs: [], when: null,
  on_error: "stop", retries: 0, ...over });
const team = (steps, over = {}) => ({ ...emptyTeam(), name: "Month end", team: { steps, limits: usualLimits() }, ...over });
const listed_ = (id, over = {}) => ({ id, name: `Agent ${id.slice(-1)}`, description: "", state: "active", kind: "agent",
  owner: { id: "u_me", name: "Me" }, current_version: 1, active_version: 1, pending_changes: false, schedule: null, next_run_at: null,
  last_run: null, problems_count: 0, created_at: 0, updated_at: 0, ...over });

test("a stored plan is read as carefully as the rest of a document, and a team is saved with a plan and nothing else", () => {
  assert.equal(readPlan(undefined), null);
  assert.equal(readPlan({ steps: "all of them" }), null);
  assert.equal(readConfig({ name: "An agent" }).team, undefined);               // an agent has no plan, not an empty one
  const read = readPlan({ steps: [{ id: "a", agent_id: AG(1), needs: ["x", 7], when: { step: "x", is: "the model says so" }, retries: 9,
    on_error: "ask" }, { id: "r", kind: "review", agent_id: AG(2), title: 4, when: { step: "a", is: "failed" } }, "nonsense", { kind: "agent" }],
  limits: { calls: 100000, tokens: "many", minutes: 1 } });
  assert.deepEqual(read.steps, [
    { id: "a", kind: "agent", agent_id: AG(1), title: "", needs: ["x"], when: null, on_error: "stop", retries: TEAM_LIMITS.retries },
    { id: "r", kind: "review", agent_id: null, title: "", needs: [], when: { step: "a", is: "failed" }, on_error: "stop", retries: 0 }]);
  assert.deepEqual(read.limits, { calls: TEAM_RUN_LIMITS.calls[1], tokens: TEAM_RUN_LIMITS.tokens[2], minutes: TEAM_RUN_LIMITS.minutes[0] });
  assert.deepEqual(usualLimits(), { calls: 120, tokens: 1500000, minutes: 240 });
  // what is sent: no work of its own, a reading without an agent or tries, and no wait for a step that is gone
  const draft = team([step("a", AG(1), { title: "  Bank   reconciliation " }),
    step("r", null, { agent_id: AG(9), needs: ["a", "a", "gone", "r"], retries: 2, on_error: "continue", when: { step: "gone", is: "done" } })],
  { responsibilities: ["Do it all"], instructions: "Deliver.", abilities: ["send_email"], knowledge: ["closing"] });
  const sent = toSave(draft);
  assert.deepEqual([sent.responsibilities, sent.instructions, sent.abilities, sent.knowledge], [[], "", [], []]);
  assert.deepEqual(sent.team.steps, [
    { id: "a", kind: "agent", agent_id: AG(1), title: "Bank reconciliation", needs: [], when: null, on_error: "stop", retries: 0 },
    { id: "r", kind: "review", agent_id: null, title: "", needs: ["a"], when: null, on_error: "stop", retries: 0 }]);
  assert.equal("team" in toSave({ ...emptyConfig(), name: "An agent" }), false);
  assert.ok(sameConfig(readConfig(JSON.parse(JSON.stringify(sent))), sent));    // what is saved is read back as the same thing
  assert.equal(sameConfig(sent, { ...sent, team: { ...sent.team, limits: { ...sent.team.limits, calls: 5 } } }), false);
});

test("the form says what is wrong with a plan before anything is sent, by the step it is about", () => {
  const agents = [listed_(AG(1)), listed_(AG(2), { state: "paused" }), listed_(AG(3), { owner: { id: "u_other", name: "Other" } }),
    listed_(AG(4), { kind: "team" })];
  const found = (draft, known = agents) => teamProblems(draft, known, "u_me").map((p) => [p.code, p.name]);
  assert.deepEqual(found({ ...emptyTeam() }), [["no_name", undefined], ["team_no_work", undefined]]);
  assert.deepEqual(found(team([step("a", AG(1)), step("b", AG(1), { needs: ["a"] })])), []);
  // the agents a plan names, as the workspace has them now
  assert.deepEqual(found(team([step("a", AG(1)), step("b", null, { kind: "agent" }), step("c", AG(2)), step("d", AG(3)), step("e", AG(4)),
    step("f", AG(9))])), [["team_step_no_agent", "b"], ["team_agent_not_active", "c"], ["team_agent_not_yours", "d"],
    ["team_agent_is_a_team", "e"], ["team_agent_missing", "f"]]);
  assert.deepEqual(found(team([step("a", AG(9))]), []), []);                    // the list has not loaded: nothing is called gone
  // the plan as a plan
  assert.deepEqual(found(team([step("a", AG(1), { needs: ["z"] })])), [["team_unknown_step", "a"]]);
  assert.deepEqual(found(team([step("a", AG(1)), step("r", null)])), [["team_reading_needs_nothing", "r"]]);
  assert.deepEqual(found(team([step("r", null, { needs: ["r"] })])), [["team_no_work", undefined], ["team_unknown_step", "r"],
    ["team_missing_input", "r"]]);
  assert.deepEqual(found(team([step("a", AG(1), { needs: ["b"] }), step("b", AG(1), { needs: ["a"] })])), [["team_cycle", undefined]]);
  const chain = (n) => Array.from({ length: n }, (_, i) => step(`s${i}`, AG(1), { needs: i ? [`s${i - 1}`] : [] }));
  assert.deepEqual(found(team(chain(TEAM_LIMITS.depth))), []);
  assert.deepEqual(found(team(chain(TEAM_LIMITS.depth + 1))), [["team_too_deep", undefined]]);
  const many = Array.from({ length: TEAM_LIMITS.agents + 1 }, (_, i) => listed_(AG(10 + i)));
  assert.deepEqual(found(team(many.map((a, i) => step(`s${i}`, a.id))), many), [["team_too_many_agents", undefined]]);
  assert.deepEqual(found(team([step("a", AG(1)), step("b", AG(1), { when: { step: "a", is: "done" } })])), [["team_condition_not_before", "b"]]);
  assert.deepEqual(found(team([step("a", AG(1)), step("b", AG(1), { needs: ["a"], when: { step: "a", is: "done" } })])), []);
  assert.deepEqual(found(team([step("a", AG(1), { title: "Use {{today}}" })])), [["placeholder", undefined]]);
  // what the checks stand on
  const steps = [step("a", AG(1)), step("b", AG(1), { needs: ["a"] }), step("c", AG(1), { needs: ["b"] }), step("d", AG(1))];
  assert.deepEqual([...stepsBefore(steps, "c")].sort(), ["a", "b"]);
  assert.deepEqual([[...stepsBefore(steps, "d")], stepsBefore(steps, "nowhere"), planDepth(steps), planDepth([])], [[], null, 3, 0]);
  const round = [step("a", AG(1), { needs: ["b"] }), step("b", AG(1), { needs: ["a"] })];
  assert.deepEqual([stepsBefore(round, "a"), planDepth(round)], [null, 0]);
  assert.deepEqual([newStepId([]), newStepId([{ id: "s1" }, { id: "s3" }]), newStepId([{ id: "s2" }, { id: "s3" }, { id: "a" }])], ["s1", "s4", "s4"]);
});

test("a plan, a condition, a step of a run and why it did not finish are said in the reader's words", () => {
  assert.deepEqual([...OUTCOMES], ["done", "failed", "exceptions", "no_exceptions", "figures_not_traced"]);
  const options = OUTCOMES.map((o) => outcomeWords(o, tr));
  const sentences = OUTCOMES.map((o) => whenWords({ step: "a", is: o }, tr));
  assert.equal(new Set([...options, ...sentences]).size, 2 * OUTCOMES.length);
  assert.ok(sentences.every((s) => s.startsWith("Only if ") && s.includes("“{name}”")));      // the step's name is the page's to fill
  assert.deepEqual([...TEAM_STEP_STATES], ["pending", "running", "asking", "done", "failed", "stopped", "skipped"]);
  assert.equal(new Set(TEAM_STEP_STATES.map((st) => teamStepWords(st, tr))).size, TEAM_STEP_STATES.length);
  assert.equal(teamStepWords("something_new", tr), "something_new");
  // why a step was not run or did not finish: the plan's own reasons, a reason a run ends for, a refusal at its start
  for (const code of TEAM_STEP_REASONS) assert.ok(teamStepReasonWords(code, tr), code);
  assert.equal(teamStepReasonWords("cancelled", tr), runReasonWords("cancelled", tr));
  assert.equal(teamStepReasonWords("agent_not_active", tr), refusalWords("agent_not_active", tr));
  assert.equal(teamStepReasonWords("team_in_team", tr), "A team is not a step of a team.");
  for (const none of [null, undefined, "", "llm_unavailable"]) assert.equal(teamStepReasonWords(none, tr), null);   // its own run says that
  for (const code of ["team_not_ready", "team_in_team", "test_team", "approval_no_changes"]) assert.ok(refusalWords(code, tr), code);
  assert.ok(consequenceWords("continues", 0, tr).includes("Nothing is delivered"));
  assert.equal(runEventWords({ at: 1, kind: "started", how: "team", by: "Sara" }, tr), "Started as a step of a team's plan.");
  assert.equal(tr(PLAN_STEP_WORDS), "Its plan is carried out, step by step");
  // the name a step goes by: its own, its agent's, or its place
  const known = new Map([[AG(1), "Bank agent"]]);
  assert.deepEqual([stepName(step("a", AG(1), { title: "Reconcile" }), 0, known, tr), stepName(step("a", AG(1)), 0, known, tr),
    stepName(step("a", AG(2)), 2, known, tr), stepName(step("r", null), 3, known, tr)], ["Reconcile", "Bank agent", "Step 3", "Reading 4"]);
  assert.deepEqual(TEAM_LIMITS, { steps: 12, needs: 6, title: 80, retries: 2, depth: 6, agents: 8 });
});

// ---- a flow: steps the Desk does by its own code, a person's approval, a communication, a notification ------------
const reads = (id, source, over = {}) => step(id, null, { kind: "data", source, ...over });
const uses = (id, name, over = {}) => step(id, null, { kind: "ability", ability: name, ...over });
const agrees = (id, over = {}) => step(id, null, { kind: "approval", ...over });
const tellsThem = (id, over = {}) => step(id, null, { kind: "notify", to: "me", text: "The books were read.", ...over });
const sendsThem = (id, needs, over = {}) => step(id, null, { kind: "message", to: "admins", text: "", needs, ...over });
const figure = (about, name, op, value) => ({ step: about, figure: name, op, value });
const RECEIVABLES = { id: "receivables", title: "What customers owe, by age", figures: [{ id: "total", unit: "money" },
  { id: "over_30", unit: "money" }, { id: "over_90", unit: "money" }, { id: "paid_ahead", unit: "money" }] };
const KPI_SOURCE = { id: "kpis", title: "The KPI scorecard", figures: [{ id: "dso", unit: "days", name: "Days sales outstanding" },
  { id: "gross_margin", unit: "percent", name: "Gross margin" }, { id: "current_ratio", unit: "ratio", name: "Current ratio" }] };
// the catalogue as the engine gives it: what may be a step by itself, and the data sources that stand on an ability
const CATALOGUE = [
  ability("ageing_report", { direct: false, sources: [RECEIVABLES] }),
  ability("financial_kpis", { kind: "calculate", direct: true, sources: [KPI_SOURCE] }),
  ability("month_end_close", { direct: true }), ability("prepare_month_end_close", { kind: "create", direct: true }),
  ability("cash_runway", { kind: "calculate", direct: true, state: "ability_off" }),
  ability("gmail_send", { kind: "write", needs_approval: true, sends_out: true, direct: false }),
];

test("a step of each kind is read, checked and sent with what its kind holds and nothing else", () => {
  assert.deepEqual([...STEP_KINDS], ["agent", "data", "ability", "review", "approval", "message", "notify"]);
  assert.deepEqual([[...RESULT_KINDS], [...CHECKPOINT_KINDS], [...TELLING_KINDS]], [["agent", "data", "ability"], ["review", "approval"],
    ["message", "notify"]]);
  assert.deepEqual([[...COMPARISONS], MESSAGE_CHARS], [["gt", "gte", "lt", "lte"], 500]);
  const read = readPlan({ steps: [
    { id: "d", kind: "data", source: "receivables", agent_id: AG(1), ability: "gmail_send", to: "everyone", text: "x" },
    { id: "c", kind: "ability", ability: "month_end_close", source: "kpis" },
    { id: "ok", kind: "approval", needs: ["d"], text: "Go on." },
    { id: "m", kind: "message", to: "admins", text: "For your reading.", needs: ["d"], when: figure("d", "over_30", "gt", 5000) },
    { id: "n", kind: "notify", to: "the whole company", text: 7, when: { step: "d", figure: "over_30", op: "about", value: 1 } },
    { id: "x", kind: "send_email", to: "me" }] });
  // each keeps what its kind holds: no agent beside a data source, no address a person could have typed
  assert.deepEqual(read.steps.map((s) => Object.keys(s).filter((k) => ["agent_id", "source", "ability", "to", "text"].includes(k) && s[k] !== null).sort()),
    [["source"], ["ability"], [], ["text", "to"], ["text"], []]);
  assert.deepEqual([read.steps[3].when, read.steps[4].when, read.steps[4].to, read.steps[5].kind],
    [figure("d", "over_30", "gt", 5000), null, null, "agent"]);
  // a number still to be typed is kept as a condition that is not finished, not dropped
  const typing = readWhen({ step: "d", figure: "over_30", op: "gt", value: null });
  assert.ok(typing && Number.isNaN(typing.value));
  assert.deepEqual([readWhen({ step: "d", is: "done" }), readWhen({ step: "d" }), readWhen({ figure: "x", op: "gt", value: 1 }), readWhen(null)],
    [{ step: "d", is: "done" }, null, null, null]);
  // whether the engine would take a step as a step at all
  assert.deepEqual([reads("d", "receivables"), reads("d", null), uses("c", "month_end_close"), uses("c", null), tellsThem("n"),
    tellsThem("n", { text: "  " }), tellsThem("n", { to: null }), sendsThem("m", ["d"]), sendsThem("m", ["d"], { to: null }), agrees("ok"),
    step("a", AG(1)), step("a", null, { kind: "agent" }), tellsThem("n", { when: figure("d", "over_30", "gt", NaN) })].map(stepFinished),
  [true, false, true, false, true, false, false, true, false, true, true, false, false]);
  // what is sent: each kind with its own fields, the words trimmed, an empty covering text left out
  const sent = toSave(team([reads("d", "receivables", { agent_id: AG(1) }), agrees("ok", { needs: ["d"], on_error: "continue", retries: 2 }),
    uses("c", "prepare_month_end_close", { needs: ["ok"] }), sendsThem("m", ["d"], { text: "   " }),
    tellsThem("n", { text: "  Done.  ", needs: ["m"], on_error: "continue", retries: 1 })])).team.steps;
  assert.deepEqual(sent.map((s) => Object.keys(s).filter((k) => !["id", "kind", "title", "needs", "when", "on_error", "retries"].includes(k)).sort()),
    [["agent_id", "source"], ["agent_id"], ["ability", "agent_id"], ["agent_id", "to"], ["agent_id", "text", "to"]]);
  assert.deepEqual([sent.map((s) => s.agent_id), sent[4].text, [sent[1].on_error, sent[1].retries], [sent[4].on_error, sent[4].retries]],
    [[null, null, null, null, null], "Done.", ["stop", 0], ["continue", 1]]);
  assert.ok(sameConfig(readConfig(JSON.parse(JSON.stringify(toSave(team([reads("d", "receivables"), tellsThem("n", { needs: ["d"],
    when: figure("d", "over_30", "gte", 5000.5) })]))))), team([reads("d", "receivables"), tellsThem("n", { needs: ["d"], when: figure("d", "over_30", "gte", 5000.5) })])));
  // a working copy is read with the same care: half a plan opens as half a plan
  const half = readConfig({ name: "Month", team: { steps: [{ id: "a", kind: "agent", agent_id: null }, { kind: "data" }, 7] }, half: "written" });
  assert.deepEqual([half.name, half.team.steps.map((s) => [s.id, s.kind, s.agent_id])], ["Month", [["a", "agent", null]]]);
  assert.deepEqual(readConfig([]).name, "");
});

test("a flow is refused in the form for what the engine refuses it for", () => {
  const agents = [listed_(AG(1))];
  const found = (steps, catalogue = CATALOGUE) => teamProblems(team(steps), agents, "u_me", catalogue).map((p) => [p.code, p.name]);
  const d = reads("d", "receivables");
  assert.deepEqual(found([d]), []);                                                    // reading the books is work
  assert.deepEqual(found([agrees("ok"), tellsThem("n", { needs: ["ok"] })]), [["team_no_work", undefined]]);
  // a missing input: a reading or a communication of steps none of which produces anything
  assert.deepEqual(found([d, sendsThem("m", [])]), [["team_missing_input", "m"]]);
  assert.deepEqual(found([d, agrees("ok", { needs: ["d"] }), sendsThem("m", ["ok"])]), [["team_missing_input", "m"]]);
  assert.deepEqual(found([d, step("r", null, { needs: ["d"] }), sendsThem("m", ["d"])]), []);
  // data that does not fit, data this Desk does not have, and a step that is not finished
  assert.deepEqual(found([step("a", AG(1)), tellsThem("n", { needs: ["a"], when: figure("a", "over_30", "gt", 1) })]), [["team_incompatible", "n"]]);
  assert.deepEqual(found([d, tellsThem("n", { needs: ["d"], when: figure("d", "months_left", "lt", 3) })]), [["team_incompatible", "n"]]);
  assert.deepEqual(found([d, tellsThem("n", { needs: ["d"], when: figure("d", "over_30", "gt", 1) })]), []);
  assert.deepEqual(found([reads("k", "kpis"), tellsThem("n", { needs: ["k"], when: figure("k", "dso", "gt", 60) })]), []);
  assert.deepEqual(found([reads("x", "the_ledger_of_another_company")]), [["team_unknown_source", "x"]]);
  assert.deepEqual(found([reads("x", null), uses("y", null), tellsThem("n", { text: "" }), tellsThem("o", { needs: ["x"], when: figure("x", "total", "gt", NaN) })]),
    [["team_step_unfinished", "x"], ["team_step_unfinished", "y"], ["team_step_unfinished", "n"], ["team_step_unfinished", "o"]]);
  // an unauthorised action: an ability that cannot be a step by itself, one nobody knows, one that cannot be used now
  assert.deepEqual(found([uses("x", "gmail_send")]), [["team_ability_not_direct", "x"]]);
  assert.deepEqual(found([uses("x", "ageing_report")]), [["team_ability_not_direct", "x"]]);   // it has to be told what to work on
  assert.deepEqual(found([uses("x", "wire_transfer")]), [["unknown_ability", "x"]]);
  assert.deepEqual(found([uses("x", "cash_runway")]), [["ability_off", "x"]]);
  assert.deepEqual(found([reads("d", "receivables")], CATALOGUE.map((a) => (a.id === "ageing_report" ? { ...a, state: "not_available" } : a))),
    [["not_available", "d"]]);
  assert.deepEqual(found([uses("x", "gmail_send"), reads("y", "nowhere")], []), []);    // the catalogue has not come: nothing is said of it
  // a missing approval: a step that makes something by itself has a person's reading or approval before it
  const makes = (over = {}) => uses("close", "prepare_month_end_close", over);
  assert.deepEqual(found([makes()]), [["team_missing_approval", "close"]]);
  assert.deepEqual(found([reads("k", "kpis"), makes({ needs: ["k"] })]), [["team_missing_approval", "close"]]);
  assert.deepEqual(found([agrees("ok"), makes()]), [["team_missing_approval", "close"]]);          // beside it is not before it
  assert.deepEqual(found([agrees("ok"), makes({ needs: ["ok"] })]), []);
  assert.deepEqual(found([reads("k", "kpis"), step("r", null, { needs: ["k"] }), tellsThem("n", { needs: ["r"] }), makes({ needs: ["n"] })]), []);
  assert.deepEqual(found([uses("c", "month_end_close")]), []);                                    // what only reads needs none
  // an approval asked only on a condition is not before it in every run, unless the step runs only if that approval finished
  const big = figure("k", "dso", "gt", 60);
  const late = agrees("ok", { needs: ["k"], when: big });
  assert.deepEqual(found([reads("k", "kpis"), late, makes({ needs: ["ok"] })]), [["team_missing_approval", "close"]]);
  assert.deepEqual(found([reads("k", "kpis"), late, makes({ needs: ["ok"], when: big })]), [["team_missing_approval", "close"]]);
  assert.deepEqual(found([reads("k", "kpis"), late, makes({ needs: ["ok"], when: { step: "ok", is: "done" } })]), []);
  assert.deepEqual(found([reads("k", "kpis"), late, makes({ needs: ["ok"], when: { step: "ok", is: "failed" } })]), [["team_missing_approval", "close"]]);
  assert.deepEqual(found([reads("k", "kpis"), agrees("first", { needs: ["k"] }), agrees("ok", { needs: ["first"], when: big }),
    makes({ needs: ["ok"] })]), []);                                                               // another one every run comes to
  // error handling where it matters
  const shaky = reads("d", "receivables", { on_error: "continue" });
  assert.deepEqual(found([shaky, tellsThem("n", { needs: ["d"] })]), [["team_missing_error_handling", "n"]]);
  assert.deepEqual(found([shaky, agrees("ok", { needs: ["d"] }), makes({ needs: ["ok", "d"] })]), [["team_missing_error_handling", "close"]]);
  for (const when of [{ step: "d", is: "done" }, { step: "d", is: "failed" }, figure("d", "over_30", "gt", 1)]) {
    assert.deepEqual(found([shaky, tellsThem("n", { needs: ["d"], when })]), []);
  }
  assert.deepEqual(found([shaky, step("a", AG(1), { needs: ["d"] })]), []);            // a step others only read may go on without one
  // a step no run could come to
  const low = figure("d", "over_30", "lt", 1000);
  const high = figure("d", "over_30", "gt", 5000);
  assert.deepEqual(found([d, tellsThem("n", { needs: ["d"], when: low }), tellsThem("o", { needs: ["n"], when: high })]), [["team_unreachable", "o"]]);
  assert.deepEqual(found([d, tellsThem("n", { needs: ["d"], when: figure("d", "over_30", "gte", 1000) }),
    tellsThem("o", { needs: ["n"], when: figure("d", "over_30", "lte", 1000) })]), []);                 // both hold at 1,000
  assert.deepEqual(found([shaky, tellsThem("n", { needs: ["d"], when: { step: "d", is: "failed" } }), tellsThem("o", { needs: ["n"], when: low })]),
    [["team_unreachable", "o"]]);                                                                     // a step that failed read no figure
});

test("two conditions that cannot both hold are told apart from two that can", () => {
  const f = (op, value, name = "over_30", about = "d") => figure(about, name, op, value);
  const is = (outcome, about = "d") => ({ step: about, is: outcome });
  const against = [
    [f("gt", 5000), f("lt", 1000)], [f("gt", 1000), f("lte", 1000)], [f("gte", 1000), f("lt", 1000)], [f("gt", 1000), f("lt", 1000)],
    [f("gte", 1000.01), f("lte", 1000)],
    [is("done"), is("failed")], [is("exceptions"), is("no_exceptions")], [is("failed"), is("exceptions")], [is("failed"), is("no_exceptions")],
    [is("failed"), is("figures_not_traced")], [is("failed"), f("gt", 1)],
  ];
  const together = [
    [f("gte", 1000), f("lte", 1000)], [f("gt", 1000), f("gt", 5000)], [f("lt", 1000), f("lte", 5)], [f("gt", 1000), f("lt", 1000.01)],
    [f("gte", 1000.004), f("lte", 1000)],                           // to the cent, as the engine compares: the same number twice
    [f("gt", 5000), f("lt", 1000, "over_90")], [f("gt", 5000), f("lt", 1000, "over_30", "other")], [is("done"), is("exceptions")],
    [is("done"), is("done")], [is("failed"), is("failed")], [is("done"), f("gt", 1)], [is("exceptions"), is("figures_not_traced")],
    [is("done"), is("failed", "other")],
  ];
  // asked either way round, the answer is the same
  assert.deepEqual(against.map(([a, b]) => [conditionsAgainst(a, b), conditionsAgainst(b, a)]), against.map(() => [true, true]));
  assert.deepEqual(together.map(([a, b]) => [conditionsAgainst(a, b), conditionsAgainst(b, a)]), together.map(() => [false, false]));
});

test("the rows a plan runs in, what moving a step tidies away, and how often a run waits for a person", () => {
  const plan = [reads("d", "receivables"), reads("k", "kpis"), step("a", AG(1), { needs: ["d"] }), agrees("ok", { needs: ["a", "k"] }),
    tellsThem("n", { needs: ["ok"] }), tellsThem("o")];
  assert.deepEqual(planRows(plan).map((row) => row.map((s) => s.id)), [["d", "k", "o"], ["a"], ["ok"], ["n"]]);
  assert.deepEqual(planRows([]), []);
  // a plan that goes round, waits for a step below it or names one that is not there has no rows: there is nothing to draw
  assert.deepEqual(planRows([step("a", AG(1), { needs: ["b"] }), step("b", AG(1), { needs: ["a"] })]), []);
  assert.deepEqual(planRows([step("a", AG(1), { needs: ["gone"] })]), []);
  assert.equal(planWaits(plan), 1);
  assert.equal(planWaits([...plan, sendsThem("m", ["a"]), step("r", null, { needs: ["a"] })]), 3);
  // moved above the step it waited for: the wait goes, and so does a condition that is no longer about an earlier step
  const moved = tidySteps([tellsThem("n", { needs: ["d"], when: figure("d", "over_30", "gt", 1) }), reads("d", "receivables"),
    tellsThem("o", { needs: ["d", "n", "o", "gone"], when: { step: "n", is: "done" } }),
    tellsThem("p", { needs: ["o"], when: figure("d", "over_30", "lt", 9) }), tellsThem("q", { needs: ["d"], when: { step: "o", is: "done" } })]);
  assert.deepEqual(moved.map((s) => [s.id, s.needs, s.when && s.when.step]),
    [["n", [], null], ["d", [], null], ["o", ["d", "n"], "n"], ["p", ["o"], "d"], ["q", ["d"], null]]);
  assert.deepEqual(planRows(moved).map((row) => row.map((s) => s.id)), [["n", "d"], ["o", "q"], ["p"]]);
  assert.deepEqual(tidySteps(plan), plan);                                             // a plan in order is left as it is
});

test("undo and redo: what was typed in one go is one change, and adding, moving or removing a step always is one", () => {
  const p = (...ids) => ({ steps: ids.map((id) => tellsThem(id)), limits: usualLimits() });
  const titled = (plan, title) => ({ ...plan, steps: plan.steps.map((s, i) => (i === 0 ? { ...s, title } : s)) });
  const a = p("a");
  let h = emptyHistory();
  assert.deepEqual([historyUndo(h, a), historyRedo(h, a)], [null, null]);
  // typing a heading, a letter at a time: one change to take back
  let now = 1000;
  let current = a;
  for (const title of ["R", "Re", "Rea", "Read"]) {
    const next = titled(a, title);
    h = historyChange(h, current, next, now);
    current = next;
    now += 150;
  }
  assert.deepEqual([h.past.length, h.past[0].steps[0].title, current.steps[0].title], [1, "", "Read"]);
  // after a pause it is another change; and a step added at once is one too, however soon
  h = historyChange(h, current, titled(a, "Read it"), now + HISTORY_TYPING_MS);
  current = titled(a, "Read it");
  const added = { ...current, steps: [...current.steps, tellsThem("b")] };
  h = historyChange(h, current, added, now + HISTORY_TYPING_MS + 1);
  assert.equal(h.past.length, 3);
  // back, back, forth: the plans come in the order they were
  let back = historyUndo(h, added);
  assert.deepEqual(back[1].steps.map((s) => [s.id, s.title]), [["a", "Read it"]]);
  back = historyUndo(back[0], back[1]);
  assert.equal(back[1].steps[0].title, "Read");
  const forth = historyRedo(back[0], back[1]);
  assert.deepEqual([forth[1].steps[0].title, forth[0].future.length, forth[0].past.length], ["Read it", 1, 2]);
  // a change made after going back is a change of its own, and what was undone is gone
  const other = historyChange(back[0], back[1], titled(a, "Other"), now + 5 * HISTORY_TYPING_MS + 1);
  assert.deepEqual([other.future.length, other.past.length, historyRedo(other, titled(a, "Other"))], [0, 2, null]);
  const again = historyChange(other, titled(a, "Other"), titled(a, "Other!"), now + 5 * HISTORY_TYPING_MS + 2);
  assert.equal(again.past.length, 2);                                                  // typed on at once: still that one change
  // a kind that changes is not typing, and neither is a step in another place
  const swapped = historyChange(again, titled(a, "Other!"), { ...a, steps: [reads("a", "receivables")] }, now + 5 * HISTORY_TYPING_MS + 3);
  assert.equal(swapped.past.length, 3);
  // what can be taken back has an end
  let long = emptyHistory();
  let at = p("a");
  for (let i = 0; i < HISTORY_KEPT + 20; i += 1) {
    const next = p("a", ...Array.from({ length: (i % 3) + 1 }, (_, k) => `s${k}`));
    long = historyChange(long, at, next, i * 10 * HISTORY_TYPING_MS);
    at = next;
  }
  assert.equal(long.past.length, HISTORY_KEPT);
});

test("a flow's steps, figures and conditions are said in the reader's words", () => {
  const catalog = planCatalog([{ id: AG(1), name: "Bank agent" }], CATALOGUE);
  assert.deepEqual([[...catalog.sources.keys()], catalog.abilities.get("month_end_close").direct, catalog.agents.get(AG(1))],
    [["receivables", "kpis"], true, "Bank agent"]);
  // what a step goes by: its own heading, or what it reads or uses, or what it is and its place
  assert.deepEqual([reads("d", "receivables"), reads("d", "nowhere"), uses("c", "month_end_close"), uses("c", "gone"), agrees("ok"),
    sendsThem("m", []), tellsThem("n"), tellsThem("n", { title: "Tell finance" }), step("a", AG(1))].map((s, i) => stepName(s, i, catalog, tr)),
  ["What customers owe, by age", "Financial data 2", "Title of month_end_close", "Ability 4", "Approval 5", "Communication 6", "Notification 7",
    "Tell finance", "Bank agent"]);
  assert.equal(new Set(STEP_KINDS.map((k) => kindWords(k, tr))).size, STEP_KINDS.length);
  // a figure: the page's own words, the KPIs page's name for a KPI, or its id where there are none
  assert.deepEqual([figureWords(RECEIVABLES, "over_30", tr), figureWords(KPI_SOURCE, "dso", tr), figureWords(RECEIVABLES, "new_figure", tr),
    figureWords(undefined, "over_30", tr)], ["What customers have owed for more than 30 days", "Days sales outstanding", "new_figure", "over_30"]);
  for (const [source, figures] of Object.entries(FIGURE_WORDS)) {
    assert.equal(new Set(Object.values(figures)).size, Object.keys(figures).length, source);
  }
  assert.deepEqual([...UNITS], ["money", "count", "months", "days", "percent", "ratio", "number"]);
  assert.deepEqual(UNITS.map((u) => unitWords(u, "SAR", tr)), ["SAR", "", "months", "days", "%", "", ""]);
  const plan = [reads("d", "receivables"), step("a", AG(1))];
  assert.deepEqual([sourceOf(plan, "d", catalog)?.id, sourceOf(plan, "a", catalog), sourceOf(plan, "gone", catalog)], ["receivables", undefined, undefined]);
  // a comparison as a choice and a condition as a sentence the page fills in
  assert.equal(new Set(COMPARISONS.map((op) => comparisonWords(op, tr))).size, COMPARISONS.length);
  const sentences = COMPARISONS.map((op) => whenWords(figure("d", "over_30", op, 5000), tr));
  assert.equal(new Set(sentences).size, COMPARISONS.length);
  assert.ok(sentences.every((s) => s.startsWith("Only if “{figure}”") && s.includes("{value}") && !s.includes("{name}")));
  // what a person was asked for in the middle of a plan, in a run's account and in the feed
  assert.deepEqual([...ASKED_FOR], ["review", "reading", "go_ahead", "sending", "action"]);
  const asked = ASKED_FOR.map((what) => runEventWords({ at: 1, kind: "asked", what, title: "Send an email" }, tr));
  assert.equal(new Set(asked).size, ASKED_FOR.length);
  const fed = ASKED_FOR.map((what) => feedWords({ at: 1, kind: "approval", event: "asked", what, agent: { id: "a", name: "Month end", deleted: false },
    title: "Send an email" }, tr));
  assert.equal(new Set(fed).size, ASKED_FOR.length);
  assert.ok(consequenceWords("sends", 2, tr).includes("2") && consequenceWords("continues", 0, tr).includes("this decision"));
  for (const code of ["team_no_work", "team_missing_input", "team_unknown_source", "team_incompatible", "team_missing_approval",
    "team_missing_error_handling", "team_ability_not_direct", "team_step_unfinished", "team_unreachable"]) {
    const words = problemWords({ field: "team", code, message: "the engine's own words", name: "s1" }, "Read the books", tr);
    assert.ok(words && words !== "the engine's own words", code);
  }
  assert.ok(refusalWords("team_ability_not_direct", tr));
});

test("something saved is offered by its kind and its name, and asked for in an address only as a kind and an id", () => {
  // each kind has a heading of its own, and one thing of each is said in full
  assert.equal(new Set(SAVED_KINDS.map((k) => savedKindWords(k, tr))).size, SAVED_KINDS.length);
  const one = SAVED_KINDS.map((kind) => savedThingWords({ kind, name: "Spend board" }, tr));
  assert.equal(new Set(one).size, SAVED_KINDS.length);
  assert.equal(savedThingWords({ kind: "dashboard", name: "Spend board" }, tr), "The dashboard “Spend board”");
  assert.equal(savedThingWords({ kind: "close", name: "2026-11" }, tr), "The month-end close, last opened for 2026-11");
  // the KPIs that have a target are one thing in a workspace, with no name of its own
  assert.ok(!savedThingWords({ kind: "kpis", name: "" }, tr).includes("“"));
  for (const words of one) assert.ok(!words.includes("{name}"), words);
  // the address of the new-agent page: `?from=kind:id`, and nothing that is not a kind and an id
  assert.deepEqual(savedFromAddress("dashboard:db_611322fddde24288a37d"), { kind: "dashboard", id: "db_611322fddde24288a37d" });
  assert.deepEqual(savedFromAddress("kpis:targets"), { kind: "kpis", id: "targets" });
  for (const wrong of [null, "", "dashboard", "dashboard:", ":db_1", "datasets:ds_1", "dashboard:../etc", "dashboard:db 1",
    "dashboard:" + "x".repeat(81), "DASHBOARD:db_1", "dashboard:db_1?x=1", "dashboard:<script>"]) {
    assert.equal(savedFromAddress(wrong), null, String(wrong));
  }
  // what such a draft leaves for the person to decide, beyond what any draft does
  const titles = new Map();
  const left = questionWords({ code: "saved_left_out", step: 0, names: ["By key", "Paid to IBAN"], count: 4 }, titles, tr, "en-GB");
  assert.ok(left.startsWith("4 of its widgets") && left.includes("among them: By key and Paid to IBAN."), left);
  const uncounted = questionWords({ code: "saved_left_out", step: 0, names: [], count: 2 }, titles, tr, "en-GB");
  assert.ok(uncounted.startsWith("2 of its widgets") && !uncounted.includes("among them") && !uncounted.includes("{"), uncounted);
  const said = ["saved_left_out", "saved_words_not_taken", "saved_timetable_not_taken"].map((code) =>
    questionWords({ code, step: 0, names: ["question"], count: 1 }, titles, tr, "en-GB"));
  assert.equal(new Set(said).size, 3);
  for (const [i, words] of said.entries()) assert.ok(words && !words.startsWith("saved_") && !words.includes("{"), String(i));
  assert.ok(refusalWords("saved_name_refused", tr).includes("Rename it"));
});

test("a rule from a policy is kept with where it is from, and every code of a reading has its sentence", () => {
  const proposal = { n: 2, policy: "Expense policy.md", section: "2. Approval limits", page: 3,
    quote: "Expenses over SAR 5,000 must be approved by the Finance Manager.", rule: "Flag every expense over SAR 5,000 with no approval recorded.",
    read: "restated", note: {}, unclear: [], check: ["meaning"], conflicts: [] };
  // approving keeps the sentence and where it is from, and nothing else of the proposal
  const rule = approvedRule(proposal);
  assert.deepEqual(rule, { text: proposal.rule, policy: "Expense policy.md", section: "2. Approval limits", page: 3, quote: proposal.quote });
  // a draft with rules is saved with them, their words trimmed; a rule emptied in the form is a rule taken out
  const draft = { ...emptyConfig(), name: "Expense review", responsibilities: ["Review the month's expenses."],
    policy_rules: [{ ...rule, text: "  Flag every expense   over SAR 5,000. " }, { ...rule, text: "   " }] };
  assert.deepEqual(toSave(draft).policy_rules, [{ ...rule, text: "Flag every expense over SAR 5,000." }]);
  // an agent with none is sent, and read, without the field: its document is what it was before there were such rules
  assert.ok(!("policy_rules" in toSave({ ...draft, policy_rules: [] })) && !("policy_rules" in toSave(emptyConfig())));
  assert.ok(!("policy_rules" in readConfig({ name: "x" })) && !("policy_rules" in readConfig({ name: "x", policy_rules: [] })));
  assert.deepEqual(readConfig(toSave(draft)).policy_rules, toSave(draft).policy_rules);
  // what is not a rule is not read as one; a page that is no page is no page
  assert.deepEqual(readConfig({ name: "x", policy_rules: [{ text: "A rule.", policy: "P", page: 0, quote: 7 }, { text: "No policy." }, "words", null] })
    .policy_rules, [{ text: "A rule.", policy: "P", section: "", page: null, quote: "" }]);
  // changing a rule's words is a change to save; a placeholder in one is refused before the engine is asked
  assert.ok(!sameConfig(draft, { ...draft, policy_rules: [{ ...rule, text: "Flag every expense over SAR 9,000." }] }));
  assert.ok(draftProblems({ ...draft, abilities: ["a"], policy_rules: [{ ...rule, text: "Quote {{steps.work.output}}." }] }, [ability("a")])
    .some((p) => p.code === "placeholder"));
  // a team has no rules of its own
  assert.ok(!("policy_rules" in toSave({ ...emptyTeam(), name: "Month end", policy_rules: [rule] })));
  assert.equal(LIMITS.policyRules, 12);

  // where a rule is from, with what the document has
  assert.equal(policyPlaceWords(rule, tr), "From “Expense policy.md”, under “2. Approval limits”, page 3");
  assert.equal(policyPlaceWords({ ...rule, page: null }, tr), "From “Expense policy.md”, under “2. Approval limits”");
  assert.equal(policyPlaceWords({ ...rule, section: "" }, tr), "From “Expense policy.md”, page 3");
  assert.equal(policyPlaceWords({ ...rule, section: "", page: null }, tr), "From “Expense policy.md”");
  // the same as a sentence and what goes into it, for a page that sets each name apart from the words around it
  assert.deepEqual(policyPlace(rule), ["From “{policy}”, under “{section}”, page {page}", { policy: "Expense policy.md", section: "2. Approval limits", page: 3 }]);
  // a sentence for every code the engine can answer with, each its own
  const sentences = [
    ...POLICY_READ_AS.map((code) => policyReadWords(code, tr)),
    ...POLICY_UNCLEAR.map((code) => policyUnclearWords({ code, words: ["promptly", "21"] }, tr, "en-GB")),
    ...POLICY_CHECK.map((code) => policyCheckWords(code, tr)),
    ...POLICY_LEFT_OUT.map((code) => policyLeftOutWords(code, 3, tr)),
    policyConflictWords({ with: "proposed", n: 4 }, undefined, tr), policyConflictWords({ with: "existing", n: 1 }, "Flag expenses over SAR 3,000.", tr),
    ...["model:", "rules:no_model", "rules:sealed", "rules:unreadable_reply"].map((s) => policySourceWords({ source: s.split(":")[0], why_rules: s.split(":")[1] || null }, tr)),
    ...["policy_not_ready", "policy_no_text", "policy_name_refused"].map((code) => refusalWords(code, tr)),
  ];
  assert.equal(new Set(sentences).size, sentences.length);
  for (const words of sentences) assert.ok(words && !words.includes("{") && !/^[a-z_]+$/.test(words), String(words));
  assert.ok(policyUnclearWords({ code: "vague_words", words: ["promptly", "where possible"] }, tr, "en-GB").includes("“promptly” and “where possible”"));
  assert.ok(policyConflictWords({ with: "proposed", n: 4 }, undefined, tr).startsWith("Rule 4 of this list"));
  assert.ok(policyConflictWords({ with: "existing", n: 1 }, "Flag expenses over SAR 3,000.", tr).includes("“Flag expenses over SAR 3,000.”"));
  assert.equal(policySourceWords({ source: "rules", why_rules: "no_api_key" }, tr), policySourceWords({ source: "rules", why_rules: "no_model" }, tr));
  // the room an agent's own rules and its rules from policies share, counted as the engine counts it
  // (engine/tests/test_agent_studio_interface.py holds the same three rules to the same number)
  const three = [rule, { ...rule, page: null }, { text: "List travel booked late.", policy: "Travel policy", section: "", page: null, quote: "" }];
  assert.equal(rulesChars("Use exact arithmetic.", []), 21);
  assert.equal(rulesChars("", three), POLICY_RULES_HEADING_CHARS + 1 + 2 + [
    "1. Flag every expense over SAR 5,000 with no approval recorded. (policy “Expense policy.md”, section “2. Approval limits”, page 3)",
    "2. Flag every expense over SAR 5,000 with no approval recorded. (policy “Expense policy.md”, section “2. Approval limits”)",
    "3. List travel booked late. (policy “Travel policy”)"].join("\n").length);
  assert.equal(rulesChars("", three), 428);
  assert.equal(rulesChars("Use exact arithmetic.", three), 21 + 428);
  // an unknown code is shown as it is, never as an empty line
  assert.equal(policyCheckWords("something_new", tr), "something_new");
  assert.deepEqual(POLICY_AGAINST, { rules: 40, chars: 600 });
});

test("the setting for memory is a switch and an age, sent only where it says something, and its words say what a run is told", () => {
  const draft = { ...emptyConfig(), name: "Credit watch", responsibilities: ["List who is over their limit."], abilities: ["calc_arithmetic"] };
  // with no setting an agent is told what bears on its task, however old; the document it is saved as has no field for it
  assert.deepEqual(memoryUse(draft), { use: true, max_age_days: null });
  assert.equal("memory" in toSave(draft), false);
  assert.equal("memory" in toSave({ ...draft, memory: { use: true, max_age_days: null } }), false);
  assert.ok(sameConfig(draft, { ...draft, memory: { use: true, max_age_days: null } }));          // an untouched form is not a change
  // switched off, or with an age, it is sent as it is and is a change
  assert.deepEqual(toSave({ ...draft, memory: { use: false, max_age_days: null } }).memory, { use: false, max_age_days: null });
  assert.deepEqual(toSave({ ...draft, memory: { use: true, max_age_days: 90 } }).memory, { use: true, max_age_days: 90 });
  assert.deepEqual(toSave({ ...draft, memory: { use: false, max_age_days: 90 } }).memory, { use: false, max_age_days: 90 });   // the age is kept for when it is on again
  assert.equal(sameConfig(draft, { ...draft, memory: { use: false, max_age_days: null } }), false);
  // read back as it was kept; what the engine would not take is read as no setting, never as a number of the form's own
  assert.deepEqual(readConfig({ ...toSave(draft), memory: { use: true, max_age_days: 30 } }).memory, { use: true, max_age_days: 30 });
  assert.deepEqual(readConfig({ ...toSave(draft), memory: { use: false, max_age_days: null } }).memory, { use: false, max_age_days: null });
  for (const kept of [undefined, null, "all", { use: true }, { use: true, max_age_days: null }, { use: true, max_age_days: 0 },
    { use: true, max_age_days: 1.5 }, { use: true, max_age_days: "30" }, { use: true, max_age_days: LIMITS.memoryDays + 1 }]) {
    assert.equal(readConfig({ ...toSave(draft), memory: kept }).memory, undefined, JSON.stringify(kept));
  }
  assert.equal(readConfig({ ...toSave(draft), memory: { use: true, max_age_days: LIMITS.memoryDays } }).memory.max_age_days, 3650);
  // a team is told nothing and has no setting: one that came with the document is not sent back
  const team = { ...emptyTeam(), name: "Month end", memory: { use: false, max_age_days: null } };
  assert.equal("memory" in toSave(team), false);
  assert.equal("memory" in readConfig({ ...toSave(emptyTeam()), memory: { use: false, max_age_days: null } }), false);

  // the ages the form offers are whole days within what the engine takes, shortest first
  assert.deepEqual([...MEMORY_AGES], [30, 90, 180, 365]);
  assert.ok(MEMORY_AGES.every((d) => Number.isInteger(d) && d >= 1 && d <= LIMITS.memoryDays));
  assert.deepEqual([null, ...MEMORY_AGES].map((d) => memoryAgeWords(d, tr)), ["However old it is", "Saved or changed in the last 30 days",
    "Saved or changed in the last 90 days", "Saved or changed in the last 180 days", "Saved or changed in the last 365 days"]);

  // what an agent's page says of it: three different sentences, and only the one with an age names a number
  const said = [{ use: true, max_age_days: null }, { use: true, max_age_days: 90 }, { use: false, max_age_days: 90 }].map((u) => memoryUseWords(u, tr));
  assert.equal(new Set(said).size, 3);
  assert.ok(said[0].startsWith("Its runs are told what this workspace saved as memory") && !/\d/.test(said[0]));
  assert.ok(said[1].endsWith("only what somebody saved or changed in the last 90 days."));
  assert.ok(said[2].startsWith("It runs without memory") && !/\d/.test(said[2]));         // switched off, the age says nothing

  // why a memory is told and why one is left out: a sentence for each of the engine's codes
  assert.deepEqual([...MEMORY_WHY], ["pinned", "matches"]);
  assert.deepEqual(MEMORY_WHY.map((w) => memoryWhyWords(w, tr)), ["always included", "bears on its task"]);
  assert.deepEqual([...MEMORY_LEFT_OUT], ["old", "secret"]);
  assert.equal(memoryLeftOutWords("old", 2, 30, tr), "Left out, since nobody has saved or changed them in the last 30 days: 2.");
  assert.ok(memoryLeftOutWords("secret", 1, null, tr).startsWith("Left out, since they look like a secret: 1."));
  assert.equal(memoryLeftOutWords("something_new", 4, null, tr), "Left out: 4.");               // a code this page does not know yet

  // what the page says where it lists nothing: four different reasons, and nothing where it lists something
  const view = (over) => ({ version: 1, team: false, use: true, max_age_days: null, saved: 0, left_out: { old: 0, secret: 0 }, told: [], ...over });
  const one = { id: "mem_1", category: "fact", content: "x", why: "matches", saved_by: "A", changed_at: 1, last_used_at: null, use_count: 0 };
  const nothing = [view({ team: true, use: false }), view({ use: false, saved: 3 }), view({ saved: 3 }), view({})].map((v) => memoryNothingWords(v, tr));
  assert.deepEqual(nothing, ["A team asks no model and is told nothing from memory. Each of its agents has its own setting.",
    "This agent runs without memory.", "Nothing this workspace saved bears on its task.", "This workspace has saved no memory yet."]);
  assert.equal(memoryNothingWords(view({ saved: 1, told: [one] }), tr), null);
});

test("a figure that rests on memory is named apart, and the quiet line does not say it was read", () => {
  // every figure was traced, one of them to a memory: not a warning, and not said to have been read
  const all = { in_result: 2, not_traced: [], not_traced_count: 0, from_memory: ["50,000"] };
  assert.deepEqual(figuresWords(all, tr),
    { text: "Figures in the result: 2. Each was found in what was read to produce it or in saved memory.", warn: false, list: "" });
  const apart = figuresFromMemoryWords(all, tr);
  assert.equal(apart.list, "50,000");
  assert.ok(apart.text.startsWith("From saved memory, and not read from the books in this run: {list}.") && apart.text.includes("may be out of date"));
  // beside a figure found in nothing, the warning is what it was, and the figure from memory is still named
  const mixed = { in_result: 2, not_traced: ["48,211.07"], not_traced_count: 1, from_memory: ["50,000", "30 days"] };
  assert.deepEqual([figuresWords(mixed, tr).warn, figuresWords(mixed, tr).list], [true, "48,211.07"]);
  assert.equal(figuresFromMemoryWords(mixed, tr).list, "50,000, 30 days");
  // nothing from memory: the sentences are the ones they always were, and there is no second line
  for (const found of [undefined, null, { in_result: 3, not_traced: [] }, { in_result: 3, not_traced: [], from_memory: [] }]) {
    assert.equal(figuresFromMemoryWords(found, tr), null);
  }
  assert.equal(figuresWords({ in_result: 3, not_traced: [], from_memory: [] }, tr).text, "Figures in the result: 3. Each was found in what was read to produce it.");
});

test("how an agent has done: what people decided is counts and never a share, and no sentence calls it accuracy", () => {
  assert.deepEqual([...PERFORMANCE_DAYS], [7, 30, 90]);
  const read = { asked: 9, approved_as_written: 5, approved_after_changes: 1, rejected: 1, sent_back: 1, closed: 0, waiting: 1 };
  const said = decisionsWords(read, tr);
  assert.equal(said, "Approved as written: 5. Approved after changes were asked: 1. Rejected: 1. Sent back and not read again: 1. "
    + "Closed without a decision: 0. Waiting: 1.");
  // the numbers on the page are the ones that were counted, in the order they are named: none is worked out from another
  assert.deepEqual(said.match(/\d+/g).map(Number), [5, 1, 1, 1, 0, 1]);
  assert.ok(!/%|percent|accura|correct|right|score|rate|share/i.test(said));
  // and where they are shown the page says what they are not
  const why = noAccuracyWords(tr);
  assert.ok(why.startsWith("These are decisions people made, not a measure of how accurate the agent is."));
  assert.ok(why.includes("the Desk states no accuracy") && why.endsWith("A result that was approved as written can still be wrong."));
  // every sentence a suggestion can be, with all results approved or none: no number is called accuracy in any of them
  for (const code of PERFORMANCE_SUGGESTIONS) {
    const words = suggestionWords({ code, about: "runs", facts: { n: 3, of: 4, what: "x", coded: false, names: ["gmail_send"], hours: 30 } }, tr);
    assert.ok(!/%|percent|accura|correct|score/i.test(words), words);
  }
});

test("how an agent has done: a length of time is said in whole units, and once is not said as half of one", () => {
  assert.deepEqual([0, 1, 1.4, 45, 89, 90, 60 * 60, 89 * 60, 90 * 60, 3600 * 35, 3600 * 36, 86400 * 1.4, 86400 * 12].map((s) => spanWords(s, tr)),
    ["0 seconds", "1 second", "1 second", "45 seconds", "89 seconds", "2 minutes", "60 minutes", "89 minutes", "2 hours", "35 hours", "2 days",
      "34 hours", "12 days"]);
  const none = { count: 0, median: null, longest: null };
  assert.deepEqual([tookWords(none, "decisions", tr), tookWords(none, "runs", tr)], [null, null]);
  assert.equal(tookWords({ count: 1, median: 180, longest: 180 }, "decisions", tr), "One decision, made 3 minutes after it was asked.");
  assert.equal(tookWords({ count: 5, median: 180, longest: 300 }, "decisions", tr),
    "Half of the 5 decisions were made within 3 minutes of being asked. The longest took 5 minutes.");
  assert.equal(tookWords({ count: 1, median: 35, longest: 35 }, "runs", tr),
    "One run ended. It took 35 seconds from start to end, the time it waited for a person included.");
  assert.equal(tookWords({ count: 6, median: 35, longest: 7200 }, "runs", tr),
    "Half of the 6 runs that ended took 35 seconds or less from start to end, the time they waited for a person included. The longest took 2 hours.");
});

test("how an agent has done: a cost is said to be worked out, and none is stated where no rate was entered", () => {
  const usd = { currency: "USD", amount: 1.25, runs: 4 }, sar = { currency: "SAR", amount: 3, runs: 1 };
  // no run reached a model, or none was priced and none unpriced: nothing is said
  assert.deepEqual(costWords({ by_currency: [], priced_runs: 0, unpriced_runs: 0 }, tr), []);
  // no rate at all: no cost, and not a cost of nought
  assert.deepEqual(costWords({ by_currency: [], priced_runs: 0, unpriced_runs: 3 }, tr),
    [{ text: "No rate is entered for its model, so no cost is stated." }]);
  // one sentence for each currency, each with its own runs and its amount left for the page to fill in its currency
  const both = costWords({ by_currency: [sar, usd], priced_runs: 5, unpriced_runs: 2 }, tr);
  assert.equal(both.length, 3);
  assert.deepEqual(both.slice(0, 2).map((c) => [c.amount.currency, c.amount.amount, c.text.endsWith(`Runs it covers: ${c.amount.runs}.`)]),
    [["SAR", 3, true], ["USD", 1.25, true]]);
  for (const c of both.slice(0, 2)) assert.ok(c.text.startsWith("Worked out, not a bill: {amount}."), c.text);
  // the runs whose model had no rate are said apart, and are in no amount
  assert.deepEqual(both[2], { text: "Runs whose model had no rate entered, so that their cost is not stated: 2." });
});

test("how an agent has done: each suggestion has its sentence, says what was counted and tells nobody to take a control away", () => {
  assert.deepEqual([...PERFORMANCE_SUGGESTIONS], ["sent_back", "same_error", "refused_calls", "figures_not_found", "passed_over",
    "nobody_decided", "slow_decisions"]);
  assert.deepEqual([...PERFORMANCE_ABOUT], ["instructions", "schedule", "review", "runs"]);
  const facts = { sent_back: { n: 2, of: 4 }, same_error: { n: 3, what: "The provider refused the key.", coded: false },
    refused_calls: { n: 2, names: ["gmail_send", "post_journal"] }, figures_not_found: { n: 2, of: 5 }, passed_over: { n: 2 },
    nobody_decided: { n: 2 }, slow_decisions: { n: 4, hours: 49 } };
  const said = Object.fromEntries(PERFORMANCE_SUGGESTIONS.map((code) => [code, suggestionWords({ code, about: "runs", facts: facts[code] }, tr)]));
  assert.equal(new Set(Object.values(said)).size, PERFORMANCE_SUGGESTIONS.length);        // a sentence of its own for each
  assert.ok(said.sent_back.startsWith("2 of the 4 results a person decided were sent back or rejected."));
  assert.equal(said.same_error, "3 runs ended the same way: The provider refused the key.");
  assert.ok(said.refused_calls.startsWith("It asked 2 times for something that is not one of its abilities (gmail_send, post_journal)."));
  assert.ok(said.figures_not_found.startsWith("2 of its 5 results held a figure found in nothing."));
  assert.ok(said.passed_over.startsWith("2 times of its timetable did not run."));
  assert.equal(said.nobody_decided, "2 runs were ended with nothing delivered, because nobody decided in time.");
  assert.ok(said.slow_decisions.startsWith("Half of the 4 decisions took 49 hours or more."));
  // none says to stop having results read, to give the agent more, or to change anything by itself
  for (const words of Object.values(said)) {
    assert.ok(!/without (a )?review|stop (reading|having)|skip|give it (more|the)|add the ability|automatic|will be (changed|applied)/i.test(words), words);
  }
  // a reason the Studio gave as a code is said in the reader's words, and an error's own words are left as they are
  assert.equal(repeatedErrorWords({ what: "undecided", code: true }, tr), runReasonWords("undecided", tr));
  assert.notEqual(repeatedErrorWords({ what: "undecided", code: true }, tr), "undecided");
  assert.equal(repeatedErrorWords({ what: "undecided", code: false }, tr), "undecided");
  assert.equal(repeatedErrorWords({ what: "a_reason_of_tomorrow", code: true }, tr), "a_reason_of_tomorrow");
  // a code this page does not know yet is shown as it came, and breaks nothing
  assert.equal(suggestionWords({ code: "something_new", about: "runs", facts: {} }, tr), "something_new");
  // the names it asked for are shown as a list, and a dash stands where none was kept
  assert.ok(suggestionWords({ code: "refused_calls", about: "instructions", facts: { n: 2, names: [] } }, tr).includes("(—)"));
});

test("an agent's file: what it leaves behind, what a draft from one asks and why one is refused each have a sentence", () => {
  // every part a file does not carry is said, with how many where there is a number
  const left = FILE_LEFT_OUT.map((code) => fileLeftOutWords({ code, count: 3 }, tr));
  assert.equal(new Set(left).size, FILE_LEFT_OUT.length);
  assert.ok(left.every((words, i) => words !== FILE_LEFT_OUT[i] && !words.includes("{n}")));
  assert.ok(fileLeftOutWords({ code: "policy_rules", count: 3 }, tr).includes(": 3."));
  assert.ok(fileLeftOutWords({ code: "own_skills", count: 1 }, tr).includes(": 1."));         // the count stands after its noun
  assert.equal(fileLeftOutWords({ code: "something_new" }, tr), "something_new");
  // what a draft from a file asks beyond what any draft asks
  const titles = new Map([["ageing_report", "Read what customers owe"]]);
  const unknown = questionWords({ code: "file_abilities_unknown", step: 2, names: ["delete_everything", "shell"], count: 2 }, titles, tr, "en-GB");
  assert.equal(unknown, "Left out, because this Desk has no ability by that name (2): delete_everything and shell.");
  assert.ok(questionWords({ code: "file_knowledge_not_here", step: 1, names: ["ar-collections"] }, titles, tr, "en-GB").endsWith("switched on in this workspace: ar-collections."));
  assert.ok(questionWords({ code: "file_hidden_removed", step: 0, count: 5 }, titles, tr, "en-GB").includes("taken out: 5."));
  // every reason a file is refused for is said in the reader's words, each differently
  const refusals = ["agent_file_not_one", "agent_file_newer", "agent_file_large", "agent_file_fields", "agent_file_team", "agent_file_invalid"];
  assert.equal(new Set(refusals.map((code) => refusalWords(code, tr))).size, refusals.length);
  assert.ok(refusals.every((code) => refusalWords(code, tr)));
  // what a person chose is read as one JSON document or not at all; what it holds is the Desk's to judge
  assert.deepEqual(parseAgentFile('{"format": "ofintech-desk-agent", "config": {"name": "A"}}'),
    { document: { format: "ofintech-desk-agent", config: { name: "A" } } });
  assert.deepEqual(parseAgentFile("null"), { document: null });
  for (const not of ["", "{", "name: A", "[".repeat(200000)]) assert.equal(parseAgentFile(not), null);
  assert.deepEqual([AGENT_FILE.format, AGENT_FILE.version, AGENT_FILE.suffix], ["ofintech-desk-agent", 1, ".agent.json"]);
});

test("the catalog: ten categories each with a name, a search over what an entry says, and nothing said to be signed", () => {
  assert.equal(CATALOG_CATEGORIES.length, 10);
  const names = CATALOG_CATEGORIES.map((c) => categoryWords(c, tr));
  assert.equal(new Set(names).size, 10);
  assert.ok(names.every((name, i) => name !== CATALOG_CATEGORIES[i]));
  assert.equal(categoryWords("something_new", tr), "something_new");
  const entry = (id, more) => ({ id, source: "file", category: "reconciliation", publisher: "OfinTech", version: "1.0.0", languages: ["en"],
    language: "en", signature: "none", name: id, description: "", responsibilities: [], instructions: "", abilities: [], asks_first: [],
    unknown: [], knowledge: [], schedule: { type: "manual" }, ...more });
  const entries = [
    entry("Bank reconciliation watch", { description: "Compares the bank statement with the ledger.",
      abilities: [{ id: "bank_reconciliation", title: "Compare a bank statement with the ledger", kind: "read" }] }),
    entry("Cash flow watch", { source: "built_in", category: "treasury", responsibilities: ["Report the money in the bank."] }),
    entry("Supplier bills due", { category: "accounts_payable", publisher: "Ledgerwise Community" })];
  const shown = (filter) => catalogShown(entries, { text: "", category: "", source: "", ...filter }, tr).map((e) => e.id);
  assert.deepEqual(shown({}), ["Bank reconciliation watch", "Cash flow watch", "Supplier bills due"]);
  // every word typed is somewhere in what the entry says: its name, what it is for, what it does, its category, its publisher
  assert.deepEqual(shown({ text: "bank" }), ["Bank reconciliation watch", "Cash flow watch"]);
  assert.deepEqual(shown({ text: "  BANK   statement " }), ["Bank reconciliation watch"]);
  assert.deepEqual(shown({ text: "treasury" }), ["Cash flow watch"]);
  assert.deepEqual(shown({ text: "ledgerwise" }), ["Supplier bills due"]);
  assert.deepEqual(shown({ text: "compare a bank" }), ["Bank reconciliation watch"]);           // the title of an ability it names
  assert.deepEqual(shown({ text: "bank", category: "treasury" }), ["Cash flow watch"]);
  assert.deepEqual(shown({ source: "file" }), ["Bank reconciliation watch", "Supplier bills due"]);
  assert.deepEqual(shown({ text: "payroll" }), []);
  assert.deepEqual(catalogCounts(entries), { reconciliation: 1, treasury: 1, accounts_payable: 1 });
  // where an entry is from is said in two different sentences, and a file's publisher is called the file's own word
  assert.deepEqual(CATALOG_SOURCES, ["built_in", "file"]);
  assert.notEqual(catalogSourceWords("built_in", tr), catalogSourceWords("file", tr));
  assert.ok(catalogSourceWords("file", tr).includes("the file's own word"));
  assert.equal(signatureWords("none", tr), "Not signed");
  assert.equal(signatureWords("verified", tr, "Acme Treasury"), "Signed by Acme Treasury");
  assert.equal(signatureWords("invalid", tr, "Acme Treasury"), "Signature check failed");
  // a signature nobody here can vouch for is not called unsigned, and is never said to be the publisher's
  assert.equal(signatureWords("untrusted", tr, "Stranger Labs"), "Signed, with a key this Desk does not trust");
  assert.equal(signatureWords("something new", tr, "Stranger Labs"), "Signature check failed");
  // an entry asked for in the address is an id as the catalog writes one, and nothing else
  assert.equal(catalogFromAddress("bank-reconciliation-watch"), "bank-reconciliation-watch");
  assert.equal(catalogFromAddress("cash_flow"), "cash_flow");
  for (const not of [null, "", "x", "../etc/passwd", "a b", "<script>", "A".repeat(80), "ok?lang=ar"]) assert.equal(catalogFromAddress(not), null);
});
