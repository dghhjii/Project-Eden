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
