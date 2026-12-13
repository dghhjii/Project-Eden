import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

// Compile only the dependency-free helper with the existing TypeScript
// dependency; no additional test framework or browser build is required.
const source = await readFile(new URL("../src/lib/sessionTurnRequest.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext }
});
const { withSavedTurnDeadline, selectPendingSavedTurn, savedTurnHttpError, SavedTurnRequestError, playerIntentBody, parseActionOptions, assertStructuredTurnIdentity, parseRecipeTurnMetadata, parseActionFeedback, isNonCommittedTurn, actionFeedbackTitle, sameReadOnlyGameplay } =
  await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

test("saved view identity survives a retry but not a reload of a different view", () => {
  const first = selectPendingSavedTurn(null, "save-a", "查账", () => "a", undefined, undefined, "balanced", "old");
  assert.equal(selectPendingSavedTurn(first, "save-a", "查账", () => "b", undefined, undefined, "balanced", "old"), first);
  const fresh = selectPendingSavedTurn(first, "save-a", "查账", () => "b", undefined, undefined, "balanced", "new");
  assert.equal(fresh.requestId, "b");
  assert.equal(fresh.expectedViewRevision, "new");
  const stale = savedTurnHttpError(409, { code: "stale_saved_view", message: "请重新载入", reload_required: true });
  assert.equal(stale.reloadRequired, true);
  assert.equal(stale.code, "stale_saved_view");
});

test("same session and exact action retry reuses original identity", () => {
  let generated = 0;
  const create = () => "request-" + ++generated;
  const first = selectPendingSavedTurn(null, "save-a", "调查", create);
  const retry = selectPendingSavedTurn(first, "save-a", "调查", create);
  assert.equal(retry, first);
  assert.equal(generated, 1);
  assert.notEqual(selectPendingSavedTurn(null, "save-a", "调查", create).requestId, first.requestId);
});

test("different action or session starts a new identity", () => {
  let generated = 0;
  const create = () => "request-" + ++generated;
  const first = selectPendingSavedTurn(null, "save-a", "调查", create);
  assert.notEqual(selectPendingSavedTurn(first, "save-a", "交谈", create).requestId, first.requestId);
  assert.notEqual(selectPendingSavedTurn(first, "save-b", "调查", create).requestId, first.requestId);
});

test("generated request ID satisfies the server contract", () => {
  const first = selectPendingSavedTurn(null, "save-a", "调查");
  const second = selectPendingSavedTurn(null, "save-a", "调查");
  assert.match(first.requestId, /^[0-9a-f]{32}$/);
  assert.notEqual(first.requestId, second.requestId);
});

test("only a recognized committed duplicate instructs reload", () => {
  const duplicate = savedTurnHttpError(409, {
    code: "request_already_committed", message: "已提交", reload_required: true
  });
  assert.ok(duplicate instanceof SavedTurnRequestError);
  assert.equal(duplicate.message, "已提交");
  assert.equal(duplicate.reloadRequired, true);
  const conflict = savedTurnHttpError(409, {
    code: "idempotency_conflict", message: "冲突", reload_required: true
  });
  assert.equal(conflict.code, "idempotency_conflict");
  assert.equal(conflict.reloadRequired, false);
  assert.equal(savedTurnHttpError(500, { code: "request_already_committed", reload_required: true }).reloadRequired, false);
  assert.equal(savedTurnHttpError(409, { code: "request_already_committed" }).reloadRequired, false);
});

test("legacy stale-turn and malformed error responses stay readable", () => {
  const stale = savedTurnHttpError(409, "存档已更新");
  assert.equal(stale.message, "存档已更新");
  assert.equal(stale.reloadRequired, false);
  assert.match(savedTurnHttpError(422, [{ msg: "invalid" }]).message, /422/);
  assert.match(savedTurnHttpError(503, undefined).message, /503/);
});


test("explicit director opt-in is part of saved request identity", () => {
  let generated = 0;
  const create = () => "request-" + ++generated;
  const plain = selectPendingSavedTurn(null, "save-a", "观察", create);
  const quiet = selectPendingSavedTurn(plain, "save-a", "观察", create, "no_intervention");
  assert.notEqual(quiet.requestId, plain.requestId);
  assert.equal(quiet.directorPreference, "no_intervention");
  assert.equal(selectPendingSavedTurn(quiet, "save-a", "观察", create, "no_intervention"), quiet);
  assert.notEqual(selectPendingSavedTurn(quiet, "save-a", "观察", create).requestId, quiet.requestId);
});

test("structured selection never serializes its display label as player_action", () => {
  const selection = { action_id: "rest", revision: 4, option_id: "a".repeat(64) };
  assert.deepEqual(playerIntentBody("休息", selection), { structured_action: selection });
  assert.deepEqual(playerIntentBody("休息"), { player_action: "休息" });
});

test("structured retry binds the complete reference, not its label", () => {
  let generated = 0;
  const create = () => "id-" + ++generated;
  const selection = { action_id: "rest", revision: 4, option_id: "a".repeat(64) };
  const first = selectPendingSavedTurn(null, "save-a", "休息", create, undefined, selection);
  assert.equal(selectPendingSavedTurn(first, "save-a", "休息", create, undefined, { ...selection }), first);
  for (const changed of [{ ...selection, revision: 5 }, { ...selection, action_id: "wait" }, { ...selection, option_id: "b".repeat(64) }, undefined]) {
    assert.notEqual(selectPendingSavedTurn(first, "save-a", "休息", create, undefined, changed).requestId, first.requestId);
  }
  assert.notEqual(selectPendingSavedTurn(first, "save-b", "休息", create, undefined, selection).requestId, first.requestId);
});

test("option conflict retains HTTP status without claiming a committed turn", () => {
  const error = savedTurnHttpError(409, { code: "invalid_action_option", message: "已失效" });
  assert.equal(error.status, 409);
  assert.equal(error.code, "invalid_action_option");
  assert.equal(error.reloadRequired, false);
});


test("bounded trusted option wire envelope keeps F5 promotions separate and rejects invalid pools", () => {
  const selection = { action_id: "rest", revision: 4, option_id: "a".repeat(64) };
  const option = { label: "休息", minutes: 10, selection };
  const valid = { revision: 4, options: [option], cohort_promotions: [] };
  assert.deepEqual(parseActionOptions(valid), valid);
  assert.deepEqual(parseActionOptions({ revision: 4, options: [] }),
    { revision: 4, options: [], cohort_promotions: [] });
  const fixed = { ...option, target: { character_id: "mira", name: "米拉" }, minutes_are_limit: true };
  assert.deepEqual(parseActionOptions({ revision: 4, options: [fixed] }).options, [fixed]);
  const promotion = {
    label: "群体晋升", minutes: 1,
    selection: { action_id: "promote_member", revision: 4, option_id: "b".repeat(64) }
  };
  const separated = { revision: 4, options: [option], cohort_promotions: [promotion] };
  assert.deepEqual(parseActionOptions(separated), separated);
  for (const bad of [
    null, {}, { ...valid, revision: -1 }, { ...valid, options: null },
    { ...valid, cohort_promotions: null },
    { ...valid, options: [option, option] },
    { ...valid, cohort_promotions: [promotion, { ...promotion,
      selection: { ...promotion.selection, action_id: "promote_two", option_id: "c".repeat(64) } }] },
    { ...valid, cohort_promotions: [option] },
    { ...valid, options: Array.from({ length: 19 }, (_, i) => ({ ...option,
      selection: { ...selection, action_id: "a" + i, option_id: i.toString(16).padStart(64, "0") } })) },
    ...[
      { ...option, selection: { ...selection, revision: 3 } },
      { ...option, selection: { ...selection, action_id: "bad id" } },
      { ...option, selection: { ...selection, option_id: "bad" } },
      { ...option, label: "" }, { ...option, minutes: -1 }, { ...option, minutes: 1.5 },
      { ...option, target: { name: "米拉" } }, { ...option, minutes_are_limit: false },
      null,
    ].map(item => ({ ...valid, options: [item] })),
  ]) assert.throws(() => parseActionOptions(bad), /可信行动列表无效/);
});
test("structured response must identify the exact successor and saved session", () => {
  const selection = { action_id: "rest", revision: 4, option_id: "a".repeat(64) };
  const accepted = { session_id: "save-a", turn_index: 5, world_state: { turn_index: 5 } };
  assert.doesNotThrow(() => assertStructuredTurnIdentity(accepted, selection, "save-a"));
  assert.doesNotThrow(() => assertStructuredTurnIdentity({ world_state: accepted.world_state }, selection));
  for (const bad of [
    null, {}, { ...accepted, session_id: "save-b" }, { ...accepted, turn_index: 6 },
    { ...accepted, world_state: { turn_index: 4 } }, { ...accepted, world_state: { turn_index: 6 } },
    { ...accepted, world_state: null },
  ]) assert.throws(() => assertStructuredTurnIdentity(bad, selection, "save-a"), /回合身份不一致/);
  assert.throws(() => assertStructuredTurnIdentity({ world_state: { turn_index: 4 } }, selection), /回合身份不一致/);
});


const recipeSelection = { action_id: "u11-" + "a".repeat(48), revision: 4, option_id: "b".repeat(64) };
const recipeOffer = {
  version: 2, recipe_id: "workshop", revision: 4,
  structure_digest: "c".repeat(64), dependency_commitment: "d".repeat(64),
  selection: recipeSelection, max_total_minutes: 720,
  nodes: [
    { node_id: "make", label: "制作", operation: "production", minutes: 3, repeat: 1, time_mode: "elapsed" },
    { node_id: "grow", label: "训练", operation: "evolution", minutes: 5, repeat: 1, time_mode: "elapsed" },
  ],
  edges: [["make", "grow"]],
};

test("recipe preview remains distinct from a committed turn and uses exact explicit selector", () => {
  const result = parseRecipeTurnMetadata({ recipe_proposal: recipeOffer, recipe_usage: { pending_calls: 1 } }, 4);
  assert.equal(result.recipePreview, true);
  assert.equal(result.recipePendingCalls, 1);
  assert.deepEqual(result.recipeOffer.option.selection, recipeSelection);
  assert.deepEqual(playerIntentBody("确认组合提议", result.recipeOffer.option.selection),
    { structured_action: recipeSelection });
  assert.equal(parseRecipeTurnMetadata({ recipe_proposal: recipeOffer }, 4).recipePreview, false);
  assert.deepEqual(parseRecipeTurnMetadata({ recipe_proposal: null, recipe_usage: { pending_calls: 0 } }, 4),
    { recipeOffer: null, recipePreview: true, recipePendingCalls: 0 });
  assert.deepEqual(parseRecipeTurnMetadata({}, 4),
    { recipeOffer: null, recipePreview: false, recipePendingCalls: 0 });
});

test("stale or malformed recipe offers cannot become confirmation buttons", () => {
  for (const bad of [
    { ...recipeOffer, version: 1 },
    { ...recipeOffer, revision: 3 },
    { ...recipeOffer, selection: { ...recipeSelection, revision: 3 } },
    { ...recipeOffer, selection: { ...recipeSelection, action_id: "ordinary" } },
    { ...recipeOffer, selection: { ...recipeSelection, option_id: "bad" } },
    { ...recipeOffer, nodes: [recipeOffer.nodes[0], recipeOffer.nodes[0]] },
    { ...recipeOffer, nodes: [{ ...recipeOffer.nodes[0], operation: "contest" }, recipeOffer.nodes[1]] },
    { ...recipeOffer, edges: [["make", "missing"]] },
  ]) assert.throws(() => parseRecipeTurnMetadata({ recipe_proposal: bad }, 4), /组合提议无效/);
  assert.throws(() => parseRecipeTurnMetadata({ recipe_usage: { pending_calls: -1 } }, 4), /组合提议无效/);
});


test("director style is part of saved retry identity but balanced preserves legacy identity", () => {
  let generated = 0;
  const create = () => "request-" + ++generated;
  const balanced = selectPendingSavedTurn(null, "save-a", "继续", create);
  assert.equal(balanced.directorStyle, "balanced");
  const daily = selectPendingSavedTurn(balanced, "save-a", "继续", create,
    undefined, undefined, "daily_life");
  assert.notEqual(daily.requestId, balanced.requestId);
  assert.equal(daily.directorStyle, "daily_life");
  assert.equal(selectPendingSavedTurn(daily, "save-a", "继续", create,
    undefined, undefined, "daily_life"), daily);
  const epic = selectPendingSavedTurn(daily, "save-a", "继续", create,
    undefined, undefined, "epic");
  assert.notEqual(epic.requestId, daily.requestId);
});


test("ordinary read-only responses do not need a recipe or fictitious commitment", ()=>{
 const actionFeedback=parseActionFeedback({execution_status:"read_only",disposition:"display",
    reason_code:"local_read_only"});
 assert.equal(isNonCommittedTurn({actionFeedback}),true);
 assert.equal(actionFeedbackTitle({actionFeedback}),"只读反馈");
 assert.equal(isNonCommittedTurn({actionFeedback:parseActionFeedback({execution_status:"accepted",disposition:"interact"})}),false);
 const missing=parseActionFeedback({execution_status:"not_executed",disposition:"need_input",
    recognized_action:"转交物品",required_arguments:["接收者"]});
 assert.deepEqual(missing.requiredArguments,["接收者"]);
 assert.equal(actionFeedbackTitle({actionFeedback:missing}),"还缺必要信息");
 assert.equal(isNonCommittedTurn({recipePreview:true}),true);
 assert.equal(actionFeedbackTitle({recipeOffer:{}}),"组合提议");
 const confirm={execution_status:"read_only",disposition:"confirm",confirmation_option:{
   label:"整理卷宗",minutes:15,selection:{action_id:"organize",revision:4,option_id:"a".repeat(64)}
 }};
 const metadata=parseRecipeTurnMetadata(confirm,4);
 assert.equal(metadata.confirmationOption.selection.action_id,"organize");
 assert.equal(actionFeedbackTitle(metadata),"行动待确认");
 assert.throws(()=>parseActionFeedback({execution_status:"unspecified"}),/无法核验/);
});


test("a read-only response can project fees but cannot alter world facts", ()=>{
 const before={turn_index:2,entities:{hero:{cash:5,energy:1}},events:["known"],model_usage_total_calls:0};
 assert.equal(sameReadOnlyGameplay(before,{...before,model_usage_total_calls:1}),true);
 assert.equal(sameReadOnlyGameplay(before,{...before,entities:{hero:{energy:1,cash:5}}}),true);
 assert.equal(sameReadOnlyGameplay(before,{...before,entities:{hero:{cash:50,energy:1}}}),false);
 assert.equal(sameReadOnlyGameplay(before,{...before,events:["unknown"]}),false);
});

test("a stalled saved turn is aborted once and never resubmitted automatically", async () => {
  let calls = 0;
  await assert.rejects(withSavedTurnDeadline(signal => new Promise((_, reject) => {
    calls++;
    signal.addEventListener("abort", () => reject(signal.reason));
  }), 5), /超时.*重试原行动/);
  assert.equal(calls, 1);
  assert.equal(await withSavedTurnDeadline(async () => 42), 42);
  const conflict = new Error("conflict");
  await assert.rejects(withSavedTurnDeadline(async () => { throw conflict; }), e => e === conflict);
});
