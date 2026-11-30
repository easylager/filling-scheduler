# Time in UTC minutes

## Context

A horizon can contain a daylight-saving change. If I stored local clock times, one offset would stick to later shifts and make them an hour too long or too short.

## Decision

I store each instant as whole minutes from the horizon start, computed in UTC. Each output timestamp uses the zone's offset at that instant, so the rendered clock moves with the zone while the stored length stays the elapsed minutes.

## Consequences

On c4_edge_berlin_dst the slots carry both +02:00 and +01:00, and the plan ends at 2026-10-26T02:13:00+01:00. The working piece that contains the fallback runs from 2026-10-25T01:30:00+02:00 to 2026-10-25T07:00:00+01:00 and lasts 390 minutes, the usual 330 plus the repeated hour. Pieces that miss the change stay 240 or 330 minutes long, which I counted from the working pieces, not from the local clock labels.
