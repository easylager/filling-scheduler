# Heuristic only as a fallback

## Context

A week still needs an assignment when CP-SAT returns nothing that packs onto the calendar. I keep the greedy plan as a baseline the search has to beat.

## Decision

The heuristic runs when the time budget is exhausted, when stage 1 returned no solution, and when the CP-SAT plans did not fit the calendar. Products with fewer eligible lines go first, and each extra campaign reserves the worst incoming changeover.

## Consequences

On the sample it costs 300 minutes against the proved 210. On c5_large_100x30 it costs 2220 against a proved 2100. It refuses c2_highload_5_93 at 473440 units of P and c2_highload_6_95 at 470592 units of F, while CP-SAT solves those weeks at 270 and 180 minutes with a zero gap.
