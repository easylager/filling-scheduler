import { useMemo, useState } from "react";
import type { Band, Schedule, Slot } from "./api";
import { productColor } from "./colors";
import { clockLabel, dayHeading, dayKey, formatSlotTime, instant, shiftDay, zonedMidnight } from "./time";

type View = "day" | "active" | "week";

const TRACK_PX = 960;

export function Gantt({
  schedule,
  bands,
  planEnd,
  lineHours,
}: {
  schedule: Schedule;
  bands: Band[];
  planEnd: string | null;
  lineHours?: Record<string, number>;
}) {
  const zone = schedule.timeZone;
  const horizonStart = bands[0] ? instant(bands[0].start) : (firstInstant(schedule) ?? 0);
  const horizonEnd = bands.length ? instant(bands[bands.length - 1].end) : horizonStart + 1;
  const anchor = firstInstant(schedule) ?? horizonStart;
  const [view, setView] = useState<View>("day");
  const [day, setDay] = useState<string>(() => dayKey(anchor, zone));
  const [selected, setSelected] = useState<string | null>(null);

  const horizonDays = useMemo(() => enumerateDays(horizonStart, horizonEnd, zone), [horizonStart, horizonEnd, zone]);
  const activeDays = useMemo(() => daysWithSlots(schedule, horizonDays, zone), [schedule, horizonDays, zone]);
  const selectedInfo = useMemo(() => (selected ? productSummary(schedule, selected) : null), [schedule, selected]);

  const range = windowFor(view, day, zone, horizonStart, horizonEnd, schedule, planEnd);
  const span = Math.max(range.end - range.start, 1);
  const ticks = axisTicks(view, range.start, range.end, zone);
  const firstDay = horizonDays[0] ?? dayKey(horizonStart, zone);
  const lastDay = horizonDays[horizonDays.length - 1] ?? dayKey(horizonEnd - 1, zone);
  const showDayPills = horizonDays.length > 1 && horizonDays.length <= 8;

  return (
    <section className="card gantt" aria-label="Schedule timeline">
      <div className="gantt-header">
        <div className="gantt-controls">
          <div className="segmented" role="group" aria-label="Timeline scale">
            <button
              type="button"
              className={view === "day" ? "seg active" : "seg"}
              aria-pressed={view === "day"}
              onClick={() => setView("day")}
            >
              Day
            </button>
            <button
              type="button"
              className={view === "active" ? "seg active" : "seg"}
              aria-pressed={view === "active"}
              onClick={() => setView("active")}
              title="Zoom from the first scheduled slot to the last"
            >
              Active span
            </button>
            <button
              type="button"
              className={view === "week" ? "seg active" : "seg"}
              aria-pressed={view === "week"}
              onClick={() => setView("week")}
              title="Show the entire planning horizon"
            >
              Full week
            </button>
          </div>

          {view === "day" ? (
            <div className="day-nav" role="group" aria-label="Day navigation">
              <button
                type="button"
                className="step-btn"
                aria-label="Previous day"
                disabled={day === firstDay}
                onClick={() => setDay((current) => shiftDay(current, -1, zone))}
              >
                ‹
              </button>
              {showDayPills ? (
                <div className="day-pills">
                  {horizonDays.map((key) => {
                    const hasWork = activeDays.has(key);
                    const isCurrent = key === day;
                    return (
                      <button
                        key={key}
                        type="button"
                        className={
                          isCurrent ? "day-pill active" : hasWork ? "day-pill has-work" : "day-pill empty-day"
                        }
                        aria-pressed={isCurrent}
                        onClick={() => setDay(key)}
                      >
                        {shortDayLabel(zonedMidnight(key, zone), zone)}
                        {hasWork ? <span className="day-dot" aria-hidden="true" /> : null}
                      </button>
                    );
                  })}
                </div>
              ) : (
                <span className="day-current">{dayHeading(zonedMidnight(day, zone), zone)}</span>
              )}
              <button
                type="button"
                className="step-btn"
                aria-label="Next day"
                disabled={day === lastDay}
                onClick={() => setDay((current) => shiftDay(current, 1, zone))}
              >
                ›
              </button>
            </div>
          ) : (
            <span className="scale-caption">
              {view === "week"
                ? `${dayHeading(horizonStart, zone)} – ${dayHeading(horizonEnd - 1, zone)}`
                : `${dayHeading(range.start, zone)}, ${clockLabel(range.start, zone)} – ${dayHeading(range.end, zone)}, ${clockLabel(range.end, zone)}`}
            </span>
          )}
        </div>

        <div className="gantt-subheader">
          <div className="gantt-legend" aria-label="Chart legend">
            <span>
              <i className="swatch swatch-prod" /> Production
            </span>
            <span>
              <i className="swatch swatch-co" /> Changeover
            </span>
            <span>
              <i className="swatch swatch-break" /> Break / shift gap
            </span>
            <span>
              <i className="swatch swatch-closed" /> Closed
            </span>
          </div>

          {selected && selectedInfo ? (
            <div className="highlight-pill">
              <span className="swatch swatch-dot" style={{ background: productColor(selected) }} />
              <strong>{selected}</strong>
              <span>
                {selectedInfo.units.toLocaleString("en-GB")} units · {selectedInfo.lines.join(", ")}
              </span>
              <button type="button" className="pill-clear" onClick={() => setSelected(null)}>
                Clear
              </button>
            </div>
          ) : (
            <span className="gantt-hint">Click any production bar to highlight that product</span>
          )}
        </div>
      </div>

      <div className="gantt-scroll">
        <div className="gantt-row gantt-axis-row">
          <div className="gantt-name gantt-name-head">Line</div>
          <div className="gantt-track gantt-axis">
            {ticks.map((tick) => (
              <div key={tick.ms} className="tick" style={{ left: `${((tick.ms - range.start) / span) * 100}%` }}>
                <span>{tick.label}</span>
              </div>
            ))}
          </div>
        </div>
        {schedule.lines.map((line) => {
          const hours = lineHours?.[line.line];
          return (
            <div className="gantt-row" key={line.line}>
              <div className="gantt-name">
                <span className="line-code">{line.line}</span>
                {hours !== undefined ? <span className="line-hours">{hours.toFixed(1)}h</span> : null}
              </div>
              <div className="gantt-track">
                {ticks.map((tick) => (
                  <div
                    key={tick.ms}
                    className="gridline"
                    style={{ left: `${((tick.ms - range.start) / span) * 100}%` }}
                  />
                ))}
                {bands.map((band) =>
                  overlaps(instant(band.start), instant(band.end), range.start, range.end) ? (
                    <div
                      key={`${band.kind}-${band.start}`}
                      className={`band band-${band.kind}`}
                      style={box(instant(band.start), instant(band.end), range.start, span)}
                    />
                  ) : null,
                )}
                {line.slots.map((slot, index) =>
                  overlaps(instant(slot.start), instant(slot.end), range.start, range.end) ? (
                    <Bar
                      key={`${line.line}-${index}`}
                      slot={slot}
                      zone={zone}
                      start={range.start}
                      span={span}
                      selected={selected}
                      onPick={(product) => setSelected((current) => (current === product ? null : product))}
                    />
                  ) : null,
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Bar({
  slot,
  zone,
  start,
  span,
  selected,
  onPick,
}: {
  slot: Slot;
  zone: string;
  start: number;
  span: number;
  selected: string | null;
  onPick: (product: string) => void;
}) {
  const from = instant(slot.start);
  const to = instant(slot.end);
  const style = box(from, to, start, span);
  const pixels = ((to - from) / span) * TRACK_PX;
  if (slot.type === "changeover") {
    const text = `${slot.fromProduct}→${slot.toProduct}`;
    return (
      <div
        className="bar changeover"
        style={style}
        title={`${text} (${slot.durationMinutes} min) · ${formatSlotTime(slot.start, zone)} – ${formatSlotTime(slot.end, zone)}`}
      >
        {pixels >= text.length * 7.5 + 10 ? text : ""}
      </div>
    );
  }
  const dimmed = selected !== null && selected !== slot.product;
  const active = selected === slot.product;
  return (
    <button
      type="button"
      className={active ? "bar production selected" : dimmed ? "bar production dimmed" : "bar production"}
      style={{ ...style, background: productColor(slot.product) }}
      title={`${slot.product} · ${slot.quantityUnits.toLocaleString("en-GB")} units · ${formatSlotTime(slot.start, zone)} – ${formatSlotTime(slot.end, zone)}`}
      onClick={() => onPick(slot.product)}
    >
      {pixels >= slot.product.length * 8 + 10 ? slot.product : ""}
    </button>
  );
}

function box(from: number, to: number, start: number, span: number): { left: string; width: string } {
  return {
    left: `${((from - start) / span) * 100}%`,
    width: `${((to - from) / span) * 100}%`,
  };
}

function overlaps(from: number, to: number, start: number, end: number): boolean {
  return to > start && from < end;
}

function enumerateDays(horizonStart: number, horizonEnd: number, zone: string): string[] {
  const days: string[] = [];
  let cursor = dayKey(horizonStart, zone);
  const last = dayKey(Math.max(horizonStart, horizonEnd - 1), zone);
  for (let guard = 0; guard < 32; guard += 1) {
    days.push(cursor);
    if (cursor === last) break;
    const next = shiftDay(cursor, 1, zone);
    if (next === cursor) break;
    cursor = next;
  }
  return days;
}

function daysWithSlots(schedule: Schedule, horizonDays: string[], zone: string): Set<string> {
  const bounds = horizonDays.map((key) => ({
    key,
    start: zonedMidnight(key, zone),
    end: zonedMidnight(shiftDay(key, 1, zone), zone),
  }));
  const active = new Set<string>();
  for (const line of schedule.lines) {
    for (const slot of line.slots) {
      const from = instant(slot.start);
      const to = instant(slot.end);
      for (const b of bounds) {
        if (overlaps(from, to, b.start, b.end)) active.add(b.key);
      }
    }
  }
  return active;
}

function productSummary(schedule: Schedule, product: string): { units: number; lines: string[] } {
  let units = 0;
  const lines = new Set<string>();
  for (const line of schedule.lines) {
    for (const slot of line.slots) {
      if (slot.type === "production" && slot.product === product) {
        units += slot.quantityUnits;
        lines.add(line.line);
      }
    }
  }
  return { units, lines: Array.from(lines) };
}

function shortDayLabel(ms: number, zone: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    weekday: "short",
    day: "numeric",
  }).format(ms);
}

function firstInstant(schedule: Schedule): number | null {
  let best: number | null = null;
  for (const line of schedule.lines) {
    for (const slot of line.slots) {
      if (slot.type !== "production") continue;
      const value = instant(slot.start);
      if (best === null || value < best) best = value;
    }
  }
  return best;
}

function lastInstant(schedule: Schedule, planEnd: string | null): number | null {
  if (planEnd) return instant(planEnd);
  let best: number | null = null;
  for (const line of schedule.lines) {
    for (const slot of line.slots) {
      const value = instant(slot.end);
      if (best === null || value > best) best = value;
    }
  }
  return best;
}

function windowFor(
  view: View,
  day: string,
  zone: string,
  horizonStart: number,
  horizonEnd: number,
  schedule: Schedule,
  planEnd: string | null,
): { start: number; end: number } {
  if (view === "day") {
    const start = zonedMidnight(day, zone);
    return { start, end: zonedMidnight(shiftDay(day, 1, zone), zone) };
  }
  if (view === "week") return { start: horizonStart, end: horizonEnd };
  const start = firstInstant(schedule) ?? horizonStart;
  const end = lastInstant(schedule, planEnd) ?? horizonEnd;
  return { start, end: Math.max(end, start + 60_000) };
}

function axisTicks(view: View, start: number, end: number, zone: string): { ms: number; label: string }[] {
  const span = end - start;
  if (view === "day" || span <= 36 * 60 * 60 * 1000) {
    const ticks: { ms: number; label: string }[] = [];
    const step = 2 * 60 * 60 * 1000;
    const first = Math.ceil(start / step) * step;
    for (let ms = first; ms < end; ms += step) ticks.push({ ms, label: clockLabel(ms, zone) });
    return ticks;
  }
  const ticks: { ms: number; label: string }[] = [];
  let day = dayKey(start, zone);
  for (let guard = 0; guard < 16; guard += 1) {
    const ms = zonedMidnight(day, zone);
    if (ms >= end) break;
    if (ms >= start) ticks.push({ ms, label: dayHeading(ms, zone) });
    const next = shiftDay(day, 1, zone);
    if (next === day) break;
    day = next;
  }
  return ticks;
}
