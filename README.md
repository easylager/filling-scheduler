# Filling line scheduler

This scheduler places one week of campaigns on parallel filling lines. On the sample, 20 products and 13 lines, the search returns 210 minutes of changeover and a proved lower bound of 210. No product is split across lines, and no line returns to a product it already ran. The solve takes about 0.4 seconds.

![Gantt of the sample from Monday 17 August 08:30 to Tuesday 18 August 09:31, Asia/Bangkok](docs/img/gantt.png)

## Run

```bash
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080), click Load sample or drop a JSON file.

```bash
cd backend
uv sync --frozen --extra dev
uv run uvicorn filling.api.app:app --app-dir src --port 8000 --no-access-log
```

```bash
cd frontend
npm ci
npm run dev
```

The dev server is at http://localhost:5173.

```bash
cd backend && uv run pytest -m "not slow"
cd frontend && npm test
```

## The problem

The input is a horizon, demand in units, the lines that may run each product and their rates, the shifts and breaks, and a matrix of changeover minutes. The output is slots on each line in the file's time zone, and a slot is a campaign or a changeover.

Changeover minutes come first, then fewer lines per product, then an unfragmented run. A line may visit a product only once, so it cannot leave that product and come back. One extra changeover minute outweighs every split. If two plans still tie, the search prefers the smaller busiest line, and that choice may not add a changeover minute. The assignment does not ask for balance. I added it only to break ties.

## Why 210 is optimal

The sample has to make 20 products, and only 13 lines exist. The first campaign on a line has no changeover, and every campaign after that does. A plan with no splits therefore needs at least 20 minus 13 changeovers, which is 7. Splitting a product adds campaigns, so it cannot get under 7 either. Every switch in the sample matrix is 30 or 60 minutes, so 7 changeovers cost at least 210 minutes. CP-SAT found 7 changeovers and 210 minutes, and the bound it proved is 210.

## Approach

CP-SAT chooses the line and the order of campaigns. It does not place them on the clock. Placement starts each campaign as soon as the line is free, keeps production inside working time, and may run a changeover across a break or the gap between two shifts. It will not cross a closed day.

If the search finds no plan, a greedy heuristic assigns campaigns by the minutes still free on each line. On this sample that plan costs 300 changeover minutes and reports no lower bound, so the gap is null. The validator reads the finished slots without the solver's variables. A plan that fails that check is not returned.

CP-SAT is tried with a ladder of capacity models until one plan packs onto the calendar. The first treats changeovers as working time. The second lets changeovers use breaks and gaps, and only it can prove a week impossible. The last two hold back 1% and then 3% of working time for when the packer has to step around a break. The 30 minute campaign floor is dropped only after the second model proves the week impossible with it.

A campaign is cut at every break and shift end, so the 20 campaigns on the sample appear as 46 production slots. With 7 changeovers that gives the 53 in schedule.json.

```mermaid
flowchart LR
  validate[Input validation] --> search[CP-SAT assignment and sequencing]
  search -->|plan found| place[Calendar placement]
  search -->|no plan| heuristic[Heuristic]
  heuristic --> place
  place --> check[Independent validator]
  check --> response[Response]
```

## Assumptions

| Assumption | Why |
| --- | --- |
| No changeover before the first campaign | A changeover is a switch from one product to another. The file does not name a product already on the line. |
| Sunday stays closed | The sample works Monday through Saturday. A gap longer than one day is not a window where a changeover may run. |
| A campaign covers at least 30 minutes | A shorter piece is a legal split and a useless campaign. If that floor makes the week impossible, the search tries again with no floor. The minimum is per campaign, so a campaign can start just before a shift ends and carry on after the gap. |
| A changeover enters a break only when production already ends there | Placement starts the changeover the minute the previous campaign ends. It does not idle the line to catch a later break. |
| Scheduling runs forward from the start of the horizon | The input has no due dates. Each line starts at its first working minute. |
| A product is never revisited on a line | The model forbids it outright. It is a constraint, not a penalty. |
| Input is strict | precisionMinutes must be 1 and unknown fields are rejected with 422. |
| Quantities are whole units | A campaign takes the minutes needed for its units, rounded up. A slot produces the units for its minutes, rounded down. |
| An infeasible week is refused, not approximated | The response is 422 with a code and a sentence for the planner. No partial plan is returned. |

The team confirmed these choices: a week is planned on its own, a changeover may start at once or wait for a break, and using all 13 lines is fine.

## Trade-offs and limits

The search uses one worker and seed 1, so one OR-Tools build repeats the same assignment on one platform. On Linux x86 and macOS arm64 the solver can choose different optimal assignments with the same numbers. 60 products on 20 lines took 4.74 seconds, 80 on 25 took 4.96 seconds, and 100 on 30 took 6.56 seconds. Each of those runs proved the changeover total. Status was OPTIMAL, the balance pass stopped at FEASIBLE, and the gap was zero.

Cancel interrupts the HTTP request, but the solve on the server keeps running until the 30 second limit. In production I would stop the solver with `StopSearch` when the client cancels. That call is not wired up, because the search sits in a worker thread and the browser abort never reaches it.

- The capacity model lets changeovers sit in breaks; the packer never waits for one. A very tight calendar can therefore return `no_plan` even though the model found a plan.
- The 1% and 3% margins are hand-picked. No generated week needed them.

## Decisions

| Chosen | Rejected, and why |
| --- | --- |
| CP-SAT. It is exact and it proves the bound. | A greedy heuristic as the main solver. On the sample it costs 300 minutes against a proved 210. It stays as the fallback and the baseline. |
| CP-SAT over exact enumeration. | Brute force and a dynamic program with Held-Karp. See "Why not alternatives". CP-SAT covers splits and the campaign minimum in one model and proves the bound in under a second. |
| A two-stage solve. Changeovers and splits come first, then balance under those caps. | One weighted objective. Weights let the goals trade against each other. |
| The model excludes A-B-A with AddCircuit. | Catching A-B-A only in validation. |
| An independent validator on every response, and on POST /api/validate. | Trusting the solver output. |
| Time is stored as UTC minutes. The output is rendered in the input time zone. | Local times inside the solver. A daylight-saving change would stretch or shrink a shift. |
| An in-memory LRU cache for identical inputs. On one platform the solve is deterministic, so a cached plan is the plan a new solve would return. | Redis. There is one process, and nothing to share. |
| At most MAX_CONCURRENT_SOLVES solves at once, 2 by default. Further requests get 503 with Retry-After. The CP-SAT search itself releases the GIL, so the searches run on separate cores while model building and packing stay in Python. | Unbounded threads, where every request slows down with the others. A task queue such as Celery, which is more than a solve of a few seconds needs. |
| A request-response API. The input is the body. | A database, a job queue, and polling. There is no state to keep between requests. |
| A hand-drawn Gantt in CSS. | A chart library. It would add weight for a dozen bars. |
| One plain log line per solve. | Request ids and JSON logs. Those are useful when many services share a log collector. |

## Why not alternatives

- MIP or ILP. It is exact too, but the order on a line needs MTZ or big-M constraints against subtours. CP-SAT states the same rule directly with AddCircuit.
- Metaheuristics: genetic algorithms, simulated annealing, tabu search, VNS, OR-Tools Routing. They find good plans but give no lower bound, so they cannot show that 210 is the minimum.
- Brute force. The sample has about 1.2 * 10^11 line assignments before any order on a line, which is out of reach.
- A dynamic program with Held-Karp. On one line it matches brute force. On the whole sample it also reached 210, but in about 160 seconds and only without splits. CP-SAT proves 210 in about 0.4 seconds.
- The greedy heuristic. It costs 300 minutes against 210, so it runs only as the fallback when the search finds nothing.

## How it is verified

The backend suite is 73 tests, 3 of them marked slow. The frontend suite is 10 tests. The golden test solves the sample and checks 210 minutes, a lower bound of 210, zero splits, zero fragmentation, and a validator with no errors. One property test draws 12 small weeks. Each must validate, or the solver must say why it cannot.

The stress set has 26 weeks. Nineteen finish with status OPTIMAL and a zero gap. The slowest of those took 1.92 seconds. Four are refused. The three large weeks above are accepted when the gap is zero and the validator is clean.

## How I worked

I wrote the code in Cursor with AI models doing the implementation. For each part I set the task, the constraints, and the acceptance criteria: a validator-clean plan, the proved 210 minutes on the sample, and every stress week either solved or refused with a clear reason. A local spec, kept out of Git, held that task, the constraints, and the criteria, and every agent session started from it, so separate sessions worked against the same requirements. I reviewed each generated change before it went in, ran the tests and the validator after it, and corrected the model when a run broke a rule or a number did not match.

### Agent stack

| Agent | Role |
|---|---|
| Cursor | Editor and agent harness for all code changes |
| Grok 4.7, medium | Core implementation: solver, calendar placement, validator |
| Composer 2.5, Grok 4.7 low | Smaller changes and follow-up fixes |
| Gemini 4 Neon | UI design and architecture review |
| Grok Bot | Test runs, checks of the results, and a critical review of the local spec |

## Frontend

React and Vite with TypeScript. Nginx serves the build and proxies /api to the backend. The API types in src/api/types.ts are generated from the backend OpenAPI schema with `npm run gen:api`, so the page and the API cannot drift apart unnoticed. The Gantt has Day, Active span, and Full week views, and times are shown in the file's time zone.

## If this went to production

- Due dates, so a campaign can wait when the order does not need the first free minute.
- A cost for opening a line, when an idle line should stay shut.
- Re-plan mid-week from the campaigns that have already started.

## API

`POST /api/schedule` takes the assignment file and returns `schedule` and `report`. `POST /api/validate` takes that file plus a schedule and returns `ok`, `errors`, and `metrics`. It checks the slots and does not search. Errors return `error` (a sentence for the planner), `code` (`invalid_input`, `over_capacity`, `no_plan`, `busy`, or `internal`), and for some codes `details` with a field path and message. The sample file is `examples/filling_only_20_product_assignment_input.json`. The generated schedule for the sample is [`schedule.json`](schedule.json), in the format the assignment asks for. Docker may return another optimal plan with the same 210 changeover minutes, 0 splits, and 0 fragmentation. The slot count and the placement of changeovers can differ, and the validator accepts both. Below is the first slot on L1, and the proof fields from that call.

```json
{
  "schedule": {
    "scheduleId": "s-07fb124e4fe4",
    "timeZone": "Asia/Bangkok",
    "lines": [
      {
        "line": "L1",
        "slots": [
          {
            "type": "production",
            "product": "B",
            "quantityUnits": 38400,
            "start": "2026-08-17T08:30:00+07:00",
            "end": "2026-08-17T12:30:00+07:00"
          }
        ]
      }
    ]
  },
  "report": {
    "solverStatus": "OPTIMAL",
    "solverStatusStage2": "OPTIMAL",
    "changeoverMinutes": 210,
    "changeoverLowerBound": 210,
    "changeoverGap": 0.0,
    "productsSplitAcrossMultipleLines": 0,
    "fragmentation": 0,
    "busiestLineHours": 19.52,
    "planEnd": "2026-08-18T09:31:00+07:00",
    "solveSeconds": 0.37,
    "validation": { "ok": true, "errors": [] }
  }
}
```

Decision records are in [docs/adr](docs/adr/).
