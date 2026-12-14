export type SourceKind = "source_fact" | "inference" | "creative_addition";

export interface Provenance {
  source_kind: SourceKind;
  source_excerpt: string;
  note: string;
  source_span?: { char_start: number; char_end: number } | null;
}

export interface WorldRule {
  id: string;
  title: string;
  category: string;
  description: string;
  consequence: string;
  provenance: Provenance;
}

export interface HistoricalEvent {
  id: string;
  time_label: string;
  title: string;
  description: string;
  participants: string[];
  impact: string;
  provenance: Provenance;
}

export interface WorldLocation {
  id: string;
  location_level?: "world" | "region" | "city" | "building" | "floor" | "room" | null;
  parent_location_id?: string | null;
  connections?: string[];
  name: string;
  description: string;
  atmosphere: string;
  key_features: string[];
  provenance: Provenance;
}

export interface WorldFaction {
  id: string;
  name: string;
  goal: string;
  leader: string;
  methods: string;
  resources: string[];
  relations: string[];
  provenance: Provenance;
}

export interface NPCScheduleEntry {
  id: string;
  start_minute: number;
  end_minute: number;
  location_id: string;
  activity: string;
  weekdays: number[];
}

export interface NPCPresenceState {
  character_id: string;
  location_id: string;
  activity: string;
}

export interface NPCGoalDefinition {
  id: string;
  title: string;
  description: string;
  success_condition?: string;
  priority: number;
  provenance: Provenance;
}

export interface CharacterProfile {
  id: string;
  name: string;
  role: string;
  appearance: string;
  personality: string[];
  motivation: string;
  secret: string;
  knowledge_boundaries: string[];
  relationships: string[];
  faction_ids?: string[];
  simulation_tier?: "core" | "supporting" | "background";
  psychology?: { version: 1; facets: Record<string, number>; values: Record<string, number> } | null;
  goals?: NPCGoalDefinition[];
  daily_schedule?: NPCScheduleEntry[];
  provenance: Provenance;
}

export interface WorldConflict {
  id: string;
  title: string;
  description: string;
  sides: string[];
  stakes: string;
  provenance: Provenance;
}

export interface StoryHook {
  id: string;
  title: string;
  description: string;
  entry_point: string;
  provenance: Provenance;
}

export interface StoryAnchorLink {
  kind: "story_hook" | "conflict";
  anchor_id: string;
  character_id: string;
  goal_id: string;
}

export interface StoryResultCondition {
  character_id: string;
  goal_id: string;
  status: "completed" | "failed" | "abandoned";
}

export interface StoryResultRule {
  id: string;
  title: string;
  scope: "branch" | "global";
  conditions: StoryResultCondition[];
}

export interface WorldBible {
  genre: string;
  era: string;
  tone: string;
  central_premise: string;
  rules: WorldRule[];
  history: HistoricalEvent[];
  locations: WorldLocation[];
  factions: WorldFaction[];
  characters: CharacterProfile[];
  conflicts: WorldConflict[];
  story_hooks: StoryHook[];
  story_result_rules?: StoryResultRule[];
  story_anchor_links?: StoryAnchorLink[];
  mechanics?: Record<string, unknown>;
  unresolved_questions: string[];
}

export interface Choice {
  id: string;
  label: string;
  intent: string;
}

export interface WorldDefinition {
  id: string;
  opening_location_id?: string | null;
  opening_speaker_id?: string | null;
  opening_present_ids?: string[];
  initial_accounts?: { entity_kind: "character" | "faction"; entity_id: string; attribute_id: string; value: number; note: string }[];
  initial_relations?: { kind: "player" | "npc" | "faction"; source_id: string; target_id: string; label: string; score: number; note: string }[];
  title: string;
  tagline: string;
  premise: string;
  setting: string;
  protagonist_name: string;
  protagonist_role: string;
  opening_narration: string;
  opening_line: string;
  choices: Choice[];
  world_bible: WorldBible;
}

export type SceneMood = "mystery" | "warm" | "tension" | "somber" | "serene";
export type SceneTransition = "cut" | "fade" | "dissolve";
export type SceneSlot = "far_left" | "left" | "center" | "right" | "far_right";
export type CharacterExpression = "neutral" | "smile" | "serious" | "surprised" | "sad" | "angry" | "thinking";

export interface SceneCharacterPlan {
  character_id: string;
  slot: SceneSlot;
  expression: CharacterExpression;
  emphasis: boolean;
}

export interface ScenePlan {
  background_location_id: string | null;
  mood: SceneMood;
  transition: SceneTransition;
  characters: SceneCharacterPlan[];
}

export interface StoryResult {
  rule_id: string;
  title: string;
  scope: "branch" | "global";
  outcome: "completed" | "failed" | "abandoned" | "mixed";
  resolved_turn: number;
}

export interface StoryTurn {
  chapter: string;
  narration: string;
  speaker_name: string;
  speaker_role: string;
  dialogue: string;
  choices: Choice[];
  scene?: ScenePlan;
  story_result?: StoryResult | null;
}

export interface EventEntityRef {
  kind: string;
  id: string;
}

export interface WorldEventState {
  id: string;
  turn_index: number;
  summary: string;
  location_id: string | null;
  participant_character_ids: string[];
  known_by_character_ids: string[];
  importance: number;
  event_type?: "opening_scene" | "npc_schedule" | "npc_interaction" | "npc_action" | "npc_arrival" | "faction_action" | "story_event" | "rule_action";
  world_time?: string;
  day_index?: number;
  minute_of_day?: number;
  caused_by_event_ids?: string[];
  actor_ref?: EventEntityRef | null;
  target_refs?: EventEntityRef[];
  participant_refs?: EventEntityRef[];
  known_by_refs?: EventEntityRef[];
  location_ref?: EventEntityRef | null;
  source_action_id?: string | null;
  inventory_effects?: {
    item_id: string;
    operation: "add" | "remove";
    owner_character_id: string;
    name: string;
    before_quantity: number;
    after_quantity: number;
  }[];
  flag_effects?: {
    key: string;
    operation: "set" | "remove";
    before_value: string | null;
    after_value: string | null;
  }[];
}

export interface NPCMemoryState {
  id: string;
  character_id: string;
  content: string;
  source_event_id: string;
  turn_index: number;
  importance: number;
}

export interface RelationshipState {
  character_id: string;
  score: number;
  label: string;
  note: string;
  last_updated_turn: number;
  evidence_event_ids?: string[];
}

export interface NPCRelationshipState {
  source_character_id: string;
  target_character_id: string;
  familiarity: number;
  affinity: number;
  trust: number;
  respect: number;
  tension: number;
  note: string;
  last_event_id: string;
  last_updated_turn: number;
}

export interface InventoryItemState {
  item_id: string;
  name: string;
  description: string;
  quantity: number;
  acquired_turn: number;
}

export interface NPCGoalState {
  character_id: string;
  goal_id: string;
  status: "active" | "suspended" | "completed" | "failed";
  progress: number;
  current_step: string;
  last_event_id: string;
  last_updated_turn: number;
}

export type NPCPlanActionType =
  | "travel" | "investigate" | "conversation" | "exchange"
  | "prepare" | "protect" | "other";

export interface NPCPlanStepState {
  id: string;
  title: string;
  description: string;
  action_type: NPCPlanActionType;
  location_id: string | null;
  target_character_id: string | null;
  depends_on_step_ids: string[];
  status: "pending" | "in_progress" | "blocked" | "completed" | "cancelled";
  progress: number;
  last_event_id: string;
  created_turn: number;
  updated_turn: number;
}

export interface NPCPlanState {
  id: string;
  character_id: string;
  goal_id: string;
  title: string;
  rationale: string;
  status: "active" | "paused" | "completed" | "abandoned";
  status_reason: string;
  steps: NPCPlanStepState[];
  current_step_id: string;
  last_event_id: string;
  created_turn: number;
  updated_turn: number;
}

export interface NPCTravelState {
  character_id: string;
  plan_id: string;
  step_id: string;
  from_location_id: string;
  to_location_id: string;
  departure_absolute_minute: number;
  arrival_absolute_minute: number;
  status: "traveling" | "arrived";
  departure_event_id: string;
  arrival_event_id: string;
  created_turn: number;
}

export interface WorldTaskState {
  id: string;
  title: string;
  description: string;
  owner_character_ids: string[];
  goal_character_id: string | null;
  goal_id: string | null;
  location_id: string | null;
  status: "open" | "in_progress" | "blocked" | "completed" | "cancelled";
  progress: number;
  related_event_ids: string[];
  created_turn: number;
  updated_turn: number;
}

export interface FactionState {
  faction_id: string;
  member_character_ids: string[];
  influence: number;
  cohesion: number;
  resource_levels: Record<string, number>;
  last_event_id: string;
  last_updated_turn: number;
}

export interface FactionRelationState {
  faction_a_id: string;
  faction_b_id: string;
  score: number;
  label: string;
  last_event_id: string;
  last_updated_turn: number;
}

export interface ModelUsageState {
  id: string;
  turn_index: number;
  provider: "primary" | "jev";
  task_type: "story_turn" | "action_routing" | "social_simulation" | "director_selection";
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cached_input_tokens: number;
  usage_reported: boolean;
  estimated_cost_usd?: number | null;
  cost_source?: "reported_usage" | "preflight_estimate" | "unavailable";
}

export interface WorldState {
  schema_version: number;
  turn_index: number;
  world_time: string;
  day_index?: number;
  minute_of_day?: number;
  npc_presence?: NPCPresenceState[];
  current_location_id: string | null;
  explored_location_ids: string[];
  events: WorldEventState[];
  npc_memories: NPCMemoryState[];
  npc_goals?: NPCGoalState[];
  npc_plans?: NPCPlanState[];
  npc_travel?: NPCTravelState[];
  faction_states?: FactionState[];
  faction_relations?: FactionRelationState[];
  simulation_decisions?: SimulationDecisionState[];
  last_jev_evaluation_day?: number;
  last_jev_evaluation_turn?: number;
  director_last_intervention_minute?: number;
  director_last_intervention_turn?: number;
  director_cooldown_until_minute?: number;
  tasks?: WorldTaskState[];
  relationships: RelationshipState[];
  npc_relationships?: NPCRelationshipState[];
  model_usage?: ModelUsageState[];
  model_usage_total_calls?: number;
  total_estimated_cost_usd?: number;
  unpriced_model_calls?: number;
  budget_enabled?: boolean;
  budget_limit_usd?: number | null;
  budget_tracking_started_turn?: number | null;
  budget_spent_usd?: number;
  budget_unpriced_calls?: number;
  inventory: InventoryItemState[];
  entity_attributes?: Record<string, Record<string, string|number|boolean>>;
  entity_states?: {ref:EventEntityRef;attributes:Record<string,string|number|boolean>;components:Record<string,{type_id:string;data:Record<string,unknown>;schema_version:number}>;location_ref?:EventEntityRef|null}[];
  flags: Record<string, string>;
}

export interface SimulationDecisionState {
  id: string;
  entity_type: "npc" | "faction";
  entity_id: string;
  decision_type: "npc_intent" | "faction_strategy" | "npc_relationship";
  selected_option: string;
  confidence: number;
  probabilities: Record<string, number>;
  source_event_ids: string[];
  evaluated_day: number;
  evaluated_turn: number;
}

export interface JevSettings {
  enabled: boolean;
  model: "typesafe/jev" | "typesafe/jev-1.14.0";
  api_key_configured: boolean;
  api_key_source: "dedicated" | "shared_command_code" | "missing";
  configured: boolean;
  endpoint: string;
}

export interface JevSettingsInput {
  enabled: boolean;
  model: "typesafe/jev" | "typesafe/jev-1.14.0";
  api_key: string;
}

export interface JevTestResult {
  ok: boolean;
  model: string;
  message: string;
  input_tokens: number;
  output_tokens: number;
}

export interface SourceIndexSummary {
  source_name: string;
  character_count: number;
  chapter_count: number;
  chunk_count: number;
  indexed_at: string;
}

export interface SessionCreateResult {
  view_revision?: string | null;
  session_id: string;
  world_state: WorldState;
  source_index: SourceIndexSummary | null;
}

export interface SessionTurnResult {
  view_revision?: string | null;
  turn: StoryTurn;
  world_state: WorldState;
  state_warnings: string[];
  model: string;
  turn_index: number;
  rewind_history?: string[] | null;
}

export interface SessionSummary {
  session_id: string;
  world_id: string;
  title: string;
  world_title: string;
  turn_count: number;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail {
  view_revision?: string | null;
  session_id: string;
  world_id: string;
  title: string;
  world: WorldDefinition;
  world_state: WorldState;
  source_index: SourceIndexSummary | null;
  current_turn: StoryTurn;
  history: string[];
  turn_count: number;
  created_at: string;
  updated_at: string;
}


export interface ProviderSettings {
  base_url: string;
  model: string;
  chat_completions_path: string;
  api_key_configured: boolean;
  configured: boolean;
}

export interface ProviderSettingsInput {
  base_url: string;
  model: string;
  chat_completions_path: string;
  api_key: string;
}

export interface ProviderTestResult {
  ok: boolean;
  model: string;
  message: string;
  cache: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    cached_input_tokens: number;
    cache_hit_ratio: number;
    usage_reported: boolean;
  };
}



export interface ModelPriceSettings {
  input_usd_per_million: number | null;
  cached_input_usd_per_million: number | null;
  output_usd_per_million: number | null;
}

export interface BudgetSettingsInput {
  enabled: boolean;
  session_budget_usd: number;
  max_primary_output_tokens: number;
  story_reserve_ratio: number;
  primary: ModelPriceSettings;
  jev: ModelPriceSettings;
}

export interface BudgetSettings extends BudgetSettingsInput {
  primary_pricing_complete: boolean;
  jev_pricing_complete: boolean;
}

export interface ReviewRevision {
  revision_id: string;
  parent_revision_id: string | null;
  number: number;
  origin: "compile" | "recompile" | "manual_edit";
  world_sha256: string;
  source_sha256: string;
  input_sha256: string;
  source_name: string;
}

export interface ReviewDraft {
  draft_id: string;
  status: "pending_review";
  world: WorldDefinition;
  revision: ReviewRevision;
  history: ReviewRevision[];
  candidates: {
    extraction: { coverage: string; completeness: string; candidate_count: number } | null;
    entity_groups: unknown;
    provenance_bindings: unknown[];
    review_candidates: {
      report_status: string;
      input_coverage: string;
      input_gap: string;
      conflicts: { question: string; status: string; sides: { direction: string; proposition: string; provenance: { classified_kind: string; status: string; occurrence: { excerpt: string; char_start: number; char_end: number } | null } }[] }[];
      unknowns: { question: string; reason: string }[];
    };
    unreviewed_links?: { items: { owner_kind: string; owner_id: string; owner_name: string; field: string; value: string; status: string }[]; omitted_count: number } | null;
    previous_model_candidates_invalidated?: boolean;
    wcs_proposals?: Record<string, unknown>;
    wcs_readiness?: Record<string, unknown>;
    equity_candidate?: WorldDefinition;
    governance_candidate?: WorldDefinition;
    team_candidate?: WorldDefinition;
    team_has_market?: boolean;
    team_hint?: string;
    equity_hint?: string;
    blueprint?: { version:number; fields:Record<string,unknown>; previous:Record<string,unknown>|null; editable:boolean };
  };
}

export interface ReviewedSessionResult extends SessionCreateResult {
  world: WorldDefinition;
  opening_turn: StoryTurn;
  review: { status: "user_confirmed"; draft_id: string; confirmed_revision_id: string; history: ReviewRevision[] };
}
