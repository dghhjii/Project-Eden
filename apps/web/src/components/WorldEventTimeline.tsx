import "./WorldEventTimeline.css";
import type { projectPlayerVisibleEvents } from "../lib/playerVisibleEvents";

type PlayerVisibleEventsProjection = ReturnType<typeof projectPlayerVisibleEvents>;

interface WorldEventTimelineProps {
  projection: PlayerVisibleEventsProjection;
  all?:boolean;
}

export function WorldEventTimeline({ projection, all=false }: WorldEventTimelineProps) {
  const { count, recent } = projection;

  return (
    <section className="world-event-timeline" aria-label={all?"全部事件时间线":"玩家已知事件时间线"} aria-live="polite">
      <header className="world-event-timeline__header">
        <div>
          <span className="world-event-timeline__eyebrow">WORLD RECORD</span>
          <h2>{all?"全部事件":"已知事件"}</h2>
        </div>
        <span className="world-event-timeline__count" aria-label={`共 ${count} 条${all?"全部":"已知"}事件`}>
          {count}
        </span>
      </header>

      {recent.length === 0 ? (
        <p className="world-event-timeline__empty">目前没有可回顾的事件</p>
      ) : (
        <ol className="world-event-timeline__list">
          {recent.map(({ event, causes }) => (
            <li className="world-event-timeline__item" key={event.id}>
              <div className="world-event-timeline__meta">
                <time>{event.world_time || "时间未记录"}</time>
              </div>
              <p className="world-event-timeline__summary">{event.summary}</p>
              {causes && (
                <p className="world-event-timeline__causes">
                  <span>前因</span>
                  {causes}
                </p>
              )}
            </li>
          ))}
        </ol>
      )}

      {count > recent.length && (
        <p className="world-event-timeline__footnote">
          显示最近 {recent.length} 条，共 {count} 条{all?"事件":"已知事件"}
        </p>
      )}
    </section>
  );
}
