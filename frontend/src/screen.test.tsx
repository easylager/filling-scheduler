// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";
import type { Band, Report, Schedule } from "./api";
import { Gantt } from "./gantt";
import { SlotTable } from "./table";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const zone = "Asia/Bangkok";

const schedule: Schedule = {
  scheduleId: "s-screen",
  timeZone: zone,
  lines: [
    {
      line: "L1",
      slots: [
        {
          type: "production",
          start: "2026-08-17T08:30:00+07:00",
          end: "2026-08-17T09:30:00+07:00",
          product: "A",
          quantityUnits: 100,
        },
      ],
    },
    {
      line: "L2",
      slots: [
        {
          type: "production",
          start: "2026-08-17T08:30:00+07:00",
          end: "2026-08-17T09:00:00+07:00",
          product: "B",
          quantityUnits: 40,
        },
      ],
    },
  ],
  summary: {
    producedByProduct: { A: 100, B: 40 },
    totalChangeoverMinutes: 0,
    productsSplitAcrossMultipleLines: 0,
    slotCount: 2,
  },
};

const bands: Band[] = [{ start: "2026-08-17T08:00:00+07:00", end: "2026-08-18T08:00:00+07:00", kind: "work" }];

const report: Report = {
  solverStatus: "OPTIMAL",
  solverStatusStage2: "OPTIMAL",
  changeoverMinutes: 0,
  changeoverLowerBound: 0,
  changeoverGap: 0,
  changeoverCount: 0,
  changeoverMinutesInWorkingTime: 0,
  changeoverMinutesInBreaksOrGaps: 0,
  productsSplitAcrossMultipleLines: 0,
  fragmentation: 0,
  maxSimultaneousChangeovers: 0,
  planEnd: "2026-08-17T09:30:00+07:00",
  busiestLineHours: 1,
  linesUsed: 2,
  lineCount: 2,
  lineHours: { L1: 1, L2: 0.5 },
  capacityMode: "conservative",
  minCampaignRelaxed: false,
  fallback: null,
  solveSeconds: 0.2,
  hasSpareCapacity: true,
  validation: { ok: true, errors: [] },
  bands,
};

test("clicking a production bar highlights that product", async () => {
  const user = userEvent.setup();
  render(<Gantt schedule={schedule} bands={bands} planEnd={report.planEnd} lineHours={report.lineHours} />);

  await user.click(screen.getByRole("button", { name: "A" }));

  expect(screen.getByRole("button", { name: "Clear" })).toBeTruthy();
  expect(screen.getByText("100 units · L1")).toBeTruthy();
});

test("the slot table can be narrowed to one line", async () => {
  const user = userEvent.setup();
  render(<SlotTable schedule={schedule} />);

  expect(screen.getByText("Showing 2 of 2 slots in Asia/Bangkok")).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Filter by line"), "L2");
  expect(screen.getByText("Showing 1 of 2 slots in Asia/Bangkok")).toBeTruthy();
  expect(screen.queryByText("A")).toBeNull();
  expect(screen.getByText("B")).toBeTruthy();
});

test("loading the sample shows the returned schedule", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (String(url).includes("/api/sample")) {
        return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
      }
      return new Response(JSON.stringify({ schedule, report }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }),
  );

  render(<App />);
  await user.click(screen.getByRole("button", { name: "Load sample" }));

  expect(await screen.findByText("sample (20 products, 13 lines)")).toBeTruthy();
  expect(screen.getByRole("region", { name: "Schedule timeline" })).toBeTruthy();
});

test("cancel stops a schedule request that has not returned", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, init?: RequestInit) => {
      return new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    }),
  );

  render(<App />);
  await user.click(screen.getByRole("button", { name: "Load sample" }));
  await user.click(await screen.findByRole("button", { name: "Cancel" }));

  expect(await screen.findByRole("button", { name: "Load sample" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
});
