import { useEffect, useId, useRef, useState } from "react";
import {
  isAbortError,
  loadSample,
  MAX_FILE_BYTES,
  requestSchedule,
  ScheduleError,
  type PlanResponse,
} from "./api";
import { Gantt } from "./gantt";
import { KpiStrip } from "./kpi";
import { SlotTable } from "./table";

export function App() {
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [sourceName, setSourceName] = useState<string | null>(null);
  const [error, setError] = useState<ScheduleError | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [dragDepth, setDragDepth] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);
  const fileInputId = useId();

  useEffect(() => {
    if (!busy) return;
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - started) / 1000));
    }, 250);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    return () => controllerRef.current?.abort();
  }, []);

  function cancelActive() {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setBusy(false);
    setElapsed(0);
  }

  async function run(input: unknown, label: string, controller: AbortController) {
    setBusy(true);
    setElapsed(0);
    setError(null);
    try {
      const result = await requestSchedule(input, controller.signal);
      if (controllerRef.current !== controller) return;
      setPlan(result);
      setSourceName(label);
    } catch (caught) {
      if (isAbortError(caught) || controllerRef.current !== controller) return;
      setPlan(null);
      setSourceName(null);
      setError(caught instanceof ScheduleError ? caught : new ScheduleError("could not reach the scheduler"));
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null;
        setBusy(false);
      }
    }
  }

  function startController(): AbortController {
    controllerRef.current?.abort();
    const next = new AbortController();
    controllerRef.current = next;
    return next;
  }

  async function handleSample() {
    const controller = startController();
    setBusy(true);
    setElapsed(0);
    setError(null);
    try {
      const input = await loadSample(controller.signal);
      if (controllerRef.current !== controller) return;
      await run(input, "sample (20 products, 13 lines)", controller);
    } catch (caught) {
      if (isAbortError(caught) || controllerRef.current !== controller) return;
      controllerRef.current = null;
      setBusy(false);
      setPlan(null);
      setSourceName(null);
      setError(caught instanceof ScheduleError ? caught : new ScheduleError("sample file is unavailable"));
    }
  }

  function takeFile(file: File | undefined) {
    if (!file || busy) return;
    if (file.size > MAX_FILE_BYTES) {
      setPlan(null);
      setSourceName(null);
      setError(new ScheduleError("file is larger than the 2 MB limit"));
      return;
    }
    const controller = startController();
    void file.text().then(
      (text) => {
        if (controllerRef.current !== controller) return;
        let parsed: unknown;
        try {
          parsed = JSON.parse(text) as unknown;
        } catch {
          controllerRef.current = null;
          setPlan(null);
          setSourceName(null);
          setError(new ScheduleError("the file is not JSON"));
          return;
        }
        void run(parsed, file.name, controller);
      },
      () => {
        if (controllerRef.current !== controller) return;
        controllerRef.current = null;
        setPlan(null);
        setSourceName(null);
        setError(new ScheduleError("could not read the file"));
      },
    );
  }

  return (
    <div
      className="page"
      onDragEnter={(event) => {
        event.preventDefault();
        if (!busy) setDragDepth((depth) => depth + 1);
      }}
      onDragOver={(event) => event.preventDefault()}
      onDragLeave={(event) => {
        event.preventDefault();
        setDragDepth((depth) => Math.max(0, depth - 1));
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragDepth(0);
        takeFile(event.dataTransfer.files[0]);
      }}
    >
      {dragDepth > 0 && !busy ? (
        <div className="drop-overlay" aria-hidden="true">
          <div className="drop-overlay-box">Release to schedule this JSON file</div>
        </div>
      ) : null}

      <main>
        <header className="top">
          <div>
            <h1>Filling line scheduler</h1>
            <p className="subtitle">
              {sourceName ? (
                <>
                  Showing <strong>{sourceName}</strong> · Drop another JSON file anywhere to replace
                </>
              ) : (
                "Upload a weekly demand JSON file. All times are shown in the file's IANA time zone."
              )}
            </p>
          </div>
          <div className="actions">
            <label className={busy ? "btn btn-secondary disabled" : "btn btn-secondary"} htmlFor={fileInputId}>
              Choose JSON
            </label>
            <input
              id={fileInputId}
              className="visually-hidden"
              type="file"
              accept="application/json,.json"
              disabled={busy}
              onChange={(event) => {
                takeFile(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void handleSample()}>
              {busy ? `Scheduling… ${elapsed}s` : "Load sample"}
            </button>
            {busy ? (
              <button type="button" className="btn btn-secondary" onClick={cancelActive}>
                Cancel
              </button>
            ) : null}
            {plan ? (
              <button type="button" className="btn btn-secondary" onClick={() => download(plan.schedule)}>
                Download schedule.json
              </button>
            ) : null}
          </div>
        </header>

        {!plan ? (
          <label className={busy ? "drop disabled" : "drop"} htmlFor={fileInputId}>
            <strong>{busy ? `Scheduling… ${elapsed}s` : "Drop a JSON demand file here, or click to choose"}</strong>
            <span>Accepts weekly filling-line input files up to 2 MB</span>
          </label>
        ) : null}

        {error ? (
          <section className="alert alert-error" role="alert">
            <strong>{error.message}</strong>
            {error.details?.length ? (
              <ul>
                {error.details.map((detail, index) => (
                  <li key={`${detail.loc.join(".")}-${index}`}>
                    <code>{detail.loc.join(".")}</code>: {detail.msg}
                  </li>
                ))}
              </ul>
            ) : null}
          </section>
        ) : null}

        {plan ? (
          <>
            {plan.report.fallback ? (
              <div className="alert alert-warn">Fallback solver used: {plan.report.fallback}.</div>
            ) : null}
            {plan.report.minCampaignRelaxed ? (
              <div className="alert alert-warn">
                The 30-minute minimum campaign floor was relaxed to find a feasible plan.
              </div>
            ) : null}

            <KpiStrip schedule={plan.schedule} report={plan.report} />

            <Gantt
              key={plan.schedule.scheduleId}
              schedule={plan.schedule}
              bands={plan.report.bands}
              planEnd={plan.report.planEnd}
              lineHours={plan.report.lineHours}
            />

            <details className="notes">
              <summary>Scheduling goals &amp; assumptions</summary>
              <p>
                Optimizes changeover minutes first, then keeps each product on as few lines as practical. A line
                visits each product at most once, so the search itself cannot produce an A-B-A run. Validation rejects
                the same pattern if a schedule containing it is uploaded. Balancing the busiest line is only a
                tie-breaker and cannot add changeovers, splits, or fragmentation.
              </p>
              {plan.report.hasSpareCapacity ? (
                <p>
                  Because the input has no due dates, production starts at the beginning of the horizon. Remaining days
                  after the plan ends represent spare capacity.
                </p>
              ) : null}
            </details>

            <SlotTable key={`table-${plan.schedule.scheduleId}`} schedule={plan.schedule} />
          </>
        ) : null}
      </main>
    </div>
  );
}

function download(schedule: PlanResponse["schedule"]) {
  const blob = new Blob([JSON.stringify(schedule, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "schedule.json";
  link.click();
  URL.revokeObjectURL(url);
}
