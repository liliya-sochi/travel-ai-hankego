# HankeGo
[![Tests](https://github.com/liliya-sochi/travel-ai-hankego/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/liliya-sochi/travel-ai-hankego/actions/workflows/tests.yml)

HankeGo is an AI-powered travel assistant for creating, saving, and managing personalized travel itineraries.

The project is being developed as a production-style application and serves as a practical environment for learning backend development, AI engineering, testing, and application security.

## Current Status

The working application is deployed on a VPS.

Users can:

- describe a desired trip in natural language without starting with a command;
- provide trip details gradually across multiple messages;
- receive automatic follow-up questions when required information is missing;
- generate and save a structured day-by-day itinerary;
- view previously saved trips through Telegram buttons;
- open an itinerary through an inline button;
- edit a newly created itinerary directly under the Telegram result;
- request another itinerary variant with one Telegram button;
- restore the main menu and see concise guidance through `/help`;
- delete an itinerary only after explicit confirmation.

### Compact multi-day generation

New multi-day plans are checked against a 4,000 metre straight-line limit for
all pairs of concrete visits within each day. Local correction first tries an
unused nearby afternoon candidate, then an optional morning candidate if needed.
Each replacement retains its activity focus, needs planning evidence and must be
valid for its actual period. Required places and visits named in general activity
text are not replaced. The entire corrected plan is validated again, including
interest coverage and uniqueness. If correction cannot produce a valid compact
plan, `distant_daily_places` uses the existing bounded semantic retry instead of
returning a successful distant route. Saved edit periods are not rearranged by
this generation-only correction; edit-specific geographic checks remain in force.

## Architecture

```mermaid
flowchart TD
    TG["Telegram Bot"] --> API["FastAPI Backend"]
    TG --> Redis["Redis"]
    API --> GEO["Geoapify Places API"]
    API --> LLM["LLM Provider"]
    API --> PG["PostgreSQL"]
    API --> Redis
```

The Telegram bot provides the conversational user interface. It stores the current dialogue state and unfinished trip draft in Redis, but it does not communicate with PostgreSQL or the LLM provider directly.

Itineraries created after the editing migration store their original validated preferences and can be changed through the actions shown immediately below a generated result. History remains available as a secondary path. Older itineraries remain available for viewing and deletion, but are deliberately not editable because their original preferences cannot be reconstructed safely from formatted text.

The FastAPI backend:

- validates incoming data;
- authenticates internal requests from the Telegram bot;
- extracts user intent and trip parameters through strict LLM Structured Output;
- merges newly extracted values with the current trip draft;
- determines which required fields are still missing;
- resolves the destination and retrieves candidate places from multiple geographic anchors through Geoapify;
- deterministically ranks external place candidates before they reach the LLM;
- groups nearby candidates into centered two-kilometre planning areas;
- gives the LLM an explicit geographic target for multi-day itineraries;
- retrieves detailed data for no more than five well-documented place candidates;
- deterministically adds validated opening hours and provider websites after LLM generation;
- displays provider-supplied Russian names, with English fallback for non-Cyrillic names, alongside the original; uses existing Geoapify search responses without extra lookups;
- retains original names and IDs for grounding and accepts displayed names when matching explicitly required places;
- caches validated travel contexts in Redis to avoid repeated Geoapify requests;
- provides the LLM with a trusted travel context containing real place identifiers;
- rejects itinerary places whose identifiers or names are absent from that context;
- generates complete itineraries when enough information has been collected;
- stores the original trip preferences for safe future editing;
- rebuilds fresh travel context and validates a complete replacement version
  before atomically saving an itinerary edit;
- accepts a newly required place during editing only when its name is present
  in the current user instruction;
- enforces access rules and request limits;
- stores users and itineraries in PostgreSQL.

Redis is used for:

- Telegram FSM state storage;
- unfinished `TripDraft` storage between user messages;
- cache-aside storage of validated `TravelContext` objects;
- separate rate limiting for conversational intake and itinerary generation;
- preventing concurrent itinerary generation or editing for the same user.

## Implemented Features

### AI

- OpenAI-compatible LLM API integration;
- separate models for short Structured Output analysis and full itinerary
  generation, preventing both workloads from competing for one model's token budget;
- Structured Output based on JSON Schema;
- conversational intent classification for trip planning, history, and cancellation;
- structured extraction of destination, duration, travel period, budget, and interests;
- deterministic merging of extracted values with an existing trip draft;
- strict response validation with Pydantic;
- grounded itinerary generation using externally retrieved place candidates;
- compact, verified place data in LLM requests and short semantic retries with
  safe validation reason codes in logs;
- compact saved-plan context for both edit analysis and generation: all days,
  periods, place names, and actions remain; previously rendered addresses,
  schedules, and websites are removed only after a recognized visit description.
  The old summary, derived day titles, and practical tips are omitted. Fresh
  candidate validation and persisted required-place/rest constraints still apply;
- a shorter shared planning prompt for creation and editing, consolidating
  repeated explanations while retaining grounding, rest, schedule, geography,
  and interest rules; backend validation and request-specific ID enums are unchanged;
- provider HTTP errors include the actual JSON body size and numeric token-limit
  headers when available, plus a bounded numeric Retry-After value; no request
  content, raw error text, or arbitrary headers are logged. HTTP 413 is classified
  as `request_too_large` and is not retried with the same body. These reductions do
  not guarantee that every request fits a provider's account-specific limits;
- one or two required activities for every morning, afternoon, and evening period;
- strict validation of every referenced place identifier and name;
- request-specific `source_place_id` enums in the provider's strict JSON Schema
  for both itinerary creation and editing, using only the candidates sent to the
  model; `null` remains available for general activities, and an empty candidate
  list permits only `null`; server-side name, category, schedule, and ID validation
  still applies, and provider rate limits still use the existing bounded retries;
- deterministic day titles derived from validated activity focuses after interest
  alignment and any local place correction; unverified LLM district and venue-type
  labels are replaced with the selected themes;
- deterministic itinerary summaries formed at the same final conversion step:
  one-day summaries describe each period using concrete activity focuses and the
  existing general-activity descriptions (long descriptions are shown as bounded
  excerpts, without changing the full activities); multi-day summaries list the
  selected themes, or use a neutral fallback when no concrete places exist. The internal
  LLM `summary` field remains in the strict schema but its text is not displayed;
  inaccuracies in that discarded text do not trigger semantic retries;
- a deterministic minimum of concrete verified places whenever the available
  travel context can support it;
- an afternoon visit matching explicit interests on one-day trips when an
  unused suitable place is available near a morning or evening visit; otherwise
  the afternoon may remain a general activity;
- an explicit shortlist of afternoon places by planning area, and bounded
  provider Retry-After handling when a grounded plan needs a semantic retry;
- preference for well-documented places while preserving sparse and explicitly
  required candidates;
- deterministic coverage of explicitly requested interest categories whenever
  verified matching places are available;
- structured additions and cancellations of rest periods in trip editing:
  `rest_period_changes` in edit analysis are merged by Python with persisted
  `TripPreferences.rest_periods`; a rule can apply to all days or a specific day,
  and a day-specific exception takes precedence over a general change;
- deterministic quiet-rest activities in reserved periods before validating
  the resulting visits and formatting the summary; optional place minima and
  interest requirements account for remaining periods and known opening hours,
  while required places still must be included outside rest periods;
- rest preferences survive subsequent unrelated edits, and conflicting edits
  leave the saved plan intact. Old preferences without `rest_periods` use an empty
  list; storage remains in the existing preferences JSON, without a DB migration.
  Natural-language extraction uses the existing edit-analysis LLM call; initial
  conversational intake is not extended with rest-period extraction in this change;
- edit generation receives the previous rest rules as well as the merged rules.
  Canonical quiet rest (ignoring case, spacing and final punctuation) newly added
  outside reserved periods, or retained after cancellation, fails validation with
  `unexpected_rest_period` and uses the existing bounded semantic retry. Previously
  saved optional quiet rest outside structured rules remains allowed. Old provider
  facts are not copied into the new plan; all visits still require fresh validation.
  Other general descriptions are not classified semantically as rest by this guard;
- fully reserved rest-only plans are built and validated locally without a
  generation-model call, including long trips; edit analysis still parses the
  instruction before these preferences are applied;
- edit analysis includes scoped `period_actions` (`preserve` or `quiet_walk`)
  and `requires_regeneration`, plus required `regeneration_periods`. The latter
  lists only periods the generator may change (`day=null` covers all days).
  It must be non-empty when regeneration is required and empty for local edits;
  duplicate scopes and days outside the trip are rejected. When the request consists of keeping
  activities, changing rest rules and calm walks, Python applies it locally
  after the analysis call. Cancellation without a replacement activity still
  uses generation; changed interests and other required-place edits do too.
  This reduces generation-model requests, without changing provider retry limits;
- periods outside `regeneration_periods` are preserved even during full generation,
  including requests such as "replace the second afternoon's museum; keep everything
  else" with no individual `preserve` actions. Explicit `preserve` actions can also
  protect an exception inside a broader generation scope. Local edits preserve
  every untouched period. Saved visit names and focuses
  are extracted only from the known formatter layout, resolved unambiguously in
  fresh candidates and checked for category and available period. Old hours,
  addresses and links are discarded; formatting uses the current candidate.
  General activities remain text rather than proof of a concrete visit;
- required `place_additions` supports explicitly named visits added to a concrete
  day and period, keeping its existing activities. Each entry has `day`, `period`,
  `place_name` from the instruction and requested `activity_focus` (or `null`).
  Named additions enter the full required-place list, retaining previous required
  visits; saved optional venues are never promoted merely because they are kept.
  A pure named addition is applied locally after analysis with
  `requires_regeneration=false` and `regeneration_periods=[]`. It needs no
  generation-model call. The local path rejects mandatory changes outside the
  declared additions and removals;
- required `place_removals` supports explicitly named saved visits removed from a
  concrete `day` and `period`. It defaults to `[]` in the model's answer when no
  removal was requested; the field itself is required by Structured Output.
  Python matches each request to exactly one saved visit, keeps its neighbors and
  all untouched periods, and removes only explicitly named mandatory venues from
  the full required-place list. A pure removal uses no generation-model call;
- removal occurs on a copy before fresh lookup: the deleted venue need not still
  exist in provider results. Remaining visits are re-fetched and checked for
  identity, category and available period; old hours, addresses and links are not
  trusted. Removed venues are excluded from generation candidates when another
  period is regenerated, and the trimmed period is locked to its surviving visits;
- deleting the last activity in a period is rejected before enrichment or writing:
  the user must choose a replacement or ask for rest. Removal cannot share its
  period with generation, additions, replacements, rest changes or a quiet-walk
  action; these requests should be sent separately. A `preserve` action keeps the
  surviving activities. Missing/ambiguous targets, conflicting mandatory changes
  or unconfirmed survivors leave both saved plan and preferences unchanged;
- required `place_moves` contains explicitly named saved visits with `place_name`,
  `source_day`, `source_period`, `target_day` and `target_period`; use `[]` when no
  move is requested. Both periods must differ and belong to the trip. A pure move
  runs locally after analysis, keeps its original action and required-place list,
  and preserves all other activities in both periods;
- moves resolve saved names against fresh candidates and validate the transferred
  visit at its target period. Old hours and links are discarded. An emptied source
  becomes `Свободное время.`, not a reserved-rest preference. Moving back fills
  this placeholder. All transfers are applied simultaneously, supporting swaps
  without treating an intermediate state as over capacity;
- the two-activity limit includes visits and general activities. A move cannot
  share either period with generation, additions, removals, replacements, rest
  changes or quiet-walk actions. `preserve` keeps its surviving neighbors. Reserved
  rest, a missing/ambiguous venue, unavailable target hours or an overfull period
  rejects the complete edit without changing the saved plan or preferences;
- a moved venue must be within 4,000 metres straight-line distance of every other
  concrete visit in its target day, using fresh coordinates. This follows the
  compact-day policy, not walking distance or travel time. Mixed edits lock both
  periods and carry move constraints through generation and retries. Generated
  duplicates and visits too far from the moved venue are rejected;
- density minimums apply to generated days. Fully fixed days follow their
  validated local activities, so an explicit move can leave one visit or free
  time. Subsequent preservation and removal also accept that saved result. Fully
  local edits use actual unique preserved IDs as their density bound; required
  places, interests, identity, focus and period checks remain active. Unlocked
  generated periods retain their normal relevance requirements;
- the existing visits in an addition period are resolved against fresh candidates
  and supplied temporarily to enrichment, even if generation is needed elsewhere.
  Python appends the new visit after checking identity, focus and available period.
  An already included venue is not duplicated or assigned a different focus.
  The existing limit of two activities per period applies to visits and general
  activities together. A full period, missing/ambiguous/closed venue or reserved
  rest fails without changing the saved route; explicitly cancelled rest can be
  filled by a named visit locally. Addition and replacement in the same period
  must be sent separately. During mixed edits, application-composed addition
  periods are protected just like all other preserved periods;
- edit analysis also returns required `place_replacements`: the previous visit's
  day, period and name for explicit requests to choose a different venue. These
  names must identify actual saved visits inside the generation scope and cannot
  conflict with a preserve/walk action. They are not promoted to required places;
  the field is empty for rest, keep-only requests, changed descriptions and broad
  theme changes without specific replacements;
- each replacement also requires `activity_focus` (the explicitly requested new
  type, or `null`) and `nearby` (an explicit request for proximity to the old venue,
  otherwise `false`). These are internal analysis fields, not persisted
  preferences. Old venue names for nearby replacements are supplied temporarily
  to enrichment alongside preserved visits, without changing required places or
  the base cache. A missing or ambiguous current reference stops the edit;
- nearby replacements must be within 2,000 metres of the old venue's current
  coordinates, using great-circle distance. This application policy for "nearby"
  is not a walking route or travel-time estimate. The new venue must support the
  requested focus and day period. Python prepares per-visit allowed IDs before
  generation, protects these candidates from filtering by old interests or sparse
  metadata, and checks the chosen IDs and focuses after generation. Two requested
  replacements require two distinct suitable venues. Interest alignment cannot
  change the activity focus of preserved visits;
- replacement names are resolved against current candidates. Obsolete IDs are
  removed from the generation context and its request-scoped ID enum, except IDs
  still needed by required or preserved visits. The final validator always rejects
  the old ID in the replacement period and requires new concrete visits there;
  a changed description or a general activity cannot substitute for a new venue.
  A rejected response uses the existing bounded semantic retry and reason
  `unfulfilled_place_replacement`, without increasing retry budgets. If no unused
  available alternative can be confirmed, generation is skipped and the saved
  route remains intact. An old venue absent from fresh candidates does not prevent
  selecting a new one unless its coordinates are needed for a nearby condition.
  Wrong requested types or out-of-radius choices are rejected with
  `invalid_replacement_choice`, using the same bounded retry. Changes stay
  internal: no public API or DB migration;
- names of preserved visits are supplied temporarily to enrichment, including
  bounded lookup for missing places. They are protected from candidate filtering
  and are not added to persisted `must_visit_places` or the base Redis cache.
  Missing, ambiguous or incompatible visits fail before a DB write; the service
  does not silently replace them. This is an internal analysis-schema change,
  with no public API or storage migration;
- logs report `Trip edit period actions parsed`, `Trip edit regeneration scope parsed`,
  `Trip edit place replacements parsed`, `Trip edit place additions parsed`,
  `Trip edit place additions applied`, `Grounded edit replacements checked`,
  `Trip edit applied locally` and
  `Grounded edit periods applied`, using only mode flags and counts. Edit-eval
  reports retain the analysis and actual call list; check both to distinguish
  local execution from regeneration. Natural-language classification can still
  be wrong, and analysis calls remain subject to provider rate limits;
- local correction of optional afternoon visits in newly generated multi-day plans:
  a visit over 4 km from another concrete stop can be replaced with an unused,
  documented candidate supporting the same activity focus and day period, within
  4 km of every other stop that day; required visits and morning/evening stops
  are preserved, and the corrected plan is revalidated without another LLM call;
  if no suitable correction passes validation, the original valid plan is returned;
  summaries and day titles are derived from the resulting activities;
- expects a distinct matching park or restaurant in the
  evening on one-day trips when that interest and suitable candidates exist;
- deterministic practical tips that are not generated by the LLM;
- exclusion of provider websites and opening hours from the LLM input;
- deterministic schedule-aware validation of places against compatible day periods;
- Google opening-hour intervals that overlap or touch are merged per weekday
  before planning-period inference. Real breaks and separate weekdays remain
  separate, so split provider records do not hide continuous availability;
- no evening museum, restaurant or entertainment visit without known opening hours;
- deterministic addition of verified place details to selected itinerary activities;
- explicit prevention of invented prices, schedules, opening hours, and websites;
- shared spherical distance calculation for Geoapify candidates and route checks;
  rounding near antipodal coordinates is bounded to prevent math domain errors.
  Distances remain straight-line estimates, not walking or transit routes;
- validation of the number and sequence of itinerary days;
- semantic retry when the model returns a logically inconsistent response;
- bounded provider retry for HTTP 429 with `Retry-After` support;
- `Retry-After` accepts seconds (including existing fractional values) and
  HTTP dates. Past dates mean zero delay; malformed dates use the existing
  fallback delay. Parsed dates obey the same wait and attempt limits as seconds.
  Tests freeze the clock and mock HTTP and sleep; no live LLM call is required;
- one bounded grounded-plan retry when Groq rejects generated JSON against the strict schema;
- separation of system instructions and user-provided data;
- prompt injection risk reduction;
- user input length limits;
- safe LLM observability without logging prompts or personal data.
- provider HTTP 401 and 403 have fixed diagnostic codes `authentication_failed`
  and `access_denied`, including non-JSON responses. Status takes precedence over
  body error codes; neither response is retried. These codes identify the failure
  category, not a specific account, key or regional restriction. Response bodies
  and credentials are excluded from logs and evaluation reports.
- rolling production reports for LLM attempts and final AI API responses, with
  error-threshold alerts through the existing host monitor.
- explicit validation reason codes for grounded-plan failures without logging model output.
- safe intake/edit-analysis diagnostics on `invalid_output`: `validation_stage`
  (`extraction`, `schema`, `semantic`), `validation_reason`, and at most five
  distinct `validation_issues` (`field`, `error_type`, `reason`). Missing model text,
  schema failures and known edit-rule violations have separate static codes.
  Only schema field names are retained: list indices become `[]`, unknown field
  names become `<other>`, and model-level errors use `<root>`. Input values,
  Pydantic messages/context, model responses and arbitrary exception text are
  excluded. Unknown exceptions use `other_analysis_validation`;
- analysis diagnostics flow through the existing `llm_call` event into per-attempt
  eval calls, including a failed analysis followed by HTTP 429 or another service
  error. Existing grounded reason codes, retry limits, prompts and public API
  responses remain compatible. Diagnostics are observational: they do not fix a
  model response or alter whether an edit is accepted. Aggregate production
  reports continue counting outcomes and ignore these extra diagnostic fields.
  Deploy this runtime change by rebuilding/restarting API only; no DB migration,
  bot or Redis restart is required.

### External Travel Data

Malformed website URLs from external place data are treated as insufficient
evidence of relocation, without interrupting enrichment. Relocation requires
a matching page identity plus the existing type, distance and ranking checks.

- Geoapify Place Details discards malformed optional website URLs, including
  invalid IPv6 brackets, missing hosts and invalid ports, while retaining
  opening hours and the original candidate ID;
- malformed Geoapify JSON, invalid text encoding and excessive JSON nesting
  produce the existing safe travel-data service error without exposing the response
  body; covered with HTTP transport tests for geocoding and place details;
- Geoapify geocoding for destination resolution;
- Geoapify Places API for nearby sights, museums, restaurants, parks, and entertainment;
- deterministic mapping of user interests to place categories;
- explicit history interests use Geoapify's historic-building category when matching places are available;
- parallel retrieval of up to 120 candidates from the destination center and four shifted geographic anchors;
- deduplication of candidates returned by overlapping geographic searches;
- partial fail-open handling when only some geographic searches are unavailable;
- hybrid selection of no more than 20 places based on category coverage, proximity, data completeness, and geographic diversity;
- explicit user-interest categories take priority in the nearby and documented
  portions of candidate selection; documented alternatives are balanced across
  those categories, with other candidates filling available slots;
- centered two-kilometre area groups that keep nearby places together across coordinate quadrants;
- an explicit multi-day area target passed to the LLM without exposing technical group labels to users;
- Geoapify Place Details API integration for opening hours and provider websites;
- safe inference of morning, afternoon, and evening availability from common OSM opening-hours syntax, including calendar exceptions;
- opt-in Google Places fallback only for schedule-sensitive venues whose Geoapify opening hours are missing;
- rejection of places marked temporarily or permanently closed by a matched Google result;
- safe handling of verified place relocations when Google and Geoapify reference the same specific provider page;
- reconciles a relocated place's categories with Google types and avoids unrelated relocated venues in one-day plans with explicit interests;
- deterministic enforcement of explicitly required places in generated itineraries;
- category-validated activity focuses with deterministic descriptions for concrete places;
- safe Russian formatting for common OSM weekday and calendar-date schedules;
- request-scoped Google lookup for required places missing from the cached shortlist;
- deterministic category filtering, a per-trip cap, and a global monthly Redis budget for Google lookups;
- fail-closed Google budget enforcement and fail-open itinerary generation when the optional fallback is unavailable;
- Google opening hours are applied after the Geoapify cache and are not persisted in the travel-context cache;
- concurrent retrieval of details for no more than five selected candidates;
- fail-open handling when optional place details are unavailable;
- explicit labeling of provider websites without claiming that they are official;
- ranking based on verified provider metadata rather than invented popularity scores;
- normalized internal travel context isolated from the provider response format;
- Redis cache-aside for validated travel contexts with a configurable TTL;
- travel-context cache keys include explicit ranking priorities as well as
  search categories; the cache namespace is versioned when selection changes;
- versioned SHA-256 cache keys that do not expose destinations in plaintext;
- fail-open cache handling that falls back to Geoapify when Redis caching fails;
- Pydantic validation of cached JSON before it can be passed to the LLM;
- timeouts and safe handling of provider, network, rate-limit, and invalid-response errors;
- mandatory Geoapify and OpenStreetMap attribution in generated itineraries.

### Backend

- asynchronous FastAPI application;
- strict Pydantic schemas;
- SQLAlchemy 2 with asyncpg;
- Alembic database migrations;
- PostgreSQL storage for users and itineraries;
- owner-scoped atomic updates of saved itineraries;
- reproducible multi-stage Docker image for the FastAPI backend;
- Gunicorn with Uvicorn workers for production process management;
- automated Docker image build and runtime verification in CI.
- Redis-based rate limiting;
- Redis lock for concurrent generation and editing protection;
- internal API key authentication between the bot and backend;
- correlation IDs from Telegram updates to LLM requests;
- liveness and readiness health checks;
- external service error handling;
- unit and integration tests with pytest;
- automated test pipeline for every push and pull request;
- temporary PostgreSQL and Redis services in CI.

### Telegram Bot

Backend error details are shown only when they are non-empty strings of at most
1,000 characters after trimming. Empty, oversized, non-string and non-JSON error
responses use the operation's existing fallback message.

- natural-language trip planning without a mandatory command;
- multi-message collection of trip preferences;
- automatic follow-up questions for missing required fields;
- Redis-backed storage of unfinished trip drafts;
- automatic itinerary generation when destination and duration are known;
- persistent reply keyboard for creating, viewing, and cancelling trips;
- inline buttons for opening, editing, and deleting saved itineraries;
- one-message natural-language editing within the same destination and duration;
- explicit confirmation before destructive deletion;
- automatic splitting of long itineraries into multiple messages;
- safe backend error handling without exposing internal details;
- legacy `/plan`, `/trips`, `/trip`, and `/delete_trip` commands for backward compatibility.

## Technology Stack

- Python 3.11+
- FastAPI
- Pydantic
- SQLAlchemy 2
- PostgreSQL
- Alembic
- Redis
- aiogram 3
- httpx
- Geoapify Geocoding, Places, and Place Details APIs
- Google Places API (New), optional opening-hours fallback
- pytest
- uv
- systemd
- Groq OpenAI-compatible API
- Docker and Docker Compose
- Gunicorn with Uvicorn workers

## Project Structure

```text
app/
├── api/            # FastAPI endpoints and dependencies
├── bot/            # Telegram bot, handlers, and API client
├── core/           # Logging, Redis, security, and request context
├── models/         # SQLAlchemy ORM models
├── repositories/   # PostgreSQL data access
├── schemas/        # Pydantic schemas
├── services/       # Business logic, LLM, rate limiting, and health checks
├── config.py       # Environment-based configuration
├── database.py     # Async SQLAlchemy engine and session factory
└── main.py         # FastAPI application
alembic/            # Database migrations
tests/              # Automated tests
Dockerfile          # Multi-stage production image
compose.yaml        # Application and infrastructure services
compose.override.yaml  # Localhost ports for development
```

## Local Development

### 1. Clone the Repository

```bash
git clone https://github.com/liliya-sochi/travel-ai-hankego.git
cd travel-ai-hankego
```

### 2. Install Dependencies

Install [uv](https://docs.astral.sh/uv/), then run:

```bash
uv sync
```

### 3. Configure the Environment

Linux and macOS:

```bash
cp .env.example .env
```

PowerShell:

```powershell
Copy-Item .env.example .env
```

Fill in `.env` with real configuration values. This file contains secrets and must never be committed to Git.

The application requires:

- PostgreSQL;
- Redis;
- a Telegram bot token;
- an OpenAI-compatible LLM API key;
- a Geoapify API key for destination geocoding and place retrieval;
- a randomly generated `INTERNAL_API_KEY` containing at least 32 characters.

`LLM_ANALYSIS_MODEL` is used for conversational intake and edit-instruction
analysis. `LLM_MODEL` is reserved for full grounded itinerary generation. With
Groq, the recommended values are `openai/gpt-oss-20b` and
`openai/gpt-oss-120b`, respectively.

`TRAVEL_CONTEXT_CACHE_TTL_SECONDS` controls how long validated Geoapify travel contexts remain in Redis. The default value is `21600` seconds, or six hours.

### 4. Apply Database Migrations

```bash
uv run alembic upgrade head
```

### 5. Start the FastAPI Backend

```bash
uv run uvicorn app.main:app --reload
```

Available endpoints after startup:

- Swagger UI: `http://127.0.0.1:8000/docs`
- liveness check: `http://127.0.0.1:8000/health/live`
- readiness check: `http://127.0.0.1:8000/health/ready`

### 6. Start the Telegram Bot

Run the bot in a separate terminal:

```bash
uv run python -m app.bot.main
```

## Testing

Run the complete test suite:

```bash
uv run pytest -q
```

PostgreSQL integration tests run only when `TEST_DATABASE_URL` is configured.

For safety, the test database name must end with `_test`.

`tests/test_trip_lifecycle_integration.py` runs complete HTTP scenarios against
real trip services, grounded-response validation, repositories, and PostgreSQL.
Fixed LLM and travel-data responses cover creation, required-place preservation,
editing and reopening, rejected duration changes, invalid generated edits, and
owner-only access. Each HTTP request uses a separate database session. These
scenarios check application behavior, not the quality of live model generations.
They run in the existing CI PostgreSQL job and require a migrated
`TEST_DATABASE_URL` locally. The shared integration fixture truncates `trips` and
`users`; use a dedicated disposable test database, never a development or production
database containing data you need to keep.

### Telegram Dialogue Integration Tests

`tests/test_bot_dialogue_integration.py` feeds typed messages and callbacks into
the same Dispatcher assembly used by the running bot. It checks router filters,
command arguments, draft preservation between turns and after generation errors,
recovery through a new RedisStorage connection, creation and history callbacks,
editing retries, menu transitions, non-text input, and isolation between users.
The `/plan` handler accepts an optional trip description after the command;
without arguments, it starts an empty planning dialogue.

The suite uses real Redis FSM storage, the bot's API payload serialization and
response validation, and its public formatter. Telegram API and backend HTTP
responses are fixed test doubles, so these checks complement the PostgreSQL
HTTP lifecycle tests and live Telegram smoke tests. Reconnecting storage checks
persisted FSM data; it does not simulate a full process restart or polling.

Use an explicitly configured local Redis database 15:

```bash
TEST_REDIS_URL=redis://127.0.0.1:6379/15 uv run pytest -q tests/test_bot_dialogue_integration.py
```

Without `TEST_REDIS_URL`, this module is skipped. A configured unavailable Redis
fails the tests. Each run uses a unique key prefix and deletes only its own keys,
without flushing Redis. The existing CI Redis service runs these tests together
with the full suite; real Telegram credentials and model calls are unnecessary.

### Live Model Evaluation

List and validate the fixed evaluation scenarios without network access:

```bash
python -m scripts.evaluate_routes
```

Run one scenario against the configured real LLM (uses quota or paid tokens):

```bash
python -m scripts.evaluate_routes --live --case tokyo_required_parks --repeat 3
```

Run the complete corpus explicitly:

```bash
python -m scripts.evaluate_routes --live --case all --repeat 3
```

`evals/route_cases.json` contains four scenarios: Istanbul history/architecture,
Tokyo with a required museum and parks, replacing parks with museums and a general
evening, and rejection of a duration change. Creation starts from prepared
`TripPreferences`, so it does not evaluate conversational intake. Edit cases use
the real analysis model and a fixed original plan; expected rejected edits stop
after analysis. The tool calls the same AI functions, bounded retries, validation,
and optional local geography correction as the application. It uses fixed travel
contexts and makes no Geoapify, Google, Redis, PostgreSQL, or HTTP API calls.
Existing `.env` settings must be valid, but those other services need not run.

The corpus is evaluation data, not current travel advice. Istanbul coordinates
come from the user-provided candidate snapshot; Tokyo coordinates and all IDs,
addresses, and opening hours are synthetic. Fixed category data and deliberate
off-interest/distant candidates make runs comparable across prompt changes.

JSON reports in ignored `evals/results/` distinguish `passed`, `quality_failed`,
`service_error`, and `runner_error`. They include the final public plan, independent
required-place/category/count checks, and maximum **straight-line pair distance**
within each day (4 km target, not a walking distance or travel-time estimate).
Visits are identified by the public formatter's unique place-name prefixes, not
mentions in summaries. General activities have no coordinates. The evening-edit
check verifies absence of concrete visits; whether its text describes calm rest,
and the overall itinerary's appeal, still require human review.

Reports also include model names, corpus/code hashes, latency, safe per-call
metadata, retry usage, and known token totals. Missing usage is marked explicitly;
totals are not a billing estimate. Each completed run is saved immediately, so an
interrupted batch retains partial results. Existing reports are not overwritten;
`--output PATH` chooses a new destination. A 65-second pause separates scenarios
by default; `--interval-seconds` adjusts it. This reduces immediate quota pressure
but does not guarantee that the provider accepts every call. No batch-level retry
is added. A few runs expose regressions, not a statistically reliable success rate.

Without `--live`, settings are not loaded and no requests are sent. Live execution
also requires an explicit `--case`; repetitions are limited to 1–10. Exit codes:
0 = all criteria passed, 1 = quality/service failure, 2 = configuration/tool error,
130 = interrupted. CI tests the runner with mocked AI boundaries; it never enables
live evaluation or requires real API keys.

#### Sequential Rest-Edit Evaluation

Validate the separate edit corpus without settings or network requests:

```bash
python -m scripts.evaluate_routes --suite edits
```

Start with one three-step dialogue against the configured models:

```bash
python -m scripts.evaluate_routes --suite edits --live --case tokyo_rest_edit_cycle --repeat 1
```

Check one scoped replacement with full generation:

```bash
python -m scripts.evaluate_routes --suite edits --live --case tokyo_replace_second_afternoon --repeat 1
```

Run the complete corpus explicitly, with a new report path:

```bash
python -m scripts.evaluate_routes --suite edits --live --case all --repeat 1 --output evals/results/rest-edit-baseline.json
```

`evals/edit_cases.json` contains two independent dialogues with three edits each:
adding evening rest, preserving it during an unrelated edit, and cancelling it;
the second dialogue reserves only the second day's evening. A separate one-turn
case replaces only the second afternoon's museum. It independently checks the
analysis generation scope, the replacement venue, and both the IDs and activity
focuses of preserved visits. The extra candidate is available only in this case's
own context. The two evening walks must still pass the general-activity checks.
The runner also checks that analysis explicitly declares the replacement period;
its expected venue IDs are used only for evaluation, never as generation input.
The replacement fixture includes a nearby museum, a distant museum and a nearby
park. Independent criteria check the parsed type and nearby flag, and the output
distance against a reference ID and radius stored in the corpus. These expected
conditions are never passed to analysis or generation. Runtime and evaluation
check the nearby policy separately rather than trusting the model's description.
A fourth, one-turn case `tokyo_add_second_afternoon` adds an explicitly named
museum to the existing second-afternoon visit. Independent expectations check the
parsed addition name and scope, full updated required-place list, both old and new
IDs and focuses in the target period, and all other visits and walks. It also
checks that generation was skipped. A nullable expected addition focus means no
separate type requirement on analysis: a venue name alone does not require that
field to be filled. A non-null expected focus is checked strictly. The final
appended visits must still have the expected `museum` focus regardless of the
analysis field. These expectations are evaluation-only;
the application receives actual analysis and prior state, without golden values.

A fifth, one-turn case `tokyo_remove_second_afternoon` starts with two afternoon
museums and removes one explicitly named required venue. Independent criteria
check the parsed removal, the surviving visit and its focus, absence of the
removed ID throughout the itinerary, updated mandatory list, and all other visits
and walks. The first afternoon keeps its original `architecture` action. The
runner also requires generation to be skipped. These criteria are never passed
to the model. Run this single case with:

```powershell
python -m scripts.evaluate_routes --suite edits --live --case tokyo_remove_second_afternoon --repeat 1 --output evals/results/named-removal.json
```

Use a fresh output path for each run. PostgreSQL lifecycle tests cover
create → add a required visit → remove only that visit → reopen, including absent
deleted venues and atomic failure when the survivor cannot be confirmed.
No database migration, new dependency or Telegram response field is needed;
deploy the API with the updated analysis schema and runtime together.

A sixth case, `tokyo_move_second_afternoon`, transfers a named required museum
from the second afternoon to the first afternoon. Independent golden criteria
check both periods, a single occurrence of the moved ID, all retained actions
including the neighbor's `architecture` action, unchanged required places, both
walks and skipped generation. Evaluation-only day minimums require three visits
on the first day and one on the second. Runtime derives local counts from actual
activities and never receives these golden minimums.

```powershell
python -m scripts.evaluate_routes --suite edits --live --case tokyo_move_second_afternoon --repeat 1 --output evals/results/named-move.json
```

PostgreSQL lifecycle tests cover moving a required morning visit into the
existing afternoon, reopening the saved route, and atomic failure for a missing
venue, unavailable target hours, excessive distance and a full destination.
The internal analysis schema changes together with API runtime; no migration or
new public response field is needed. Deploy the API after CI and live evaluation.

All coordinates,
IDs, addresses, and opening hours are synthetic. Venue names are fixture labels,
not assertions about currently available museums.

Each turn receives the actual preferences and public plan from the preceding
successful turn. Expected intermediate values are never injected into the input.
Independent checks compare the analysis rest changes, merged rest preferences,
canonical reserved-rest activities, and preserved visits in their exact periods.
An all-days rule and equivalent day-specific rules are compared by effective
day/period scope; a specific change takes precedence over a general change.
The required-place preferences must remain intact unless the corpus explicitly
expects an updated list; subsequent turns use the actual previous list. Walk checks use non-empty
general activities, required substrings, and excluded substrings; they do not
establish semantic equivalence, calm pacing, or overall itinerary appeal.

The dialogue stops on its first failed criterion or service error. Reports retain
completed turns and the failed turn's available analysis and metadata. They include
actual input/output states, per-turn calls, safe numeric quota diagnostics, and
`planned_messages`. The rest cycles can run locally with three analysis calls
each; the replacement case needs analysis and generation, and the named-addition
case needs only analysis. Existing bounded retries
can increase these counts. The configured interval applies between
turns as well as between dialogues (65 seconds by default). As with other corpora,
only completed case results are written to disk; interruption mid-dialogue does
not provide resumable state. No database persistence or Telegram FSM is exercised.
This complements the existing PostgreSQL lifecycle tests and live bot checks.
Changes to this runner and corpus require no production service restart.

#### Conversational Intake Evaluation

Validate and list the separate intake corpus without model calls:

```bash
python -m scripts.evaluate_routes --suite intake
```

Run one conversation or the complete intake corpus against the analysis model:

```bash
python -m scripts.evaluate_routes --suite intake --live --case intake_dialogue_completion --repeat 1
python -m scripts.evaluate_routes --suite intake --live --case all --repeat 1 --output evals/results/intake-baseline.json
```

`evals/intake_cases.json` contains eight cases and eleven messages: complete
requests, an explicit required museum, collecting missing fields over three
turns, replacing interests and adding a required place, cancellation, history,
an unrelated question, and an instruction attempting to override extraction.
The tool calls the real `process_trip_message` service, including the analysis
LLM, strict validation, draft merge, readiness decision, and next question.
It does not generate itineraries or access Telegram, HTTP API, Redis, PostgreSQL,
Geoapify, or Google. Initial drafts and messages are fixed test data.

Each next turn receives the **actual** draft returned by the previous turn.
The runner never replaces it with the expected draft. It stops a case at the
first failed check or service error and continues with the next independent
case. Dialogues end when ready to generate or after a non-planning intent.
The default 65-second interval separates both cases and turns. The full corpus
takes roughly twelve minutes without provider retries; `--case ID` selects a
smaller run. Each repeat starts from a fresh initial draft.

Checks compare intent, all six draft fields, missing required fields, readiness,
and the deterministic next question. Text comparisons ignore case and whitespace;
required-place lists ignore order but retain duplicate counts. Selected cases
use required/excluded substrings for interests to allow different wording.
These simple checks do not establish semantic equivalence or comprehensive
prompt-injection protection; review the saved responses as well.

Reports include the corpus type, planned case/message counts, each attempted
turn's message, input draft, expected criteria, public response, and checks.
Latency/token/retry metadata covers the entire case, including pauses between
turns. Case latency therefore differs from a single-message API response time.
Completed cases are checkpointed; if interrupted during a multi-turn case,
that unfinished case is not saved. Corpus/code hashes and exit codes follow the
route evaluator above. Without `--suite`, existing route commands remain valid.
CI tests all three corpora with mocked provider responses and never runs live calls.

## Production AI Monitoring

`scripts/report_production.py` reads application logs from stdin and prints a JSON
report using only Python's standard library (host Python 3.10+). It does not load `.env`, call models,
or access application databases. It accepts ordinary application lines and Docker
Compose prefixes; Uvicorn access logs are ignored to prevent double counting.
Application timestamps are interpreted as UTC, as in the production containers.
Malformed or excessively nested event JSON is counted in `input.invalid_events`;
remaining records are still processed. The report marks `invalid_input` and the
CLI exits with code 2 without exporting the offending payload or a traceback.
Events outside the selected time window are ignored before JSON parsing.

Read a fresh 30-minute window manually on the VPS:

```bash
docker compose -f compose.yaml -f compose.prod.yaml --profile bot logs --no-color --since 30m api 2>&1 \
  | python3 scripts/report_production.py --window-minutes 30
```

The report separates final `POST /trip-intake`, `/trip-plan`, and `/trip-edit`
responses from individual LLM calls. It includes per-operation HTTP statuses and
p50/p95 latency, per-model attempt outcomes, retry calls, scheduled retry events,
and known token sums. Missing usage is counted explicitly; sums are not billing
estimates. Latency uses nearest-rank percentiles and includes failed attempts or
requests. These are technical reliability metrics, not an assessment of itinerary
appeal, correctness beyond existing validation, or successful Telegram delivery.

`scripts/monitor_production.sh` collects API logs with a 20-second timeout on each
existing five-minute timer run. It atomically saves the latest valid report as
`ai-report.json` in its private state directory (normally
`/var/lib/hankego-monitor`, file mode 0600). A collection or parsing failure keeps
the previous report and adds a monitoring error; check the report's UTC window
before treating it as current. Raw logs, prompts, response bodies, correlation IDs,
and provider request IDs are not copied into the report or notifications.

Defaults, configurable in the host's `.env` through systemd's `EnvironmentFile`:

- `HANKEGO_AI_WINDOW_MINUTES=30` (1–1440);
- `HANKEGO_AI_MIN_REQUESTS=5` (1–100000, separately for each operation);
- `HANKEGO_AI_MAX_SERVER_ERROR_PERCENT=50` (1–100).

The threshold is reached when an operation has at least five **2xx + 5xx** results
and at least half are 5xx within the rolling window. Unhandled request failures
count as 500. Expected 4xx responses, including validation, ownership, locks, and
local rate limits, are reported but excluded from this availability denominator.
An exhausted provider rate limit becomes 503 and is included. Successful intake
does not hide failed generation; an LLM attempt recovered by retry does not count
as a failed API request.

Low traffic is marked `insufficient_data`, not proof of availability, and does not
trigger a threshold alert. The existing monitor sends a problem notification on
the transition to failed and a recovery notification when all monitored conditions
clear. A rolling-window alert can clear as old failures expire, even without new
requests; recovery means the configured conditions cleared, not that the model
was actively retested. Collection spans current Compose containers and retained
Docker logs, not a durable cross-deployment metrics history.

For automation, `--check` returns 1 when an API threshold is reached; normal or
insufficient data returns 0. Invalid known events, input failures, or configuration
errors return 2. Without `--check`, a valid report returns 0 even when degraded.
`--api-prefix` supports a non-default API prefix. Health checks, backups, disk
checks, and notification deduplication continue in the same host monitor. No API
or bot restart is required to update these host-side scripts.

Tests cover real logger/middleware formats, recovered attempts, per-operation
thresholds, UTC boundaries, partial usage, malformed events, privacy, and CLI
exit codes. Linux CI also executes the monitor with fake Docker/system commands
and intercepted Telegram notifications, checking alert/recovery transitions and
failed report collection. These shell tests are skipped on Windows; they never
contact Docker, Telegram, or a production server.

## Security

- secrets are loaded from `.env`;
- `.env` is excluded from Git;
- internal endpoints are protected with an API key;
- user-provided data is not written to application logs;
- incoming data is validated with strict Pydantic schemas;
- unknown request fields are rejected;
- itinerary generation is protected by rate limiting and Redis locks;
- itineraries can only be viewed, edited, or deleted by their owners;
- the readiness endpoint verifies PostgreSQL and Redis availability.

## Roadmap

- enrichment of verified places with official references, prices, and schedules where reliable sources provide them;
- durable production metrics history and alert calibration as traffic grows;
- broader Telegram dialogue and live evaluation scenarios;
- web interface using the existing FastAPI backend;
- support for additional LLM providers.

## License

This project is licensed under the MIT License.

The bilingual move case `tokyo_move_bilingual_second_afternoon` uses a saved
`Tokyo Station Gallery (東京ステーションギャラリー)` caption and an English-only
instruction. Move explicitness is checked against the full known names of the
uniquely resolved saved visit, rather than the model's chosen display variant.
Partial venue names, absent names and ambiguous source visits remain invalid.
The evaluation resolves exact context aliases to independent expected place IDs.

```bash
python -m scripts.evaluate_routes --suite edits --live --case tokyo_move_bilingual_second_afternoon --repeat 1 --output evals/results/bilingual-move.json
```

Strict named addition validation distinguishes `addition_not_explicit` when the returned
addition name is absent from the instruction, or `addition_not_required` when
an explicitly named addition is missing from the returned required-place list.
Explicitness is checked first if both conditions fail. These are fixed safe
codes; rejected replies and place names are not added to logs or eval errors.
The legacy combined code remains accepted when sanitizing older diagnostics.
This changes diagnostics only; invalid additions still fail before mutation.

Explicit named additions now complete the required-place list in application
code after semantic checks. An otherwise valid reply may retain the old list
and either change flag; the app appends only explicitly requested addition
names and sets the flag. Existing required-place changes, duplicate names,
out-of-range days and undeclared changes are still validated before completion.
The completed analysis is revalidated with Pydantic (including the five-place
limit) and the strict semantic validator. Invalid additions never reach storage.
Both already-complete and incomplete replies use the same local add path.
No schema, dependency, database migration or public API changes are needed.

Named additions consume the exact service placeholder `Свободное время.` in
their target period before capacity is checked, including legacy periods that
already contain the added visit. Other general activities and explicit rest
remain protected. The `tokyo_add_after_free_time` live edit case independently
checks that the placeholder is absent after adding a concrete visit.

Edit schema diagnostics now distinguish `generation_required_interests`,
`generation_required_replacements`, and `generation_required_required_places`.
They indicate which field conflicts with a disabled generation mode. If multiple
conditions fail, precedence is interests, replacements, then required places;
the existing generation/scope mismatch check still runs first. Validation
acceptance and the provider JSON Schema remain unchanged. The old combined
`generation_required` code remains recognized when sanitizing older reports.
Only fixed diagnostic codes are logged; rejected inputs and replies remain private.

The edit analyzer distinguishes trip-wide interests from changes limited to a
particular day or period. Rest, a quiet walk, and preserving visits do not by
themselves rewrite global interests. An explicit trip-wide switch (for example,
museums to parks) still changes interests and requires regeneration; mixed
instructions may change both interests and rest rules. Contradictory model
replies remain rejected by the strict schema without automatic flag resets.
The rest edit evaluation cycles now independently require unchanged interests
and verify the merged preferences. This prompt change needs a live evaluation;
mocked HTTP tests validate the contract and application behavior only.

The trip-edit analyzer now consumes one of its existing two analysis attempts
when the provider returns HTTP 400 classified as `structured_output_validation`.
It waits two seconds and appends the existing edit-analysis correction prompt.
A second structured-output failure is returned without a third analysis attempt.
Schema and semantic failures share this same budget. The existing bounded 429
provider retry policy is unchanged; other HTTP errors are not retried by this
new path. Successful replies still undergo strict Pydantic and semantic checks.
The existing generator uses the same renamed retry-log helper and delay constant;
its behavior is unchanged. No raw provider reply is logged or added to the prompt.

### Telegram message splitting

Long itinerary lines are split into bounded message fragments instead of bypassing
the 3,800-character chunk limit. Ordinary lines retain line-boundary splitting;
nonpositive limits are rejected. Transport-independent tests cover long Latin,
Japanese and emoji text. Deploy this change by rebuilding the bot only.
