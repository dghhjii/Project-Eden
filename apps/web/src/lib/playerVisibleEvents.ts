import type { WorldDefinition, WorldEventState, WorldState } from "../types";

type EventWorld = Pick<WorldDefinition, "protagonist_name"> & {
  world_bible: Pick<WorldDefinition["world_bible"], "characters">;
};

interface PlayerVisibleEventRow {
  event: WorldEventState;
  causes: string;
}

interface PlayerVisibleEvents {
  count: number;
  recent: PlayerVisibleEventRow[];
}

// A presentation-only projection. Never infer knowledge from presence,
// participation, typed references, event summaries, or the global ledger.
export function projectPlayerVisibleEvents(
  world: EventWorld,
  state: Pick<WorldState, "events"> | null
): PlayerVisibleEvents {
  const empty = { count: 0, recent: [] };
  const characters = world.world_bible.characters;
  const name = world.protagonist_name;
  if (typeof name !== "string" || !name.trim()) return empty;
  const matches = characters.filter(character => character.name === name);
  if (matches.length !== 1) return empty;
  const playerId = matches[0].id;
  if (typeof playerId !== "string" || !playerId.trim() ||
      characters.filter(character => character.id === playerId).length !== 1) return empty;

  const events = state?.events ?? [];
  const idCounts = new Map<string, number>();
  for (const event of events) {
    idCounts.set(event.id, (idCounts.get(event.id) ?? 0) + 1);
  }
  // Count collisions across the entire ledger, including hidden records.
  const visible = events.filter(event =>
    typeof event.id === "string" && Boolean(event.id.trim()) &&
    idCounts.get(event.id) === 1 &&
    Array.isArray(event.known_by_character_ids) &&
    event.known_by_character_ids.includes(playerId)
  );
  const visibleById = new Map(visible.map(event => [event.id, event]));
  const recent = visible
    .sort((left, right) => {
      const leftTime = (left.day_index ?? 1) * 1440 + (left.minute_of_day ?? 480);
      const rightTime = (right.day_index ?? 1) * 1440 + (right.minute_of_day ?? 480);
      return rightTime - leftTime || right.turn_index - left.turn_index;
    })
    .slice(0, 4)
    .map(event => ({
      event,
      causes: (event.caused_by_event_ids ?? [])
        .map(id => visibleById.get(id)?.summary)
        .filter((summary): summary is string => Boolean(summary))
        .join("；")
    }));

  return { count: visible.length, recent };
}
