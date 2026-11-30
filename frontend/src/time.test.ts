import { dayKey, formatSlotTime, shiftDay, zonedMidnight } from "./time";

test("keeps Bangkok wall time when the process zone is New York", () => {
  const label = formatSlotTime("2026-08-17T08:30:00+07:00", "Asia/Bangkok");
  expect(label).toContain("08:30");
  expect(label).toContain("+07:00");
  expect(label).not.toContain("21:30");
});

test("a Bangkok instant belongs to the Bangkok calendar day", () => {
  const zone = "Asia/Bangkok";
  const key = dayKey(Date.parse("2026-08-17T08:30:00+07:00"), zone);
  expect(key).toBe("2026-08-17");
  expect(new Date(zonedMidnight(key, zone)).toISOString()).toBe("2026-08-16T17:00:00.000Z");
  expect(shiftDay(key, 1, zone)).toBe("2026-08-18");
});

test("the day after a Berlin clock change is the next calendar date", () => {
  expect(shiftDay("2026-10-24", 1, "Europe/Berlin")).toBe("2026-10-25");
  expect(dayKey(Date.parse("2026-10-25T12:00:00+01:00"), "Europe/Berlin")).toBe("2026-10-25");
});
