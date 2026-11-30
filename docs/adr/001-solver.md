# CP-SAT for line assignment

## Context

I have to assign 20 products to 13 lines and prove the changeover total. The first campaign on a line has no changeover, so the plan needs at least 7 changeovers, and every positive entry in the sample matrix is 30 or 60 minutes, so those 7 cost at least 210 minutes.

## Decision

I use CP-SAT, and AddCircuit on each line visits a product at most once and charges no changeover on the first campaign. Stage 1 minimizes changeover minutes at a weight of one more than the maximum possible split count, 65 on the sample, and stage 2 minimizes the busiest line under those caps. One worker and seed 1 repeat a result on one platform, and Linux x86 and macOS arm64 can still pick different optimal assignments with the same numbers.

## Consequences

On the sample the search returns 7 changeovers, 210 minutes, a lower bound of 210, and OPTIMAL on both stages. The bound is that counting argument, reached by the search rather than assumed after it.
