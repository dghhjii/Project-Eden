import type { SessionDetail, SessionSummary, StoryTurn, WorldDefinition } from "../types";
import { advanceLocally, createOpeningTurn } from "./localRuntime";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const USE_LOCAL_API = import.meta.env.VITE_USE_LOCAL_API !== "false";
const apiUrl = (path: string) => API_BASE + path;

export async function compileWorld(
  prompt: string,
  sourceText: string,
  sourceName: string
): Promise<WorldDefinition> {
  if (USE_LOCAL_API) {
    try {
      const response = await fetch(apiUrl("/api/worlds/compile"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt, source_text: sourceText, source_name: sourceName })
      });
      if (!response.ok) throw new Error("World compiler returned HTTP " + response.status);
      const payload = await response.json();
      return payload.world as WorldDefinition;
    } catch (error) {
      console.warn("Local API unavailable; using local draft.", error);
    }
  }
  return compileWorldLocally(prompt, sourceText, sourceName);
}

export async function requestNextTurn(
  world: WorldDefinition,
  history: string[],
  playerAction: string
): Promise<StoryTurn> {
  if (USE_LOCAL_API) {
    try {
      const response = await fetch(apiUrl("/api/game/turn"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ world: world, history: history.slice(-6), player_action: playerAction })
      });
      if (!response.ok) throw new Error("Story director returned HTTP " + response.status);
      const payload = await response.json();
      return payload.turn as StoryTurn;
    } catch (error) {
      console.warn("Local API unavailable; using local turn.", error);
    }
  }
  return advanceLocally(world, playerAction, history.length + 1);
}

export function openingTurn(world: WorldDefinition): StoryTurn {
  return createOpeningTurn(world);
}

function compileWorldLocally(prompt: string, sourceText: string, sourceName: string): WorldDefinition {
  const heading = sourceText.match(/^#\s+(.+)$/m);
  const firstSentence = prompt.trim().split(/[。.!?\n]/)[0].trim();
  const filenameTitle = sourceName.replace(/\.(txt|md)$/i, "").trim();
  const title = (heading?.[1] || filenameTitle || firstSentence || "未命名世界").slice(0, 28);
  const sourceExcerpt = sourceText.trim().slice(0, 900);
  const premise = prompt.trim() || sourceExcerpt || "一个等待被探索的未知世界。";
  return {
    id: "world-local-draft",
    title: title,
    tagline: "一个由你的想象开启、仍在等待书写的世界。",
    premise: premise.slice(0, 1200),
    setting: sourceExcerpt || premise.slice(0, 500),
    protagonist_name: "莉雅",
    protagonist_role: "这个世界的引路人",
    opening_narration: "世界的边界在你眼前缓缓展开。" + title + "的第一束光，落在一封尚未拆开的信上。",
    opening_line: "你终于来了。我一直在等一个能够改变故事走向的人。",
    choices: [
      { id: "open-letter", label: "拆开那封等待已久的信", intent: "investigate" },
      { id: "look-around", label: "先观察这个世界的环境", intent: "observe" },
      { id: "talk-guide", label: "询问引路人关于这个世界的秘密", intent: "ask" }
    ]
  };
}
