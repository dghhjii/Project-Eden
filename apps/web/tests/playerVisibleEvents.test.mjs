import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/playerVisibleEvents.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext }
});
const { projectPlayerVisibleEvents: project } =
  await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

const character = (id, name) => ({ id, name });
const world = (characters = [character("player", "主角"), character("npc", "旁人")], name = "主角") =>
  ({ protagonist_name: name, world_bible: { characters } });
const event = (id, turn, known = ["player"], extra = {}) => ({
  id, turn_index: turn, summary: "summary-" + id, location_id: "remote",
  participant_character_ids: [], known_by_character_ids: known, importance: 1,
  ...extra
});
const ids = result => result.recent.map(row => row.event.id);

test("filters before sorting and limiting, counts only visible unique events", () => {
  const events = [
    event("old", 1), event("same-minute-old", 2, ["player"], { day_index: 2, minute_of_day: 100 }),
    event("same-minute-new", 3, ["player"], { day_index: 2, minute_of_day: 100 }),
    event("later", 1, ["player"], { day_index: 2, minute_of_day: 200 }),
    event("latest", 1, ["player"], { day_index: 3 }),
    ...Array.from({ length: 6 }, (_, i) => event("hidden-" + i, 100 + i, ["npc"], { day_index: 10 }))
  ];
  const before = structuredClone(events);
  const result = project(world(), { events });
  assert.equal(result.count, 5);
  assert.deepEqual(ids(result), ["latest", "later", "same-minute-new", "same-minute-old"]);
  assert.deepEqual(events, before);
});

test("missing, duplicate name or duplicate ID never binds a protagonist", () => {
  const events = [event("known", 1)];
  for (const ambiguous of [
    world([]), world([character("player", "another")]),
    world([character("player", "主角"), character("npc", "主角")]),
    world([character("player", "主角"), character("player", "旁人")]),
    world([character("", "主角")]), world([character(" ", "主角")]),
    world([character("player", "主角")], ""), world([character("player", " 主角")])
  ]) assert.deepEqual(project(ambiguous, { events }), { count: 0, recent: [] });
  assert.deepEqual(project(world(), null), { count: 0, recent: [] });
});

test("only explicit known_by_character_ids grants visibility, including remote knowledge", () => {
  const events = [
    event("participant-only", 4, ["npc"], { participant_character_ids: ["player"] }),
    event("typed-only", 3, [], { known_by_refs: [{ kind: "character", id: "player" }] }),
    event("legacy-missing", 2, undefined, { known_by_character_ids: undefined }),
    event("malformed-audience", 2, [], { known_by_character_ids: "player" }),
    event("remote-known", 1, ["npc", "player"])
  ];
  assert.deepEqual(ids(project(world(), { events })), ["remote-known"]);
});

test("duplicate IDs are excluded even when one record is hidden", () => {
  const events = [
    event("collision", 5), event("collision", 4, ["npc"]),
    event("both-visible", 3), event("both-visible", 2),
    event("", 6), event("unique", 1)
  ];
  const result = project(world(), { events });
  assert.equal(result.count, 1);
  assert.deepEqual(ids(result), ["unique"]);
});

test("causes resolve only against the full visible set, never raw IDs or hidden summaries", () => {
  const events = [
    event("old-visible", 1),
    event("hidden-secret", 2, ["npc"]),
    event("ambiguous", 3), event("ambiguous", 4, ["npc"]),
    event("empty-summary", 5, ["player"], { summary: "" }),
    event("filler-1", 6), event("filler-2", 7), event("filler-3", 8),
    event("effect", 9, ["player"], {
      caused_by_event_ids: ["hidden-secret", "absent-secret", "ambiguous", "old-visible", "empty-summary"]
    })
  ];
  const result = project(world(), { events });
  assert.equal(result.count, 6);
  assert.equal(result.recent[0].causes, "summary-old-visible");
  assert.equal(result.recent[1].causes, "");
  assert.ok(!ids(result).includes("old-visible"));
  assert.doesNotMatch(JSON.stringify(result.recent.map(row => row.causes)), /hidden-secret|absent-secret|ambiguous/);
});

test("no visible cause means no causal label content", () => {
  const result = project(world(), { events: [
    event("hidden", 1, ["npc"]),
    event("known", 2, ["player"], { caused_by_event_ids: ["hidden", "missing"] })
  ] });
  assert.equal(result.recent[0].causes, "");
});
