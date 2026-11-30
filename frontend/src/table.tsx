import { useMemo, useState } from "react";
import type { Schedule, Slot } from "./api";
import { productColor } from "./colors";
import { formatSlotTime } from "./time";

export function SlotTable({ schedule }: { schedule: Schedule }) {
  const [selectedLine, setSelectedLine] = useState<string>("ALL");
  const [query, setQuery] = useState("");

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const out: { line: string; index: number; slot: Slot }[] = [];
    for (const block of schedule.lines) {
      if (selectedLine !== "ALL" && block.line !== selectedLine) continue;
      block.slots.forEach((slot, idx) => {
        if (needle) {
          const text =
            slot.type === "production"
              ? `${block.line} ${slot.product} production`
              : `${block.line} ${slot.fromProduct} ${slot.toProduct} changeover`;
          if (!text.toLowerCase().includes(needle)) return;
        }
        out.push({ line: block.line, index: idx + 1, slot });
      });
    }
    return out;
  }, [schedule, selectedLine, query]);

  return (
    <section className="card table-card" aria-label="Slot schedule details">
      <div className="table-header">
        <div>
          <h2>Slot details</h2>
          <p className="table-sub">
            Showing {rows.length} of {schedule.summary.slotCount} slots in {schedule.timeZone}
          </p>
        </div>
        <div className="table-filters">
          <select
            aria-label="Filter by line"
            value={selectedLine}
            onChange={(event) => setSelectedLine(event.target.value)}
          >
            <option value="ALL">All lines ({schedule.lines.length})</option>
            {schedule.lines.map((line) => (
              <option key={line.line} value={line.line}>
                {line.line} ({line.slots.length} slots)
              </option>
            ))}
          </select>
          <input
            type="search"
            placeholder="Filter product or type…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Filter slots"
          />
        </div>
      </div>

      {rows.length === 0 ? (
        <p className="empty">No matching slots.</p>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Line</th>
                <th>Type</th>
                <th>Start</th>
                <th>End</th>
                <th>Product / Switch</th>
                <th className="num">Quantity</th>
                <th className="num">Minutes</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ line, index, slot }) => (
                <Row key={`${line}-${index}`} line={line} slot={slot} zone={schedule.timeZone} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Row({ line, slot, zone }: { line: string; slot: Slot; zone: string }) {
  const minutes = Math.round((new Date(slot.end).getTime() - new Date(slot.start).getTime()) / 60000);
  if (slot.type === "production") {
    return (
      <tr>
        <td className="line-cell">{line}</td>
        <td>
          <span className="slot-tag slot-tag-prod">Production</span>
        </td>
        <td className="mono">{formatSlotTime(slot.start, zone)}</td>
        <td className="mono">{formatSlotTime(slot.end, zone)}</td>
        <td>
          <span className="prod-label">
            <i className="swatch swatch-dot" style={{ background: productColor(slot.product) }} />
            {slot.product}
          </span>
        </td>
        <td className="num">{slot.quantityUnits.toLocaleString("en-GB")}</td>
        <td className="num">{minutes}</td>
      </tr>
    );
  }
  return (
    <tr className="row-co">
      <td className="line-cell">{line}</td>
      <td>
        <span className="slot-tag slot-tag-co">Changeover</span>
      </td>
      <td className="mono">{formatSlotTime(slot.start, zone)}</td>
      <td className="mono">{formatSlotTime(slot.end, zone)}</td>
      <td>
        {slot.fromProduct} → {slot.toProduct}
      </td>
      <td className="num muted">—</td>
      <td className="num">{slot.durationMinutes}</td>
    </tr>
  );
}
