# Request, cache, and one log line

## Context

A plan does not have to outlive the process. On this run the sample returned in under a second, and the pipeline stops a search at 30 seconds.

## Decision

The API takes the input in the body and returns one response. `schedule` is the assignment document. `report` carries the solver status, the lower bound, and the hours on each line.

An in-memory LRU cache holds 32 plans. The solve is deterministic on one platform, so a cached plan is the plan a new solve would return.

At most MAX_CONCURRENT_SOLVES solves run at once, 2 by default. Further requests get 503. The CP-SAT search itself releases the GIL, so the searches run on separate cores while model building and packing stay in Python.

Uvicorn is started with --no-access-log, so each solve writes the only request line.

I would add a database when plans must be saved and compared, and a queue when solves regularly pass 30 seconds.

## Consequences

A second upload of the same file does not search again. A third solve, while two are already running, gets 503 instead of slowing the other two.
