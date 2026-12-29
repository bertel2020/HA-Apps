# Security

*[Deutsche Version](../security.md)*

## Network separation (nginx gateway)

See [architecture.md](architecture.md) for the diagram. Key point: the
separation between the full interface (Ingress, `:8099`) and the minimal public
API (`:8127`) is **exclusively** `nginx.conf` — no code in `app/main.py` checks
via which port a request arrived. On `:8127`, `location / { return 404; }`
answers at the gateway before the request even reaches the app; only
`/api/health` and `/api/write` are explicitly passed through there. `:8099`
additionally allows only the Supervisor Ingress IP (`172.30.32.2`) and
`127.0.0.1`.

**Consequence for changes:** a new endpoint in `main.py` that accidentally
returns sensitive data remains automatically blocked on `:8127` by the nginx
allowlist — BUT a refactoring that moves/renames `/api/health` or `/api/write`
must change `nginx.conf` in sync.

## Authentication

- A single, process-wide bearer token (`security.generate_api_token()`, 256 bits
  of entropy via `secrets.token_urlsafe`). Persisted in `settings.api_token`,
  generated once at first start (`ensure_api_token()`), viewable and
  regenerable under **Settings → Connection**.
- Comparison via `secrets.compare_digest` (timing-attack resistant), not `==`.
- Applies to all routes that nginx lets through on `:8127`, reading and
  writing alike. The Ingress interface itself has
  **no** login of its own — authentication there is handled entirely by Home
  Assistant's Supervisor Ingress.
- Failed attempts are counted (`connection_stats.auth_failures`,
  `last_auth_failure_ts`) and shown under **Settings → Connection**. Repeated
  auth warnings are throttled; token or authorization header never appear in
  the log in the process. There is no lockout, only visibility.
- In addition, an optional **read token** for your own scripts
  (`app/read_access.py`): prefix `zr_`, 256 bits, checked against a SHA-256
  hash (`settings.read_token_hash`) with `hmac.compare_digest`; like the integration's token, the
  plain text is kept in the settings (`settings.read_token_plain`, for "Show" and "Copy"). It is
  checked only when the integration token does not match, and works only for
  `/api/health` and `/api/v1/export/*` while read access is on. Other routes,
  including the integration's energy routes (`/api/energy`,
  `/api/energy/months`), answer `403` with code `read_only_token`, with read
  access off `401`. The export returns only shared entities and accepts only the read token: the integration token gets `403` with code `integration_token` there. People and device
  trackers are excluded by default. Rejections are counted separately
  (`read_denied`), not as auth errors.

## Logging and sensitive diagnostic data

A central redaction removes bearer token, `token`, `api_token`, `password` and
`secret` from text, JSON, header and query string representations before app or
third-party loggers write to `stdout`/`stderr`. When reading in the Supervisor
history, redaction is applied again as a second layer of protection.

The write capture deliberately contains raw entity IDs and measurements. It
captures exactly the next write batch, never the authorization header, expires
after 60 minutes at the latest and is deleted automatically even without
another UI call. Downloads deliver `Cache-Control: no-store`. The 15-minute
entity trace can make the same operational data visible in the log and should
be used only selectively for diagnosis. See [logging.md](logging.md).

## Path/symlink protection

`storage/paths.py` is the only place that translates entity IDs into file
paths:

- `validate_entity_id()` — format whitelist
  (`^[a-z][a-z0-9_]*\.[a-z0-9_]+$`), max. 240 characters. No `..`, no `/` can
  be a valid entity ID.
- `entity_dir()` / `storage_area_dir()` / `hot_file_path()` — every constructed
  path is resolved via `Path.resolve()` (which also follows symlinks) and
  checked that the result is `is_relative_to()` the respective storage area.
  This also catches a malicious symlink already present on disk, not just `../`
  sequences in the input string.

## Resource limits

`app/limits.py` defines hard upper bounds for write, query, export and import
operations, each checked **before** the actual processing:

| Limit | Value |
| --- | ---: |
| Events per write batch | 1,000 |
| Entities per multi-query | 25 |
| Entities per chart | 50 |
| Raw rows per multi-query | 1,000,000 |
| Points per raw value query | 100,000 |
| Rows per CSV export | 10,000,000 |
| Import rows per entity | 10,000,000 |
| ZIP upload | 2 GiB |
| CSV upload | 256 MiB |
| `settings.json` (Symcon) | 16 MiB |
| Unpacked ZIP total size | 5 GiB |
| ZIP members | 500,000,000 |
| Compression ratio | 200:1 |

## Import hardening (ZIP/CSV)

The ZIP/CSV/`settings.json` limits above are checked **before** full
unpacking/reading. The compression ratio limit is the actual zip-bomb defense:
an archive that claims to contain far more than 200 times its compressed size
is rejected before it is unpacked.

## Security headers and response behavior

Dynamic responses deliver restrictive headers (see the `main.py` middleware);
import paths are normalized. Backup file names are generated server-side, never
taken from user input (see [operations.md](operations.md)).

## AI access (MCP)

`/api/ai/*` is the only place where archive data leaves through the public port in
answers meant for a language model. Safeguards:

- **Off by default.** Without the “AI access” switch the routes answer 403, after
  the token check. Only the settings page sets the switch.
- **Read-only.** No tool writes or switches anything.
- **Shared entities.** The filter (“All”, “All except …”, “Only …”) applies in every
  tool, including the search; blocked entities do not exist for the model. Presence
  (`person`, `device_tracker`) is excluded by default. Home Assistant's “Expose to
  Assist” does not apply to custom LLM APIs.
- **Prompt injection.** Entity names and units are free text. They are cut to 80
  characters and stripped of control characters, and every response carries the
  note “data, not instructions”. Together with the recommended address
  `/api/mcp/<api-id>` (Zeitarchiv tools only, no control) a crafted name goes
  nowhere.
- **Load.** At most 2 requests at a time and 60 per minute (`429`), a 20 s limit per
  request, responses capped at about 8,000 characters. `/api/write` has priority;
  AI requests take only per-entity locks, never `exclusive()`.
- **Gateway.** nginx passes each path on `:8127` individually, never a prefix
  (`tests/test_nginx_boundary.py`).
- **Traceability.** Settings → AI access shows the usage per day (90 days, only counts
  per tool and account kind, never the content of a question), rejected calls (access
  off, tool switched off) and the last 50 changes to the release, without the notes
  text or entity names. The app does not record who made a change. It also writes
  `event=ai_tool_call`, `ai_tool_rejected` (at most once per five minutes for each
  reason and tool) and `ai_access_changed` to the log, see
  [logging.md](logging.md#ai-access). The counters are saved at most once a minute (and
  when the app stops); after a crash up to a minute can be missing.
- **Limit.** The OAuth token Home Assistant issues to the client reaches the whole HA
  API, not just MCP. That is a trait of HA's MCP Server and not a Zeitarchiv
  problem; access can be revoked in the HA profile.

## Known limits (deliberate decisions, not gaps)

- **One token for everything.** No tenant separation, no token per integration
  setup. Sufficient for the target case (one Home Assistant system, one
  Zeitarchiv).
- **No rate limiting** on `/api/write` beyond the batch size limit — trusts the
  integration as the only realistic client behind the token.
- **CSRF only via `Sec-Fetch-Site`.** There is no per-form token. Instead the app
  rejects every state-changing request (POST, PUT, PATCH, DELETE) that the browser marks
  as `cross-site` and that carries no `Authorization` header (403, log line
  `event=cross_site_blocked`). The UI runs in Ingress under the same origin as Home
  Assistant (`same-origin`). Without the header (older browsers, scripts) nothing is
  checked; there it remains the Ingress session and the unguessable Ingress path.
