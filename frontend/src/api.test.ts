import { afterEach, describe, expect, it, vi } from "vitest";
import { isAbortError, requestSchedule, ScheduleError } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("requestSchedule", () => {
  it("surfaces structured 422 details from JSON errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: "The file does not match the input format.",
            code: "invalid_input",
            details: [{ loc: ["planningHorizon", "timeZone"], msg: "unknown IANA time zone" }],
          }),
          { status: 422, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    await expect(requestSchedule({})).rejects.toMatchObject({
      name: "Error",
      message: "The file does not match the input format.",
      details: [{ loc: ["planningHorizon", "timeZone"], msg: "unknown IANA time zone" }],
    });
  });

  it("maps non-JSON proxy errors cleanly instead of failing JSON.parse", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("<html><body>413 Request Entity Too Large</body></html>", { status: 413 })),
    );

    await expect(requestSchedule({})).rejects.toThrow(new ScheduleError("file is larger than the 2 MB limit"));

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("<html>504 Gateway Time-out</html>", { status: 504 })),
    );

    await expect(requestSchedule({})).rejects.toThrow(new ScheduleError("request timed out while solving"));
  });

  it("propagates abort errors when cancelled", async () => {
    const controller = new AbortController();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((_url: string, init?: RequestInit) => {
        return new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      }),
    );

    const pending = requestSchedule({}, controller.signal);
    controller.abort();
    try {
      await pending;
      expect.unreachable("expected abort rejection");
    } catch (caught) {
      expect(isAbortError(caught)).toBe(true);
    }
  });
});
