# Time in UTC minutes

## Context

A horizon can contain a daylight-saving change. If I stored local clock times, one offset would stick to later shifts and make them an hour too long or too short.

## Decision

I store each instant as whole minutes from the horizon start, computed in UTC. Each output timestamp uses the zone's offset at that instant, so the rendered clock moves with the zone while the stored length stays the elapsed minutes.

## Consequences

A week that crosses the clock change shows both offsets, because each timestamp takes the offset at that instant. A shift that misses the change keeps the same length on every day of the horizon. The shift that contains the repeated hour lasts sixty minutes longer, which is the real elapsed time.
