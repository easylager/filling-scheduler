/** Wall-clock label in the file's zone. The ISO offset is shown as written. */

export function formatSlotTime(iso: string, timeZone: string): string {
  const formatted = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    weekday: "short",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
  const offset = iso.slice(-6);
  return `${formatted} ${offset}`;
}

export function instant(iso: string): number {
  return new Date(iso).getTime();
}

type Clock = { year: number; month: number; day: number; hour: number; minute: number };

export function zonedClock(ms: number, timeZone: string): Clock {
  const bag: Record<string, string> = {};
  for (const part of new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(ms)) {
    if (part.type !== "literal") bag[part.type] = part.value;
  }
  let hour = Number(bag.hour);
  if (hour === 24) hour = 0;
  return {
    year: Number(bag.year),
    month: Number(bag.month),
    day: Number(bag.day),
    hour,
    minute: Number(bag.minute),
  };
}

export function dayKey(ms: number, timeZone: string): string {
  const clock = zonedClock(ms, timeZone);
  return `${clock.year}-${pad(clock.month)}-${pad(clock.day)}`;
}

/** Resolve `YYYY-MM-DD 00:00` in `timeZone` to UTC ms via fixed-point adjustment (no external tz library). */
export function zonedMidnight(day: string, timeZone: string): number {
  const [year, month, date] = day.split("-").map(Number);
  let guess = Date.UTC(year, month - 1, date);
  for (let step = 0; step < 4; step += 1) {
    const clock = zonedClock(guess, timeZone);
    const seen = Date.UTC(clock.year, clock.month - 1, clock.day, clock.hour, clock.minute);
    const target = Date.UTC(year, month - 1, date, 0, 0);
    if (seen === target) return guess;
    guess += target - seen;
  }
  return guess;
}

/** Step by `delta` calendar days from local noon so 23h/25h DST days never skip or repeat a date. */
export function shiftDay(day: string, delta: number, timeZone: string): string {
  const noon = zonedMidnight(day, timeZone) + 12 * 60 * 60 * 1000;
  return dayKey(noon + delta * 24 * 60 * 60 * 1000, timeZone);
}

export function clockLabel(ms: number, timeZone: string): string {
  const clock = zonedClock(ms, timeZone);
  return `${pad(clock.hour)}:${pad(clock.minute)}`;
}

export function dayHeading(ms: number, timeZone: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone,
    weekday: "short",
    day: "2-digit",
    month: "short",
  }).format(ms);
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}
