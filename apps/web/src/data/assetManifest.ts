import type { CharacterProfile } from "../types";

export interface CharacterAsset {
  src: string;
  alt: string;
}

const CHARACTER_ASSETS: Record<string, CharacterAsset> = {
  lyra: {
    src: "/assets/lyra.svg",
    alt: "莉雅的静态角色立绘"
  }
};

export function resolveCharacterAsset(character: CharacterProfile): CharacterAsset | null {
  const byId = CHARACTER_ASSETS[character.id];
  if (byId) return byId;
  if (character.name === "莉雅") return CHARACTER_ASSETS.lyra;
  return null;
}
