import type { Report, Schedule } from "./api";
import { formatSlotTime } from "./time";

export function KpiStrip({ schedule, report }: { schedule: Schedule; report: Report }) {
  const bound = report.changeoverLowerBound === null ? "no lower bound" : `LB ${report.changeoverLowerBound} min`;
  const end = report.planEnd ? formatSlotTime(report.planEnd, schedule.timeZone) : "No production";
  const optimal = report.solverStatus === "OPTIMAL";
  const valid = report.validation.ok;

  return (
    <section className="kpi-wrap" aria-label="Schedule summary">
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-head">
            <span className="kpi-label">Changeover time</span>
            <span className={optimal ? "badge badge-ok" : "badge badge-warn"}>{report.solverStatus}</span>
          </div>
          <div className="kpi-value">{report.changeoverMinutes} min</div>
          <div className="kpi-note">
            {bound} · {report.changeoverCount} {report.changeoverCount === 1 ? "switch" : "switches"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <span className="kpi-label">Split &amp; fragmentation</span>
            <span className={report.fragmentation === 0 ? "badge badge-ok" : "badge badge-bad"}>
              {report.fragmentation === 0 ? "Clean" : `${report.fragmentation} A-B-A`}
            </span>
          </div>
          <div className="kpi-value">
            {report.productsSplitAcrossMultipleLines}{" "}
            <span className="kpi-unit">{report.productsSplitAcrossMultipleLines === 1 ? "split" : "splits"}</span>
          </div>
          <div className="kpi-note">{report.fragmentation} fragmented runs</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <span className="kpi-label">Plan ends</span>
            <span className="badge badge-muted">{schedule.timeZone}</span>
          </div>
          <div className="kpi-value kpi-value-sm">{end}</div>
          <div className="kpi-note">Busiest line {report.busiestLineHours} h</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <span className="kpi-label">Lines &amp; validation</span>
            <span className={valid ? "badge badge-ok" : "badge badge-bad"}>{valid ? "Passed" : "Failed"}</span>
          </div>
          <div className="kpi-value">
            {report.linesUsed} <span className="kpi-unit">/ {report.lineCount} lines</span>
          </div>
          <div className="kpi-note">{schedule.summary.slotCount} scheduled slots</div>
        </div>
      </div>

      <div className="kpi-meta">
        <span>
          CO in working time: <strong>{report.changeoverMinutesInWorkingTime} min</strong>
        </span>
        <span>
          CO in breaks/gaps: <strong>{report.changeoverMinutesInBreaksOrGaps} min</strong>
        </span>
        <span>
          Max simultaneous CO: <strong>{report.maxSimultaneousChangeovers}</strong>
        </span>
        <span>
          Solved in <strong>{report.solveSeconds}s</strong> ({report.capacityMode}
          {report.solverStatusStage2 ? `, stage 2 ${report.solverStatusStage2}` : ""})
        </span>
      </div>
    </section>
  );
}
