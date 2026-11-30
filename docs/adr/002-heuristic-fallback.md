# Heuristic only as a fallback

## Context

CP-SAT is the search that proves the changeover bound. A week still needs an assignment when that search returns nothing I can use, and I keep the greedy plan as the baseline the search has to beat.

## Decision

The heuristic runs when the search finds nothing. Products with fewer eligible lines go first, and each extra campaign reserves the worst incoming changeover. If that reservation leaves no room for the remaining demand, the heuristic refuses the week.

## Consequences

On the sample the heuristic costs 300 changeover minutes. The search proves 210. The gap between those two numbers is why the heuristic is the fallback and the baseline, not the solver I trust for the bound.
