# Calendar placement

## Context

CP-SAT decides the line, the order, and the quantities. The file has no due dates and no cost for opening a line, so placement is a separate step that starts at the horizon.

## Decision

The packer starts each campaign when the line is free, keeps production inside working time, and allows a changeover to cross a break or the gap between two shifts, but not a closed day. It never idles a line to catch a later break. A campaign covers at least 30 minutes of the line rate, which is the cheapest changeover on the sample, and the search drops that floor when the week is otherwise impossible and says so in the report.

## Consequences

On the sample the plan runs from Monday 17 August 08:30 to Tuesday 18 August 09:31, Asia/Bangkok. All 210 changeover minutes are placed in allowed windows: working time, a lunch break, or a shift gap. How many of them land in a break depends on which optimal plan the solver returns, and that can differ between platforms with the same totals.
