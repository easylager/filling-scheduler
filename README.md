# Filling line scheduler

This scheduler places one week of campaigns on parallel filling lines. On the sample, 20 products and 13 lines, the search returns **210 minutes** of changeover and a **proved lower bound of 210**. No product is split across lines, and no line returns to a product it already ran. The reported solve time is 0.37 seconds.

![Gantt of the sample from Monday 17 August 08:30 to Tuesday 18 August 09:31, Asia/Bangkok](docs/img/gantt.png)

## Run

```bash
docker compose up --build
```

Open [localhost](http://localhost:8080/), click Load sample or drop the JSON.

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

http://127.0.0.1:5173

```bash
cd backend && uv run pytest -m "not slow"
cd frontend && npm test
```

## The problem

The input is a horizon, demand in units, the lines that may run each product and their rates, the shifts and breaks, and a matrix of changeover minutes. The output is slots on each line in the file's time zone, and a slot is a campaign or a changeover. Changeover minutes come first, then fewer lines per product, then an unfragmented run. A line may visit a product only once, so it cannot leave that product and come back. One extra changeover minute outweighs every split. If two plans still tie, the search prefers the smaller busiest line, and that choice may not add a changeover minute.

## Why 210 is optimal

The sample has to make 20 products, and only 13 lines exist. The first campaign on a line has no changeover, and every campaign after that does. A plan with no splits therefore needs at least 20 minus 13 changeovers, which is 7. Splitting a product adds campaigns, so it cannot get under 7 either. Every switch in the sample matrix is 30 or 60 minutes, so 7 changeovers cost at least 210 minutes. CP-SAT found 7 changeovers and 210 minutes, and the bound it proved is 210.

## Approach

CP-SAT chooses the line and the order of campaigns. It does not place them on the clock. Placement starts each campaign as soon as the line is free, keeps production inside working time, and may run a changeover across a break or the gap between two shifts. It will not cross a closed day.

If the search finds no plan, a greedy heuristic assigns campaigns by the minutes still free on each line. On this sample that plan costs 300 changeover minutes and reports no lower bound, so the gap is null. The validator reads the finished slots without the solver's variables. A plan that fails that check is not returned.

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
| A campaign covers at least 30 minutes | A shorter piece is a legal split and a useless campaign. If that floor makes the week impossible, the search tries again with no floor. |
| A changeover enters a break only when production already ends there | Placement starts the changeover the minute the previous campaign ends. It does not idle the line to catch a later break. |
| Scheduling runs forward from the start of the horizon | The input has no due dates. Each line starts at its first working minute. |

## Trade-offs and limits

I left out a database, a queue, and a chart library. The reported solve time is 0.37 seconds, under the 30 second limit, and a plan does not have to outlive the process. The page draws the Gantt, because the bars have to follow shifts, breaks, and closed days.

The search uses one worker and seed 1, so two solves on this machine produced the same schedule. The same seed on Linux and on macOS can still pick different assignments that share those numbers. 60 products on 20 lines took 4.74 seconds, 80 on 25 took 4.96 seconds, and 100 on 30 took 6.56 seconds. Each of those runs proved the changeover total, status OPTIMAL, and stopped the balance pass at FEASIBLE, with a zero gap.

Cancel interrupts the HTTP request, but the solve on the server keeps running until the 30 second limit. In production I would stop the solver with `StopSearch` when the client cancels. That call is not wired up, because the search sits in a worker thread and the browser abort never reaches it.

## How it is verified

The backend suite is 68 tests, 3 of them marked slow. The frontend suite is 10 tests. The golden test solves the sample and checks 210 minutes, a lower bound of 210, zero splits, zero fragmentation, and a validator with no errors. One property test draws 12 small weeks. Each must validate, or the solver must say why it cannot.

The stress set has 26 weeks. Nineteen finish with status OPTIMAL and a zero gap. The slowest of those took 1.92 seconds. Four are refused. The three large weeks above are accepted as OPTIMAL or FEASIBLE when the gap is 0 and the validator is clean. The pipeline runs that validator before it returns a plan. `POST /api/validate` runs the same check and does not search.

## How I worked

I defined the model, the objectives, the assumptions, and the checks. An AI coding agent wrote the code. I verified each step with the tests and with the validator.

## If this went to production

- Due dates, so a campaign can wait when the order does not need the first free minute.
- Cancel the solve on the server, not only in the browser.
- A cost for opening a line, when an idle line should stay shut.
- Re-plan mid-week from the campaigns that have already started.

## API

`POST /api/schedule` takes the assignment file and returns `schedule` and `report`. `POST /api/validate` takes that file plus a schedule and returns `ok`, `errors`, and `metrics`. The sample file is `examples/filling_only_20_product_assignment_input.json`. The response has 13 lines and 53 slots. Below is the first slot on L1, and the proof fields from that call.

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

`POST /api/validate` on that schedule returned `{"ok": true, "errors": []}`.

Decision records are in [docs/adr](docs/adr/).
