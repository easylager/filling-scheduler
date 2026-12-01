# Request, cache, and one log line

## Context

A plan does not have to outlive the process. On this run the sample returned in under a second, and the pipeline stops a search at 30 seconds.

## Decision

The API takes the input in the body and returns one response, with schedule as the assignment document and report carrying the solver status, the lower bound, and the hours on each line. I add a database when plans must be saved and compared, and a queue when solves regularly pass 30 seconds. An in-memory LRU cache holds 32 plans because the solve is deterministic on one platform, at most MAX_CONCURRENT_SOLVES solves run at once with a default of 2 and 503 after that, the CP-SAT search itself releases the GIL, so the searches run on separate cores while model building and packing stay in Python, and uvicorn is started with --no-access-log so each solve writes the only request line.

## Consequences

A second upload of the same file does not search again. A third solve, while two are already running, gets 503 instead of slowing the other two.
