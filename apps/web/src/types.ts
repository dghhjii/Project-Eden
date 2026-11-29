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
