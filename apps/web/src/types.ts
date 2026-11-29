export type SourceKind = "source_fact" | "inference" | "creative_addition";

export interface Provenance {
  source_kind: SourceKind;
  source_excerpt: string;
  note: string;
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
  unresolved_questions: string[];
}

export interface Choice {
  id: string;
  label: string;
  intent: string;
}

export interface WorldDefinition {
  id: string;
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

export interface StoryTurn {
  chapter: string;
  narration: string;
  speaker_name: string;
  speaker_role: string;
  dialogue: string;
  choices: Choice[];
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
  session_id: string;
  world_id: string;
  title: string;
  world: WorldDefinition;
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
    cached_input_tokens: number;
    cache_hit_ratio: number;
  };
}
