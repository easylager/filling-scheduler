# Heuristic as the baseline

## Context

I need an assignment that respects how many minutes each line still has free. There is no search here that proves a lower bound, so this plan is the baseline I can pack.

## Decision

Products with fewer eligible lines go first. Each extra campaign reserves the worst incoming changeover, so the assignment stays inside the minutes the line still has free. If that reservation leaves no room for the remaining demand, the heuristic refuses the week.

## Consequences

This plan does not report a lower bound, and it does not claim the changeover total is minimal. It is the assignment itself. A week it refuses is a week I have not placed, not a week I have proved impossible.
