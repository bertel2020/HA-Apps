# API reference

*[Deutsche Version](../api-reference.md)*

Two audiences, two reachabilities (see [security.md](security.md)):

- **Public, port `8127`** (only for the Zeitarchiv integration, all with token):
  - Writing and status: `/api/write`, `/api/health`, `/api/notices`
  - Selection assistant: `/api/catalog`, `/api/selection/jobs`, `/api/selection/ack`
  - Lovelace card: `/api/card/*` (each route released individually)
  - Energy for other integrations: `/api/energy/months`, `/api/energy`
  - Export for scripts and Grafana: `/api/v1/export/entities`, `/api/v1/export/query`, `/api/v1/export/readings`, `/api/v1/export/report` (read token only)
  - AI access: `/api/ai/*` (additionally behind the "AI access" switch)

  The integration token allows both reading and writing. For your own
  scripts there is also a read token (see below).
- **Ingress only, port `8099`**: everything else, including `/api/query`,
  `/api/query-multi` and `/api/query-table` — these are NOT a public API but
  are called by the browser JS of the same Ingress session. No SemVer stability
  promise; they can change between versions.

All endpoints are in `app/api_routes.py`; see there for the implementation.

## Read token for scripts

Under **Settings → Connection → API access (read-only)** you can create a second token (`app/read_access.py`). It starts
with `zr_`, can be shown and copied like the API token and is checked against a SHA-256 hash.

- It works only for `/api/health` and `/api/v1/export/*`, and only while "Allow read access" is on.
- On every other route of port `8127`, including `/api/energy` and `/api/energy/months`: `403` with `{"detail": {"code": "read_only_token", "message": …}}`.
- With read access switched off: `401`, as with a wrong token.
- The export returns only shared entities (a separate selection, independent of AI access).
- The energy routes belong to the integration: their answer is shaped for other integrations such as the Home Energy
  Center and may change with the integration. The export is meant for scripts.
- Requests and rejections since start are shown in the same settings section.

```bash
curl http://homeassistant.local:8127/api/health -H "Authorization: Bearer zr_…"
```

## `POST /api/write`

Authentication: `Authorization: Bearer <token>` (see
[security.md](security.md)).

```json
{
  "events": [
    {
      "event_id": "optional-stable-id",
      "entity_id": "sensor.aussentemperatur",
      "domain": "sensor",
      "ts": 1755000000,
      "value": 21.4,
      "state_class": "measurement",
      "unit": "°C",
      "friendly_name": "Außentemperatur"
    }
  ]
}
```

| Field | Required | Note |
| --- | --- | --- |
| `event_id` | no | 1–80 characters, `[A-Za-z0-9_-]+`. If missing, it is derived deterministically from the other fields (see [ingestion.md](ingestion.md)) |
| `entity_id` | yes | Home Assistant format, 3–240 characters, `^[a-z][a-z0-9_]*\.[a-z0-9_]+$` |
| `domain` | yes | Home Assistant domain (`sensor`, `binary_sensor`, …) |
| `ts` | yes | Unix timestamp (seconds, float) |
| `value` | yes | Numeric. Switches are transmitted as `0.0`/`1.0` |
| `state_class` | no | Among other things, `total_increasing` controls the counter semantics |
| `unit`, `friendly_name` | no | Display only, feed into no calculation |
| `outages` | no | `true` if the sender reports outages of this entity (see below) |

**Outage of a measurement:** `"state": "unavailable"` (or `"unknown"`) instead of `value` records that the value no longer applied
from `ts` on. No raw value is stored; the next received value ends the outage. Outages under 60 seconds are discarded, and the
response counts the message as `skipped`. The app offers this with the capability `outages` in `/api/health`.

**Older timestamps:** If you send values afterwards with a time in the past, first set the entity's **value change
filter** to “Off”. While it is active, the app stores the last value again with the current time once the configured sign
of life (default six hours) has elapsed. A value sent later with an older timestamp then sits before that old reading;
for counters this looks like a decrease, and the consumption ends up in the wrong period. For counters read by hand,
use the **recording type** “Read manually” instead: it backdates readings itself and does not need `/api/write`.

At most `MAX_WRITE_EVENTS` (1,000) events per batch (`app/limits.py`).

**Response:** counters per result category, aggregated over the batch:

```json
{"written": 8, "skipped": 0, "filtered": 1, "duplicate": 0, "recovered": 0}
```

Categories and their meaning: [ingestion.md](ingestion.md).

## `GET /api/health`

Authenticated like `/api/write`. Response: `{"status": "ok", "version":
"<current app version>", "demo_mode": bool}` (e.g. `"0.60.0"`) — `version` is
read at runtime from the installed app, not hard-coded. Used by the integration
for the reauth flow (wrong token → 401).

`demo_mode` is deliberately included here — unlike the other fields — **also in
the 401 case** in the body (`detail` becomes `{"message": "...", "demo_mode":
bool}` instead of a plain string): the only endpoint an integration can still
reach with a token that has just been rejected, and thus the only place where
it can distinguish before a reauth whether the rejection is due to a real token
problem or to the instance currently running in demo mode (see
`custom_components/zeitarchiv/queue_writer.py::_probe_demo_mode()` there).

All three public endpoints additionally accept the optional header
`X-Zeitarchiv-Integration-Version` — the integration uses it to send along its
own version (`app/ha_integration.py`). Purely informational: the app shows it
in Settings → Connection and reports via notice when the integration is
outdated or a newer version would be available. No influence on auth or write
path; if it is missing, nothing changes.

**No enforced version dependency between app and integration, in either
direction.** `MIN_SUPPORTED_INTEGRATION_VERSION` (`app/ha_integration.py`) is a
purely informational minimum for the notice mentioned above, not a gate — auth
decides exclusively via the bearer token. Conversely, the integration reads the
`version` field from `/api/health` nowhere. `scripts/sync_versions.py` checks
the integration version (`manifest.json`) only for valid SemVer but does not
align it with the app version (see [operations.md](operations.md)). Every new
field on this page (`demo_mode` here and in `/api/notices` below,
`latest_backup`) is therefore deliberately coded so that an older integration
against a newer app (missing field → defined default/`None`) and a newer
integration against an older app (missing field → fallback to previous
behavior) work equally well, without either side having to know the other's
version.

## `GET /api/notices`

Authenticated like `/api/write`. Response: `{"notices": [...], "latest_backup":
{...} | null, "demo_mode": bool}`.

`notices` is the same filtered (mute-cleaned) notice list as in the bell icon of
the Zeitarchiv UI (see `notices.py`, `collect_notices()`). Each notice: `id`,
`severity` (`info`/`warn`/`error`), `title`, `detail`, `meta`, `link`,
`mutable`.

`latest_backup` describes the last **successful** backup — `filename`,
`size_bytes`, `finished_at` (Unix timestamp) — or `null` if none has succeeded
yet (see `notices.latest_backup_info()`,
`Index.get_last_successful_backup_job()`). Deliberately only the last
successful run, not the last run at all: a failed or still running job has no
real, copyable file. If an external target is set up it additionally contains
`external` (`status`: `ok`, `failed` or `running`; `target`; `finished_at`) —
purely additive, older integrations ignore the field.

`demo_mode` mirrors the add-on option of the same name (see [User guide → Demo
mode](user-guide.md#demo-mode)) — `true` as long as this app instance runs with
synthetic showcase/test data instead of the real archive data. If the field is
missing (older app version before 0.91.0), consumers assume `false`.

Basis for the HA integration: it polls this endpoint (60 s) and turns `notices`
into Home Assistant Repairs (critical cases) as well as `binary_sensor` entities
(automatable persistent states) on the Zeitarchiv device, `latest_backup` into
the sensor entity "Latest backup" — basis for an automation blueprint that
triggers an offsite target for the backup file (Zeitarchiv itself does not
speak S3/WebDAV/SMB) — and `demo_mode` into the sensor entity "Operating mode".

## `GET /api/query` (Ingress-internal)

Single entity, for the entity's own chart page.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `entity_id` | — | Required |
| `range` | `day` | `hour`\|`day`\|`week`\|`month`\|`year`\|`decade` |
| `offset` | `0` | `0` = current period, `-1` = previous, never positive |
| `continuous` | `false` | `true` = rolling window (e.g. "last 24 h" instead of "today calendar day") |
| `compare` | `false` | Additionally `compare_points` for previous period/previous year |
| `compare_mode` | `previous` | `previous`\|`year` — `year` remains valid for every period; the interface does not offer it for `year`/`decade` (duplicate or overlapping there) |
| `raw` | `false` | Raw values instead of bucket aggregation (`query_raw_series`, limited to `MAX_RAW_QUERY_POINTS`) |
| `chart_type` | `null` | `line`\|`bar`, overrides the automatic choice |

**Response** (core fields): `points` (`[{ts, value, min, max}]` — `min`/`max`
only for aggregated buckets, from the bucket's actual raw values, see
[data-model.md](data-model.md)), `window_start`/`window_end`,
`period_end`, `is_current`, `aggregation_type`, `chart_type`.

## `GET /api/query-multi` (Ingress-internal)

Like `/api/query`, but `entity_ids` (comma-separated, max.
`MAX_MULTI_QUERY_ENTITIES` = 25) instead of `entity_id`, additionally
`year_over_year` (bool). Used by multi-entity charts. Response:
`{series: [...], window_start, window_end, period_end,
is_current}`, one entry in `series` per entity with `friendly_name`, `unit`,
`decimals`, `display_mode`, `aggregation_type`, `chart_type`, `points`.

With `raw=true`, all entities of a query together read at most
`MAX_RAW_REQUEST_ROWS` = 1,000,000 raw rows, those with the fewest values
first. Whatever no longer fits, or exceeds the limit per entity (100,000),
comes with empty `points` and `limit_exceeded: true`; the rest is complete.
413 is returned only if no entity fits.

A chart has up to 50 entities (`MAX_CHART_ENTITIES`). The chart page and tile
(`series-loader.js`) and the card (`card_routes.load_blocks()`) load it in
blocks of 10, with at most two requests at a time in the browser.
`/api/card/chart` lists missing entities in `data.failed` and `data.limited`.

**Free raw-value window** (zoom on the chart page): `from_ts` and `to_ts` (Unix seconds, end excluded) return the raw values of
exactly that window, together with `raw=true`. With `bucket` see “Fixed grouping”.

- The window is at least 1 second and at most `MAX_RAW_WINDOW_SECONDS` (8 days) long. Violations give `400`: only one of the two
  values, not finite, without `raw` and without `bucket`, together with `compare`, `heatmap` or `columns`.
- `range`, `offset`, `continuous`, `previous_years`, `kinds` and `metrics` have no effect then. The end is capped at "now"
  (`window_end`), `period_end` is the requested end. If the first value lies after the start, a hold point (`held: true`) precedes it.
- Additional fields per series: `raw_count` (raw values returned, without the hold point), `thinned`, `limit_exceeded`,
  `window_start`, `window_end`.
- With `px` (chart width in pixels, 50 to 4000) the raw values are thinned to that width: the first, last, lowest and highest
  value per pixel, so only real raw values (`thinned: true`). Instead of `413` above `MAX_RAW_QUERY_POINTS` values, the server
  scans up to `MAX_RAW_SCAN_ROWS` (1 million) rows per entity; above that only this series is empty (`limit_exceeded: true`).
  States are never thinned. Without `px` the limit with `413` applies unchanged.

**Fixed grouping** (charts with panels): `bucket` = `60`, `300`, `900`, `3600`, `86400` (seconds) or `raw` replaces the sections the
period would otherwise determine.

- Per section: measurements as mean, counters as increase with their counter rule, switches as on-time. Hour and day follow the
  calendar of the app (days of 23 or 25 hours).
- `raw`: lines of measurements ungrouped, everything else in minutes; at most 8 days.
- At most `MAX_BUCKET_POINTS` = 50,000 sections per series and `MAX_CHART_BUCKET_POINTS` = 500,000 per query, otherwise `400`. Also
  `400`: an unknown step, or together with `raw=true`, `compare`, `heatmap` or `columns`.
- With `from_ts` and `to_ts` (bars while zooming) the window grows outwards to whole sections; `kinds` and `metrics` still apply.
- `partial: true` on a point: the section is incomplete because it is still running or reaches beyond the start of the period. The value
  covers only the part within the window.

Here `compare_mode` additionally accepts `longterm` (“Long-term” in the
chart editor), together with `previous_years` (default `1`, `0` = all
previous years, negative → `400`). It only applies with `compare=true`,
`range=year`, not `continuous`, without `raw` and with exactly one entity;
otherwise there is no comparison. Instead of `compare_points`, the entry then
carries `years`: `[{year, points, cut_points}]`, most recent previous year
first, years without any value are left out. `cut_points` is only set in the
current year (`offset=0`) and holds each previous year up to the same day,
otherwise `null`.

`metrics` (optional, `entity_id:count,entity_id:both`): what a switch shows.
`duration` (default, `entity_id:duration` for the explicit form) is the
on-time in seconds. `count` replaces the series by the number of switch-ons
as an ordinary counter series (unit “switch-ons”, `source_type: "switch"`),
`both` keeps the duration series and adds the count as a line series
`<entity_id>#count` (`base_entity_id` points to the entity). Without an entry,
the display mode of the entity decides (`count`, `both`; `onoff` and `time`
mean duration). Other values → `400`. In the points of a switch, `count` holds
the number of switch-ons (0→1) in the bucket; `null` means “not recorded”
(rollup from before the count existed), never 0.

`at` (`YYYY-MM-DD`, optional): reference date of a dashboard's period
navigation. Calendar ranges move to the period that contains this day (on top
of `offset`, complete, not cut at that day), rolling ones end at the end of
the day. Today or later changes nothing, any other format → `400`. The same
field exists for `/api/query-table` (in the body, for all columns; table
columns are always calendar-based) and `/api/entity-stats` (where `last` is
then the state at the end of the window).

## `POST /api/query-table` (Ingress-internal)

Loads all periods of a comparison table in one shared request (at most 25
entities and 100 columns). Example:

```json
{
  "entity_ids": ["sensor.ertrag", "sensor.verbrauch"],
  "columns": [
    {"range_key": "day", "offset": 0, "year_over_year": false},
    {"range_key": "day", "offset": -1, "year_over_year": false, "same_elapsed": true}
  ]
}
```

The response contains, per column, the resolved time window and, per entity,
the metadata as well as `aggregates` with `auto`, `avg`, `min`, `max` and
`sum`; for switches additionally `count_last`, `count_avg`, `count_min`,
`count_max` and `count_sum` (switch-ons; all `null` for a period without a
recorded count, and `count_sum`/`count_avg` as soon as one part is unknown). Complete point series are not transmitted. A request-local read cache
reuses source files across all columns; groups and formula rows are then
computed by `table-compute.js` in the browser.

`same_elapsed` (bool, default `false`) trims, for a past column (offset < 0),
its time window to the same elapsed duration as a simultaneously queried column
of the same period type with offset 0 — the "same point in time" comparison
(e.g. "previous day until 2 pm" instead of the whole previous day, while the
current day is still running). `table-compute.js` sets the flag automatically,
`table_editor.html` needs no option of its own for it.

## `/api/ai/*` — read-only AI access (port `8127`)

Read-only tools for AI clients, offered by the integration as a Home Assistant
LLM API (MCP). All behind the API token; implemented in `app/ai_routes.py` and
`app/ai_tools.py`.

| Endpoint | Purpose |
|---|---|
| `GET /api/ai/config` | Switch, `config_rev`, offered tools with titles and descriptions, API prompt. Reachable while access is off. The `api_id` parameter remembers the LLM API's id for the setup help. |
| `POST /api/ai/search_entities` | Name → `entity_id`, overview of the archive |
| `POST /api/ai/get_summary` | One measure per entity for a period |
| `POST /api/ai/get_series` | Course inside a period (`metric` selectable) |
| `POST /api/ai/compare_periods` | Two periods compared (fair while a period is running) |
| `POST /api/ai/get_energy_overview` | Energy balance with costs; 409 without an energy dashboard |
| `POST /api/ai/get_meter_readings` | Meter readings at the end of a day (`date`, `entity_ids` optional; without them the list of the “Meter readings” page) |
| `POST /api/ai/get_notices` | Health of the archive |

The period is `period` (`hour` … `decade`) plus `date` (YYYY-MM-DD, any day in
the period). The measure follows the type: counter `total`, sensor
`avg`/`min`/`max` with `min_at`/`max_at`, switch `on_hours`/`on_share`.
Responses carry `as_of`, `coverage`, `marked` and `period_running`. Keys, error
codes and hints are fixed English.

Tools that are switched off (Settings → AI access) are missing from `/api/ai/config`; calling
them anyway gives `403` `tool_disabled`. The owner's notes are part of the config's
`api_prompt` and appear as `owner_notes` in the answer of `search_entities`. The header
`X-Zeitarchiv-Ai-User` (`admin` or `user`) says which kind of account the client is signed in
with in Home Assistant; it only feeds the usage display, nothing is blocked.

Rejected calls (`403`) are counted per day and shown in Settings → AI access; a call
only counts as usage when it ran a tool.

Errors: `{"error": code, "message": …}`. `401` wrong token, `403` `ai_disabled`
(switch off) or `tool_disabled` (tool switched off), `429` `busy`/`rate_limited` (at most 2 at a time, 60 per minute;
with `Retry-After`), `504` `timeout` (after 20 s). A response is limited to about
8,000 characters and says `truncated` if it was shortened. `/api/notices` carries
`ai_config_rev`; when it changes, the integration re-fetches `/api/ai/config`.
`/api/health` and `/api/notices` announce the capability `"ai"`.

## `/api/card/*` — Lovelace card (port `8127`)

Routes for the integration's card (`custom:zeitarchiv-card`); implemented in `app/card_routes.py`. Unlike the
Ingress-internal query routes they check the API token, because the port is reachable from outside. Each route has its
own exact `location =` in `nginx.conf`. The capabilities appear in `/api/health` (`cards`, `card_series`, `card_spark`, `card_table`,
`card_elements`).

| Endpoint | Purpose |
|---|---|
| `GET /api/card/items` | saved charts and tables for the choice |
| `GET /api/card/chart?id=`, `GET /api/card/table?id=` | one chart with data or one saved comparison table |
| `GET /api/card/entities`, `GET /api/card/series` | archived entities and data without a saved chart |
| `GET /api/card/spark` | short series for the trend line under a tile card |
| `GET /api/card/elements` | the dashboard elements set up in this app, with their options |
| `GET /api/card/element?key=` | one element with its figures |

`/api/card/element` takes the key (`energie.kennzahlen`, `wetter.matrix` …) and fixed words as options: `columns`,
`vorjahr`, `mode` (`bis_jetzt`/`komplett`), `at`, `role`, `years`, `group`, `metric`, `range`
(`day`/`week`/`month`/`year`), `offset` (0 to −60), `side`, `values`, `sparkline`, `limit` (1 to 20). An element ignores
what it does not know. The response carries `renderer`, `kind` (`table`, `chart`, `kpi`) and the figures from the same
functions as the dashboards (`app/card_elements.py`); drawing happens in the card. If the element is not set up, the
route answers `409` with the reason, `404` for an unknown key, `400` for invalid values.

## `GET /api/energy/months` — energy balance per month (port `8127`)

For other integrations that want to show years older than Home Assistant's long-term statistics
(`app/energy_routes.py`). Checks the API token (the read token gets `403`), capability `energy_months`. `year` picks the calendar year.

The response carries `first_day` (first day with data), `tz` (the time zone the months are cut in), `currency` and `months`: per month with data `month` (`2025-11`), in kWh `pv`,
`house`, `import`, `export`, `battery_in`, `battery_out`, and the amounts `import_cost`, `avoided_cost` and `feed_in`. They
are the figures of the energy dashboard. `null` means: not set up, or the price is missing for part of the month.

`409` if the energy dashboard is not set up, `429` if such a query is already running.

## `GET /api/energy` — energy counters per hour, day, month or year (port `8127`)

For other integrations that want to show single counters over older periods than Home Assistant's long-term statistics
reach, e.g. the wallbox (`app/energy_routes.py`, computed in `app/energy_series.py`). Checks the API token (the read token gets `403`), capability
`energy`. The balance (PV, import, export, house, prices) stays with `/api/energy/months`; this route returns single
entities, with or without a role in the energy dashboard. The energy dashboard does not have to be set up for it.

```
GET /api/energy?entity_id=sensor.wallbox&entity_id=sensor.grid&resolution=day&from=2025-03-01&to=2025-04-01&tz=Europe/Berlin
```

| Parameter | Meaning |
|---|---|
| `entity_id` | 1 to 16 entities, as a repeated parameter |
| `resolution` | `hour`, `day`, `month` or `year` |
| `from`, `to` | half-open interval `[from, to)`, format per resolution (see below) |
| `tz` | IANA time zone for days, months and years; without it the app's time zone |
| `gaps` | `1` (default) or `0`; with `0` the `gaps` field is left out per entity, everything else stays the same |

Bounds per resolution:

| `resolution` | `from`/`to` | Buckets |
|---|---|---|
| `hour` | UTC seconds on a full hour (`1740787200`) or a date `YYYY-MM-DD` (start of the day in `tz`) | UTC hours |
| `day` | `YYYY-MM-DD` | local days in `tz` (23 or 25 hours when the clocks change) |
| `month` | `YYYY-MM` | local months in `tz` |
| `year` | `YYYY` | local years in `tz` |

With `hour` the buckets are always UTC hours; in zones with a half-hour offset (e.g. `Asia/Kolkata`) midnight is not on
a UTC hour, so a date as bound gives `400` there. Years 1970 to 2200, at most 9,000 buckets per request and at most
20,000 values (buckets × entities), i.e. about one month in hours for 16 counters.

The increase is computed once per UTC hour (per UTC quarter hour in zones with a quarter- or half-hour offset); days,
months and years are sums of it. The hours of a day therefore always add up to the day, the days to the month. The
source is the hourly rollup level where it exists (energy dashboard roles, completed months) and was built with the
current counter rule, otherwise the raw values, complete and without values marked as deleted. Both paths use the same
rule (`app/storage/counter_rule.py`) and give the same hours.

The increase is the difference of the meter reading to the previous value; the first value of a counter counts 0
(starting reading). Drops depend on `state_class`:

- `total_increasing` as in Home Assistant's long-term statistics: if a value falls below 90 % of the previous one, a new
  cycle starts at 0 and the new value counts in full (100 → 0.8 gives 0.8). A smaller drop is not a reset and counts
  **negative** (100 → 99.5 → 100.2 gives −0.5 and +0.7). **Single hours (and rarely days) can therefore be
  negative**; if you only want to show increases, clip them yourself, as Home Assistant does in its energy view.
- `total` and counters without `state_class`: a drop counts 0, the starting reading after a jump back is lost.

Known differences to Home Assistant: for `total`, Home Assistant computes net values (drops count negative) and starts
a new cycle on a new `last_reset`; the archive does not know `last_reset` and stays with "a drop counts 0" here. Home
Assistant discards negative readings of `total_increasing` counters, the archive uses them. And Home Assistant only
sees the values its recorder has: the archive's value change filter (never coarser than 1 Wh for energy counters) can
shift single hours by fractions of a Wh.

```json
{"spec_version": 1, "tz": "Europe/Berlin", "unit": "kWh", "resolution": "day", "from": "2025-03-01", "to": "2025-04-01",
 "buckets": ["2025-03-01", "2025-03-02", …],
 "entities": {
   "sensor.wallbox": {"status": "ok", "source_unit": "Wh", "aggregation": "sum",
     "rule": "ha_total_increasing", "rollup_current": false,
     "first_ts": 1684015200.0, "last_ts": 1741600000.0, "ended": false,
     "values": [0.0, 12.4, …], "complete": [true, true, …],
     "covered_from": 1684015200.0, "complete_until": 1741600000.0,
     "gaps_known_since": 1735689600.0, "gaps": [[1740990000.0, 1741004400.0]]}}}
```

`buckets` gives the start of each bucket: UTC seconds for `hour`, otherwise the local date, month or year. `values` and
`complete` have the same length for each entity.

- `values`: kWh per bucket. `null` before the first value, after the last value of a counter that has ended, in the
  future and for a bucket that lies entirely in a known gap; `0.0` means: data present, no increase. With
  `total_increasing` a value can be negative (see above).
- `rule`: the entity's counter rule, `ha_total_increasing` (`total_increasing`, like Home Assistant) or `clip`
  (otherwise, a decrease counts 0); see above.
- `rollup_current`: `true` if at least one month of the answer came from the rollup's hourly tier built with this rule;
  `false` if everything was computed from the raw values (no hourly tier, running month, quarter-hour grid, or the
  rollup is still built with an older rule). The values are the same either way.
- `ended`: the entity is marked as historic or has not sent a value for seven days.
- `complete`: the bucket lies entirely in the known range (from `covered_from` to `complete_until`) and no known gap
  reaches across one of its bounds. A gap entirely inside the bucket does not change its sum (the increase lands at the
  value that ends it). The running bucket is never complete.
- `covered_from` = `first_ts`, the first stored value. `complete_until`: the last received value (also one dropped by
  the filter), at most now.
- `gaps`: receive pauses `[start, end]` (UTC seconds) longer than the entity's gap threshold, from `gaps_known_since`
  on. If the threshold is "Off" or nothing has been recorded yet, `gaps` is empty and `gaps_known_since` is `null`:
  nothing is known about gaps then. With `gaps=0` the field is left out; `values`, `complete`, `complete_until` and
  `gaps_known_since` still take the gaps into account.

Other `status` values come without values (`values: []`, `rule: null`, `rollup_current: false`), with `source_unit`
where known:

| `status` | Meaning |
|---|---|
| `unknown` | entity not in the archive or without any value yet |
| `not_energy_counter` | not a counter (measurement, power, switch, state) |
| `unit` | a counter, but not an energy unit (Wh, kWh, MWh), e.g. `m³` |

`400` for an invalid entity ID, resolution, time zone, bound, `gaps` or a request that is too large (checked after the
token), `409` if the energy dashboard service is missing, `429` if such a query is already running and has not finished
after waiting 5 seconds. An unknown entity gives
`200` with `status` `unknown`, not `404`.

### Who asks: `X-Zeitarchiv-Caller`

Other integrations call both energy routes through the client of the Zeitarchiv integration
(`entry.runtime_data.client.get_energy(...)` or `get_energy_months(...)`). With `caller="Name 1.0"` they name themselves;
the integration sends it as the header `X-Zeitarchiv-Caller` (letters, digits, spaces, `._/-`, at most 64 characters).
The app uses it to count per consumer under Settings → Connection → "Requests through the integration"
(`app/consumers.py`); without a name, a request counts by its kind. The header has no effect on the answer or on access.

## Export API for scripts and Grafana (port `8127`)

Read access to the archive (`app/export_api.py`, routes in `app/export_api_routes.py`), only with the
[read token](#read-token-for-scripts) and only for shared entities. Meant for scripts (`curl`, Python, Node-RED) and
Grafana (Infinity plugin). Formats `long` and `wide`, resolutions `raw`, `1min`, `5min`, `15min`, `1h`, `1d` and `1M`.

- Every response carries the header `X-Zeitarchiv-Api-Version: 1`.
- Times go in as Unix time (seconds; values from 10¹¹ on count as milliseconds, as Grafana sends them with
  `${__from}`/`${__to}`) and come back as `ts` (Unix time) and `time` (ISO 8601 **with offset**).
- Errors: `{"detail": {"code": "…", "message": "…"}}`. `message` is always English; scripts only evaluate `code`.

### `GET /api/v1/export/entities`

What the read token may see, sorted by `entity_id`:

```json
{"api_version": "1", "time_zone": "Europe/Berlin", "entities": [
  {"entity_id": "sensor.power", "name": "Power", "kind": "counter", "unit": "kWh",
   "default_agg": "delta", "aggs": ["delta"],
   "first_ts": 1793487600, "first": "2026-11-01T00:00:00+01:00",
   "last_ts": 1793595600, "last": "2026-11-02T06:00:00+01:00"}
]}
```

`kind`: `measurement`, `counter`, `switch`, `state`. `unit` is the stored unit of the entity; the export does not convert
(unlike `/api/energy`).

### `GET /api/v1/export/query`

| Parameter | Required | Values | Default |
|---|---|---|---|
| `entity_ids` | yes | comma-separated, at most 16 | – |
| `start`, `end` | yes | Unix time in s or ms, half-open `[start, end)` | – |
| `resolution` | no | `auto`, `raw`, `1min`, `5min`, `15min`, `1h`, `1d`, `1M` (calendar month) | `auto` |
| `agg` | no | `mean`, `min`, `max` (measurement), `delta` (counter), `on_time` (switch) | per kind `default_agg` |
| `format` | no | `long` (one row per value), `wide` (one column per entity) | `long` |
| `max_points` | no | 1 to 20,000, at least the number of entities | 5,000 |
| `tz` | no | IANA name; only affects `1d` and `1M` | time zone of the app |

- `auto` picks the finest resolution from `1min` to `1h` for which buckets times the number of entities stay at most
  `max_points`, otherwise `1d`; never `1M`, longer windows come in parts. A day gives `1min`, a week `5min`. State
  entities only: `raw`.
- `1min` to `1h` are in absolute time: a day with a clock change has 23 or 25 hours (92 or 100 quarter hours), `time`
  stays unique thanks to the offset. `1d` and `1M` start at midnight in `tz`.
- Every bucket that touches `[start, end)` comes in full; `start` and `end` of the response give the aligned window.
- Values per kind:
  - Measurement: `value` according to `agg`, plus always `min` and `max`. `1min`/`5min`/`15min` time-weighted from the
    raw values like the charts in the hour and day view, `1h` as in the charts, `1d` as in the weather
    dashboard (mean of the hourly means, real min/max), `1M` as the lines of the year view.
  - Counter: `raw` are the meter readings; otherwise the consumption per bucket (`agg` `delta`), the same numbers
    as in the energy dashboard, in the unit of the entity.
  - Switch: `raw` as `1`/`0`; otherwise the on time in seconds (`unit` `s`, `agg` `on_time`).
  - State: only `raw`, `value` is the state as text (`"heat"`, `"unavailable"`).
- Rows with `raw` have no `agg`, `min` and `max`.
- Empty buckets are left out (before the first value, after an entity ended, in the future, entirely inside a known gap).
  A counter without consumption or a switch that was off all the time gives `0`.
- `flags` is reserved for later (e.g. outage, cleaned) and is absent in this version.

```json
{"api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin",
 "start": 1793487600, "end": 1793660400, "complete_until": 1794308400, "next_start": null,
 "data": [
  {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "entity_id": "sensor.power", "name": "Power",
   "unit": "kWh", "agg": "delta", "value": 1.5}
 ]}
```

**`format=wide`:** one row per point in time, one column per entity; only with a fixed resolution (`raw` gives
`resolution_not_supported`). `columns` describes the columns. The key is the unchanged `entity_id`; measurements also get
`<entity_id>.min` and `<entity_id>.max`. A row exists as soon as at least one entity has a value there; the other
columns are `null`. The envelope is the same as for `long`; `max_points` counts values (rows times entities, min/max not
extra).

```json
{"api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin",
 "start": 1793487600, "end": 1793660400, "complete_until": 1794308400, "next_start": null,
 "columns": [
  {"key": "sensor.power", "entity_id": "sensor.power", "name": "Power", "unit": "kWh", "agg": "delta"},
  {"key": "sensor.temp", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "mean"},
  {"key": "sensor.temp.min", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "min"},
  {"key": "sensor.temp.max", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "max"}],
 "data": [
  {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "sensor.power": 1.5,
   "sensor.temp": null, "sensor.temp.min": null, "sensor.temp.max": null}
 ]}
```

JSONPath without quotes reads the dots in the column names as nesting: in Infinity and `jq` write `$["sensor.power"]`
or `jq '.data[]["sensor.power"]'`.

**`complete_until`:** Up to here all values are final, at most now. A bucket that ends later is provisional (running
hour, running day); if you store values, fetch it again later. Measurements count up to their last received value.
Home Assistant reports counters, switches and states only when they change: for them the last value received from Home
Assistant at all counts (as long as something arrives, the connection is up). Ended entities do not count.

**Fetching in parts:** `data` is sorted by time, then by entity. If the response would have more than `max_points` rows, it
ends before a point in time and `next_start` says where to continue; rows with the same time never end up in two parts.
Ask again with `start=next_start` until `next_start` is `null`:

```python
import requests

URL = "http://homeassistant.local:8127/api/v1/export/query"
AUTH = {"Authorization": "Bearer zr_…"}
rows, start = [], 1672527600
while start is not None:
    body = requests.get(URL, headers=AUTH, timeout=60, params={
        "entity_ids": "sensor.power", "start": start, "end": 1798758000, "resolution": "1h"}).json()
    rows += body["data"]
    start = body["next_start"]
```

```bash
curl "http://homeassistant.local:8127/api/v1/export/query?entity_ids=sensor.power&start=1796079600&end=1798758000&resolution=1d" \
  -H "Authorization: Bearer zr_…"
```

**Grafana (Infinity):** type JSON, URL `…/api/v1/export/query?entity_ids=…&start=${__from}&end=${__to}`, root/rows `data`,
column `time` as time, `value` as number; header `Authorization` in the data source. Grafana as an app in Home Assistant
reaches Zeitarchiv at `http://c1c17729-zeitarchiv:8127` (not `localhost`); add this address to "Allowed hosts". The
dashboard time zone only shifts the display: daily bars follow `tz`.

| HTTP | `code` | When |
|---|---|---|
| `401` | `unauthorized` | token missing or wrong, read access off |
| `403` | `integration_token` | integration token instead of the read token |
| `400` | `bad_parameter` | missing or invalid value |
| `400` | `too_many_entities` | more than 16 entities |
| `400` | `agg_not_supported` | `agg` does not fit the kind, e.g. `delta` on a measurement |
| `400` | `resolution_not_supported` | state without `raw`, `wide` with `raw` |
| `404` | `unknown_entity` | unknown **or** not shared (deliberately the same) |
| `429` | `busy` | two queries already running and none frees up within 5 s; with `Retry-After` |
| `503` | `demo_mode` | Zeitarchiv runs in demo mode (before the token check) |

Parameters are checked only after the token.

### `GET /api/v1/export/readings`

Meter readings at a point in time: for each counter the last stored value up to then, never interpolated.

| Parameter | Meaning |
|---|---|
| `date` | `YYYY-MM-DD`, meaning the end of that day (the app's time zone); not in the future |
| `at` | instead of `date`: Unix time in seconds or milliseconds |
| `entity_ids` | optional, comma-separated, counters only; without it the shared counters of the “Meter readings” page |

Without `date` and `at`: now. Answer: `at_ts`, `at`, `time_zone` and `meters` with `entity_id`, `name`,
`meter_number`, `unit`, `value`, `ts`, `time` (`value` is `null` if there is none up to then).
Additional error: `400` `not_a_counter`.

With `date`, `at` is the start of the following day (= the end of the chosen day). At most 16 `entity_ids`.

### `GET /api/v1/export/report`

“Usage in period” for the shared meters of the “Meter readings” page.

| Parameter | Meaning |
|---|---|
| `period` | `month` (default), `quarter` or `year` |
| `date` | `YYYY-MM-DD`, a day inside the wanted period; without it the last finished one |
| `from`, `to` | instead of `period`/`date`: any range, both days included |

Answer: `from`, `to`, `running`, `time_zone`, `meters` with `entity_id`, `name`, `meter_number`, `unit`, `start`,
`end`, `gain`, `prior`, `change_percent`, `note` (missing values are `null`) and `text`: the same as ready-made text in
the app's language. Unclear periods give `400` `bad_parameter`.

### `GET /api/v1/export/openapi.json`

Machine-readable description (OpenAPI 3.1) of `/api/health` and the export, to import into Postman, Insomnia or a
client generator. No token, since it holds no data; `404` (`not_found`) while read access is off, `503` (`demo_mode`)
in demo mode. The description is built from the routes themselves, so it cannot go stale; the bearer scheme
`readToken` stands for the read token.

```bash
curl -s http://homeassistant.local:8127/api/v1/export/openapi.json
```

### Grafana (Infinity)

Settings → Connection → API access (read-only) → **Examples** shows the ready-made addresses of this system (host name
and IP from the Supervisor, for the Grafana app the internal name of this app) and the first shared entity.

1. Install the **Infinity** plugin (ID `yesoreyeram-infinity-datasource`; in the Home Assistant Grafana app enter exactly
   this under `plugins`, Grafana does not find `infinity` alone) and add a data source.
2. Authentication **Bearer Token** with the read token. Under **Allowed hosts** enter the address:
   - Grafana as an app on the same Home Assistant: `http://<internal name of the app>:8127` (shown in the examples; only
     valid inside Home Assistant's internal network).
   - Grafana elsewhere: `http://<hostname>.local:8127` or the IP address.
3. Query: type **JSON**, parser **Backend**, source **URL**:
   `…/api/v1/export/query?entity_ids=sensor.x&start=${__from}&end=${__to}&format=wide&tz=Europe/Berlin`.
   Grafana sends `${__from}`/`${__to}` in milliseconds; the API detects that. Without `resolution` it picks the finest
   step that fits into one response.
4. Root selector `data`. Leave the columns empty and Infinity takes all of them; give a single column whose name contains
   dots (`sensor.x`, `sensor.x.min`) as `$['sensor.x']`.

### Try the API

Settings → Connection → API access (read-only) → **Try the API** opens Swagger UI with the same description while
read access is on: choose “Authorize” at the top, enter the read token, then “Try it out” on a request. The page exists
only in the app; requests go through Ingress to the same routes (Home Assistant passes the `Authorization` header on).
The token stays in the browser only until you leave the page. Swagger UI ships with the app; nothing is loaded from
outside. FastAPI's default pages (`/docs`, `/redoc`, `/openapi.json`) do not exist.

## Error formats

FastAPI standard: `4xx`/`5xx` with `{"detail": "..."}`. Auth errors always
`401`. Validation errors (Pydantic) `422`. Batches/queries that are too large
`413`. When saving dashboards, charts and tables: name already taken `409`,
name too long `400` (see
[data-model.md](data-model.md#unique-names-dashboards-saved_charts-saved_tables)).
The `detail` message is in both cases worded for direct display in the
interface.

### Language of the error texts

The texts (`detail` as well as title and description of the notices from
`/api/notices`) come in the language of the request:

1. If the setting `language` is fixed to German or English, it applies.
2. With "Automatic" (the default) the `Accept-Language` header decides (`en`,
   `en-GB`, `de-DE` …).
3. Without a matching header — that is, for scripts that send none — the app
   answers in **German**. Anyone who wants English texts sends
   `Accept-Language: en`.

The integration sends the language of Home Assistant along, so that repair
notices and sensor attributes appear in its language. Errors generated by
FastAPI itself are excepted: validation errors (`422`, a list instead of text),
"Not Found" and "Method Not Allowed" are always English. For evaluation in
scripts the HTTP status is authoritative, not the text.
