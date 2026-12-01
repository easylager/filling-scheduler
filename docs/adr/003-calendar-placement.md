# Calendar placement

## Context

CP-SAT decides the line, the order, and the quantities. The file has no due dates and no cost for opening a line, so placement is a separate step that starts at the horizon.

## Decision

The packer starts each campaign when the line is free, keeps production inside working time, and allows a changeover to cross a break or the gap between two shifts, but not a closed day. It never idles a line to catch a later break. A campaign covers at least 30 minutes of the line rate, which is the cheapest changeover on the sample, and the search drops that floor when the week is otherwise impossible and says so in the report.

## Consequences

On the sample the plan runs from Monday 17 August 08:30 to Tuesday 18 August 09:31, Asia/Bangkok. Of the 210 changeover minutes, 202 sit in working time and 8 sit in a break or a shift gap, so the plan does not spend idle time in order to hide changeovers in a break. The 202/8 split is from macOS arm64. Linux x86 returns another optimal plan with the same 210 changeover minutes, 0 splits, and 53 slots, with 188 of those minutes in working time and 22 in a break or a shift gap.
