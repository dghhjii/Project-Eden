import type { WorldState } from "../types";
import "./WorldClock.css";

type WorldClockState = Pick<WorldState, "world_time" | "day_index" | "minute_of_day">;

interface WorldClockProps {
  worldState: WorldClockState | null | undefined;
}

interface ParsedWorldTime {
  dayIndex: number;
  hour: number;
  minute: number;
}

interface OptionalInteger {
  present: boolean;
  valid: boolean;
  value?: number;
}

function readOptionalInteger(value: unknown, minimum: number, maximum: number): OptionalInteger {
  if (value === undefined || value === null) {
    return { present: false, valid: true };
  }

  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < minimum || value > maximum) {
    return { present: true, valid: false };
  }

  return { present: true, valid: true, value };
}

/**
 * Parse the canonical display string emitted by the world-state runtime:
 * "第 1 天 08:30". This function never derives time from the host clock.
 */
export function parseWorldClockTime(value: unknown): ParsedWorldTime | null {
  if (typeof value !== "string") return null;

  const match = /^第\s*(\d+)\s*天\s+(\d{2}):(\d{2})$/.exec(value.trim());
  if (!match) return null;

  const dayIndex = Number(match[1]);
  const hour = Number(match[2]);
  const minute = Number(match[3]);

  if (
    !Number.isSafeInteger(dayIndex) ||
    dayIndex < 1 ||
    !Number.isInteger(hour) ||
    hour < 0 ||
    hour > 23 ||
    !Number.isInteger(minute) ||
    minute < 0 ||
    minute > 59
  ) {
    return null;
  }

  return { dayIndex, hour, minute };
}

export function WorldClock({ worldState }: WorldClockProps) {
  const parsed = parseWorldClockTime(worldState?.world_time);
  const dayIndex = readOptionalInteger(worldState?.day_index, 1, Number.MAX_SAFE_INTEGER);
  const minuteOfDay = readOptionalInteger(worldState?.minute_of_day, 0, 1439);

  const optionalFieldsValid = dayIndex.valid && minuteOfDay.valid;
  const fieldsAgree =
    parsed !== null &&
    (!dayIndex.present || dayIndex.value === parsed.dayIndex) &&
    (!minuteOfDay.present || minuteOfDay.value === parsed.hour * 60 + parsed.minute);
  const isKnown = parsed !== null && optionalFieldsValid && fieldsAgree;

  const timeLabel = isKnown && parsed
    ? `${String(parsed.hour).padStart(2, "0")}:${String(parsed.minute).padStart(2, "0")}`
    : "未知";

  return (
    <section
      className="world-clock"
      aria-label={isKnown && parsed ? `世界时间：第 ${parsed.dayIndex} 天 ${timeLabel}` : "世界时间未知"}
      data-time-state={isKnown ? "known" : "unknown"}
    >
      <div className="world-clock__heading">
        <span className="world-clock__symbol" aria-hidden="true">◷</span>
        <span className="world-clock__eyebrow">WORLD CLOCK</span>
      </div>

      {isKnown && parsed ? (
        <div className="world-clock__reading">
          <span className="world-clock__day">第 {parsed.dayIndex} 天</span>
          <strong className="world-clock__time">{timeLabel}</strong>
        </div>
      ) : (
        <div className="world-clock__unknown">
          <strong>时间未知</strong>
          <span>世界时间缺失或无效</span>
        </div>
      )}

      {isKnown && (dayIndex.present || minuteOfDay.present) && (
        <div className="world-clock__metadata" aria-label="世界时间数据">
          {dayIndex.present && <span>DAY INDEX <b>{dayIndex.value}</b></span>}
          {minuteOfDay.present && <span>当日分钟 <b>{minuteOfDay.value}</b></span>}
        </div>
      )}
    </section>
  );
}
