# Heuristic only as a fallback

## Context

CP-SAT is the search that proves the changeover bound. A week still needs an assignment when that search returns nothing that packs onto the calendar, and I keep the greedy plan as the baseline the search has to beat.

## Decision

The heuristic runs when the time budget is exhausted, when stage 1 returned no solution, and when the CP-SAT plans did not fit the calendar. Products with fewer eligible lines go first, and each extra campaign reserves the worst incoming changeover.

## Consequences

On the sample the heuristic costs 300 changeover minutes against the proved 210. The gap between those two numbers is why the heuristic stays the fallback and the baseline, not the solver I trust for the bound.
