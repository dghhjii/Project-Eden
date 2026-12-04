import type {
  FactionRelationState,
  FactionState,
  WorldDefinition,
  WorldState
} from "../types";
import "./FactionStatusPanel.css";

interface FactionStatusPanelProps {
  world: WorldDefinition;
  worldState: WorldState;
}

function formatValue(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(value)
    : "未知";
}

function latestByTurn<T extends { last_updated_turn: number }>(
  current: T | undefined,
  candidate: T
): T {
  return !current || candidate.last_updated_turn > current.last_updated_turn
    ? candidate
    : current;
}

function uniqueFactionDefinitions(world: WorldDefinition) {
  const seen = new Set<string>();
  return world.world_bible.factions.filter((faction) => {
    if (!faction.id || seen.has(faction.id)) return false;
    seen.add(faction.id);
    return true;
  });
}

function indexFactionStates(states: FactionState[] | undefined) {
  const indexed = new Map<string, FactionState>();
  for (const state of states ?? []) {
    if (!state.faction_id) continue;
    indexed.set(
      state.faction_id,
      latestByTurn(indexed.get(state.faction_id), state)
    );
  }
  return indexed;
}

function uniqueRelations(relations: FactionRelationState[] | undefined) {
  const indexed = new Map<string, FactionRelationState>();
  for (const relation of relations ?? []) {
    if (!relation.faction_a_id || !relation.faction_b_id) continue;
    const pair = [relation.faction_a_id, relation.faction_b_id].sort();
    const key = JSON.stringify(pair);
    indexed.set(key, latestByTurn(indexed.get(key), relation));
  }
  return Array.from(indexed.values()).sort((left, right) => {
    const leftKey = [left.faction_a_id, left.faction_b_id].sort().join("|");
    const rightKey = [right.faction_a_id, right.faction_b_id].sort().join("|");
    return leftKey.localeCompare(rightKey);
  });
}

function ResourceLevels({ state }: { state?: FactionState }) {
  const resources = state?.resource_levels
    ? Object.entries(state.resource_levels)
    : [];

  if (resources.length === 0) {
    return <span className="faction-status-muted">暂无资源等级记录</span>;
  }

  return (
    <ul className="faction-status-resources">
      {resources.map(([resource, level]) => (
        <li key={resource}>
          <span>{resource}</span>
          <strong>{formatValue(level)}</strong>
        </li>
      ))}
    </ul>
  );
}

export function FactionStatusPanel({
  world,
  worldState
}: FactionStatusPanelProps) {
  const factions = uniqueFactionDefinitions(world);
  const states = indexFactionStates(worldState.faction_states);
  const relations = uniqueRelations(worldState.faction_relations);
  const factionNames = new Map(
    factions.map((faction) => [faction.id, faction.name || "名称未记录"] as const)
  );
  const knownFactionIds = new Set(factionNames.keys());
  const unmatchedStates = Array.from(states.values()).filter(
    (state) => !knownFactionIds.has(state.faction_id)
  );

  const factionName = (id: string) =>
    factionNames.get(id) ?? "未知派系";

  return (
    <section className="faction-status-panel" aria-labelledby="faction-status-title">
      <header className="faction-status-header">
        <div>
          <span className="faction-status-kicker">WORLD FACTIONS</span>
          <h2 id="faction-status-title">势力态势</h2>
        </div>
        <span className="faction-status-count">{factions.length} 个已登记派系</span>
      </header>

      {factions.length === 0 ? (
        <p className="faction-status-empty">世界设定中尚无已登记派系。</p>
      ) : (
        <div className="faction-status-grid">
          {factions.map((faction) => {
            const state = states.get(faction.id);
            return (
              <article className="faction-status-card" key={faction.id}>
                <div className="faction-status-card-heading">
                  <h3>{faction.name || "名称未记录"}</h3>
                  <span className={state ? "faction-status-known" : "faction-status-unknown"}>
                    {state ? "状态已记录" : "状态未记录"}
                  </span>
                </div>

                <dl className="faction-status-metrics">
                  <div>
                    <dt>影响力</dt>
                    <dd>{formatValue(state?.influence)}</dd>
                  </div>
                  <div>
                    <dt>凝聚力</dt>
                    <dd>{formatValue(state?.cohesion)}</dd>
                  </div>
                </dl>

                <div className="faction-status-resource-block">
                  <span className="faction-status-label">资源等级</span>
                  <ResourceLevels state={state} />
                </div>
              </article>
            );
          })}
        </div>
      )}

      <section className="faction-status-relations" aria-labelledby="faction-relations-title">
        <div className="faction-status-section-heading">
          <h3 id="faction-relations-title">已记录关系</h3>
          <span>{relations.length} 条</span>
        </div>
        {relations.length === 0 ? (
          <p className="faction-status-empty">尚无已记录的派系关系。</p>
        ) : (
          <ul className="faction-status-relation-list">
            {relations.map((relation) => (
              <li
                key={[relation.faction_a_id, relation.faction_b_id].sort().join("::")}
                className="faction-status-relation"
              >
                <div className="faction-status-relation-parties">
                  <strong>{factionName(relation.faction_a_id)}</strong>
                  <span aria-hidden="true">↔</span>
                  <strong>{factionName(relation.faction_b_id)}</strong>
                </div>
                <div className="faction-status-relation-detail">
                  <span>{relation.label || "关系标签未知"}</span>
                  <small>关系分值：{formatValue(relation.score)}</small>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {unmatchedStates.length > 0 && (
        <section className="faction-status-unmatched" aria-label="未匹配的派系状态">
          <div className="faction-status-section-heading">
            <h3>未匹配的派系状态</h3>
            <span>{unmatchedStates.length} 条</span>
          </div>
          <ul>
            {unmatchedStates.map((state) => (
              <li key={state.faction_id}>
                <span>未知派系（{state.faction_id}）</span>
                <span>影响力 {formatValue(state.influence)}</span>
                <span>凝聚力 {formatValue(state.cohesion)}</span>
              </li>
            ))}
          </ul>
          <p className="faction-status-muted">这些状态记录没有对应的世界派系资料，故不推断其名称或设定。</p>
        </section>
      )}
    </section>
  );
}
