import type { components } from "./types";

export const MAX_FILE_BYTES = 2_000_000;

type Schemas = components["schemas"];

export type ProductionSlot = Schemas["ProductionSlot"];
export type ChangeoverSlot = Schemas["ChangeoverSlot"];
export type Slot = ProductionSlot | ChangeoverSlot;
export type Schedule = Schemas["ScheduleDocument"];
export type Band = Schemas["CalendarBand"];
export type Report = Schemas["ScheduleReport"];
export type PlanResponse = Schemas["PlanResponse"];

export async function loadSample(signal?: AbortSignal): Promise<unknown> {
  const response = await fetch("/api/sample", { signal });
  if (!response.ok) {
    throw new ScheduleError(fallbackMessage(response.status, "sample file is unavailable"));
  }
  return parseJson(response);
}

export async function requestSchedule(input: unknown, signal?: AbortSignal): Promise<PlanResponse> {
  const response = await fetch("/api/schedule", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
  const body = await tryParseJson(response);
  if (!response.ok) {
    const message = isError(body) ? body.error : fallbackMessage(response.status);
    const details = isError(body) ? body.details : undefined;
    throw new ScheduleError(message, details);
  }
  if (!isPlanResponse(body)) {
    throw new ScheduleError("unexpected response from server");
  }
  return body;
}

export class ScheduleError extends Error {
  details?: { loc: (string | number)[]; msg: string }[];
  constructor(message: string, details?: { loc: (string | number)[]; msg: string }[]) {
    super(message);
    this.details = details;
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException
    ? error.name === "AbortError"
    : error instanceof Error && error.name === "AbortError";
}

function isPlanResponse(body: unknown): body is PlanResponse {
  return typeof body === "object" && body !== null && "schedule" in body && "report" in body;
}

async function parseJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new ScheduleError("unexpected response from server");
  }
}

async function tryParseJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

function fallbackMessage(status: number, defaultMessage?: string): string {
  if (status === 413) return "file is larger than the 2 MB limit";
  if (status === 503) return "The scheduler is busy. Try again in a few seconds.";
  if (status === 504) return "request timed out while solving";
  return defaultMessage ?? `request failed (${status})`;
}

function isError(body: unknown): body is { error: string; details?: { loc: (string | number)[]; msg: string }[] } {
  return typeof body === "object" && body !== null && "error" in body && typeof body.error === "string";
}
