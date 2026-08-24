# BUILD_SPEC — 棒壘聯盟成績管理系統

> Executable technical specification. Build phase by phase and do not advance until the current phase DoD passes.
> Business intent comes from `棒壘聯盟成績管理系統規格書.md`; visual rules come from `DESIGN_SPEC.md`.
> If documents conflict, stop and update the documents first. Do not silently choose one.

- Version: 2.0
- Date: 2026-08-24
- Status: implementation-ready after the Open Items in §10 are confirmed
- Entry model: single-game aggregate, not play-by-play
- Clients: responsive Web (score entry + full features); **mobile via installable PWA (view-only)**. Native app deferred.
- v1.8 decisions: one global account may join multiple leagues; Boxscore extra-base-hit notes show player/count only
- v1.9: per-player fielding **errors (E)** restored to the batting line (the JP Match Data sheet records 失策 per player); concrete free-tier deployment guidance retained in `DEPLOY.md`
- v2.0 (client decision): **mobile ships as a PWA, not a native app** — building and maintaining React Native/Expo was judged too resource-heavy for now. Players view stats in the browser and may add the app to their home screen. Native iOS/Android remains a future option and must reuse the same API, `/shared` types, and design tokens so it is additive, not a rewrite. DESIGN_SPEC v1.3 (「清晨球場」light theme) is now the authoritative visual spec.

---

## 0. Build rules

1. Build Phase 0 through Phase 9 in order.
2. Every formula, endpoint, authorization rule, tenant boundary, and lifecycle transition requires an automated test.
3. Use the Golden Dataset in §9 as the authoritative acceptance fixture.
4. Never add a stat or infer play-by-play detail that is not captured by this aggregate-entry model.
5. All user-facing text is Traditional Chinese; API and DB keys remain English.
6. Any unconfirmed business choice is `TODO(confirm)` and must not be hidden in code.

## 1. Architecture

### 1.1 Fixed stack

- Backend: Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2
- Database: PostgreSQL 15+
- Auth: short-lived JWT access token + rotating refresh tokens; bcrypt password hashes; server-side RBAC
- Frontend / PWA: React 18, Vite, TypeScript, TanStack Query, responsive CSS, Web App Manifest, Service Worker. **One responsive codebase serves desktop (full features incl. score entry) and mobile (view-only, installable).**
- Excel: openpyxl; pandas optional
- Storage: `StorageBackend` abstraction; local in development, S3-compatible in hosted environments
- Report image: Playwright/headless Chromium renders an exact HTML/CSS scoreboard to PNG
- Tests: pytest/httpx/pytest-asyncio; Vitest/React Testing Library; Playwright for critical E2E paths

**Client split.** Players need to check their stats anywhere; for the first release this is served by an **installable PWA** rather than a native app (resource decision, v2.0). Score entry and roster administration exist **only at desktop widths** — at mobile widths those routes are not registered at all, not merely hidden with CSS. Mobile provides leaderboards, player records, boxscore, game reports, media upload, and own-avatar update. A native app may follow later and must reuse the same API, shared types, and design tokens.

### 1.2 Repository

```text
/backend
  /app/api
  /app/core
  /app/models
  /app/schemas
  /app/services
  /app/migrations
  /tests
/frontend
  /src/api
  /src/components
  /src/pages
  /src/i18n
  /src/pwa           # manifest, service worker, install/offline handling
/shared
  /src/api-types
  /src/stat-labels
  /src/design-tokens
/fixtures/golden
/docker
README.md
```

### 1.3 Environment and deployment

- Local: Docker Compose with PostgreSQL, backend, frontend.
- UAT (free-tier demo for client testing): managed PostgreSQL + object storage, containerized FastAPI, static frontend hosting. **Concrete step-by-step setup lives in `DEPLOY.md`** (currently Supabase + Render + Vercel, chosen because they are the remaining real free tiers). Known constraints to expect: free Postgres projects auto-pause when idle; free web services sleep and cold-start in ~30–50s; headless Chromium for report PNGs is memory-heavy on a free instance, so render lazily and cache.
- Production: same code and migrations; only environment variables change. Data migrates by `pg_dump`/`pg_restore` (standard Postgres both ends).
- Do not implement different authentication providers for local/UAT/production.
- Provider prices and free-tier limits are time-sensitive; re-verify `DEPLOY.md` before deploying.
- Required variables: `DATABASE_URL`, `JWT_SECRET`, token TTLs, `CORS_ORIGINS`, storage settings, public app/API URLs, super-admin bootstrap credentials.
- Produce `.env.example` (backend + frontend), plus deploy config for the chosen hosts, referencing env vars only.
- CI runs migrations on a disposable DB, pytest, Vitest, lint/type checks, and Golden Dataset E2E.

## 2. Identity, roles, and tenancy

### 2.1 Identity model

- `users` is a global login identity. Email is globally unique.
- One user may have memberships in multiple leagues.
- `league_memberships` stores role and optional team scope inside each league.
- Login returns available memberships. `POST /auth/context` selects a league and returns a scoped access token containing `user_id`, `membership_id`, `league_id`, and `role`.
- A system administrator is represented by `users.is_super_admin`; a super-admin token has no active league.
- Switching league context always issues a new scoped access token.

### 2.2 Roles

| Role | Scope | Mutations |
|---|---|---|
| System Admin | Global | Create/suspend leagues; invite first Admin |
| Admin | One league | Accounts, seasons, teams, rosters, games, scores, reports, media moderation, settings |
| Power User | One team | View + media upload only |
| User | One league/self | View + media upload + own avatar only |

Roster mutation remains Admin-only and direct. There is no roster request/approval workflow.

### 2.3 Tenancy requirements

- Every business entity except global `users`, auth tokens, and player person/profile data carries `league_id`.
- Every league-scoped query derives `league_id` from the token; clients cannot override it.
- Cross-league resources return 404, not 403.
- Composite foreign keys enforce same-league references among season, team, roster, game, lineup, stats, media, and report rows.
- Service validation additionally verifies that game teams are valid, MVP belongs to one of the game teams, and lineup/pitcher registrations are eligible for the game date.

## 3. Data model — normative DDL

> Alembic migrations must implement this model. All timestamps are UTC `TIMESTAMPTZ`. IP is stored as integer outs. Rate stats are computed, never stored.

```sql
CREATE EXTENSION IF NOT EXISTS citext;

CREATE TYPE entity_status AS ENUM ('active','inactive');
CREATE TYPE sport_type AS ENUM ('baseball','softball');
CREATE TYPE membership_role AS ENUM ('admin','power','user');
CREATE TYPE game_status AS ENUM ('scheduled','in_progress','final','reopened','postponed','cancelled','void');
CREATE TYPE game_kind AS ENUM ('regular','playoff','exhibition');
CREATE TYPE end_reason_type AS ENUM ('time_limit','mercy','forfeit','weather','other');
CREATE TYPE media_type AS ENUM ('photo','video','link');
CREATE TYPE account_token_purpose AS ENUM ('activation','invitation','password_reset');

CREATE TABLE leagues (
  id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  slug TEXT UNIQUE NOT NULL,
  sport sport_type NOT NULL,
  innings_per_game SMALLINT NOT NULL CHECK (innings_per_game BETWEEN 1 AND 20),
  logo_url TEXT,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE positions (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL REFERENCES leagues(id),
  code TEXT NOT NULL,
  name_zh TEXT NOT NULL,
  sort_order SMALLINT NOT NULL DEFAULT 0,
  is_custom BOOLEAN NOT NULL DEFAULT false,
  status entity_status NOT NULL DEFAULT 'active',
  UNIQUE (league_id, code),
  UNIQUE (league_id, id)
);

CREATE TABLE users (
  id BIGSERIAL PRIMARY KEY,
  email CITEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  display_name TEXT NOT NULL,
  is_super_admin BOOLEAN NOT NULL DEFAULT false,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE seasons (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL REFERENCES leagues(id),
  year INT NOT NULL,
  name TEXT NOT NULL,
  pa_qualifier_factor NUMERIC(4,2) NOT NULL DEFAULT 2.00 CHECK (pa_qualifier_factor >= 0),
  ip_qualifier_factor NUMERIC(4,2) NOT NULL DEFAULT 1.00 CHECK (ip_qualifier_factor >= 0),
  is_current BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, year, name),
  UNIQUE (league_id, id)
);
CREATE UNIQUE INDEX ux_current_season ON seasons(league_id) WHERE is_current;

CREATE TABLE teams (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL REFERENCES leagues(id),
  name TEXT NOT NULL,
  division TEXT,
  logo_url TEXT,
  founded_on DATE,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, name),
  UNIQUE (league_id, id)
);

CREATE TABLE league_memberships (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL REFERENCES leagues(id),
  user_id BIGINT NOT NULL REFERENCES users(id),
  role membership_role NOT NULL,
  team_id BIGINT,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, user_id),
  UNIQUE (league_id, id),
  FOREIGN KEY (league_id, team_id) REFERENCES teams(league_id, id),
  CHECK ((role = 'power' AND team_id IS NOT NULL) OR role <> 'power')
);

CREATE TABLE players (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT UNIQUE REFERENCES users(id),
  name TEXT NOT NULL,
  contact_email CITEXT,
  phone TEXT,
  birthdate DATE,
  bats CHAR(1) CHECK (bats IN ('R','L','S')),
  throws CHAR(1) CHECK (throws IN ('R','L')),
  photo_url TEXT,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE league_players (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL REFERENCES leagues(id),
  player_id BIGINT NOT NULL REFERENCES players(id),
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, player_id),
  UNIQUE (league_id, id)
);

CREATE TABLE season_rosters (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  season_id BIGINT NOT NULL,
  team_id BIGINT NOT NULL,
  league_player_id BIGINT NOT NULL,
  number SMALLINT NOT NULL CHECK (number BETWEEN 0 AND 99),
  status entity_status NOT NULL DEFAULT 'active',
  valid_from DATE,
  valid_to DATE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, id),
  UNIQUE (league_id, id, team_id),
  FOREIGN KEY (league_id, season_id) REFERENCES seasons(league_id, id),
  FOREIGN KEY (league_id, team_id) REFERENCES teams(league_id, id),
  FOREIGN KEY (league_id, league_player_id) REFERENCES league_players(league_id, id),
  CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE UNIQUE INDEX ux_active_roster_number
  ON season_rosters(season_id, team_id, number) WHERE status='active';
CREATE UNIQUE INDEX ux_active_player_team
  ON season_rosters(season_id, league_player_id) WHERE status='active';

CREATE TABLE roster_positions (
  league_id BIGINT NOT NULL,
  roster_id BIGINT NOT NULL,
  position_id BIGINT NOT NULL,
  PRIMARY KEY (roster_id, position_id),
  FOREIGN KEY (league_id, roster_id) REFERENCES season_rosters(league_id, id) ON DELETE CASCADE,
  FOREIGN KEY (league_id, position_id) REFERENCES positions(league_id, id)
);

CREATE TABLE games (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  season_id BIGINT NOT NULL,
  game_date DATE NOT NULL,
  start_time TIME,
  venue TEXT,
  game_type game_kind NOT NULL DEFAULT 'regular',
  home_team_id BIGINT NOT NULL,
  away_team_id BIGINT NOT NULL,
  status game_status NOT NULL DEFAULT 'scheduled',
  ended_early BOOLEAN NOT NULL DEFAULT false,
  end_reason end_reason_type,
  code TEXT,
  mvp_roster_id BIGINT,
  data_version INT NOT NULL DEFAULT 0 CHECK (data_version >= 0),
  reopen_reason TEXT,
  finalized_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, id),
  FOREIGN KEY (league_id, season_id) REFERENCES seasons(league_id, id),
  FOREIGN KEY (league_id, home_team_id) REFERENCES teams(league_id, id),
  FOREIGN KEY (league_id, away_team_id) REFERENCES teams(league_id, id),
  FOREIGN KEY (league_id, mvp_roster_id) REFERENCES season_rosters(league_id, id),
  CHECK (home_team_id <> away_team_id),
  CHECK ((ended_early AND end_reason IS NOT NULL) OR (NOT ended_early AND end_reason IS NULL))
);

CREATE TABLE game_innings (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL,
  inning_no SMALLINT NOT NULL CHECK (inning_no > 0),
  away_runs SMALLINT NOT NULL CHECK (away_runs >= 0),
  home_runs SMALLINT CHECK (home_runs >= 0), -- NULL = bottom half not played
  UNIQUE (game_id, inning_no),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id) ON DELETE CASCADE
);

CREATE TABLE game_team_totals (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL,
  team_id BIGINT NOT NULL,
  errors SMALLINT NOT NULL DEFAULT 0 CHECK (errors >= 0),
  lob SMALLINT CHECK (lob >= 0),
  UNIQUE (game_id, team_id),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id) ON DELETE CASCADE,
  FOREIGN KEY (league_id, team_id) REFERENCES teams(league_id, id)
);

CREATE TABLE game_lineups (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL,
  team_id BIGINT NOT NULL,
  roster_id BIGINT NOT NULL,
  bat_order SMALLINT NOT NULL CHECK (bat_order > 0),
  sub_index SMALLINT NOT NULL DEFAULT 0 CHECK (sub_index >= 0),
  is_pinch BOOLEAN NOT NULL DEFAULT false,
  number_snapshot SMALLINT NOT NULL CHECK (number_snapshot BETWEEN 0 AND 99),
  position_id BIGINT,
  UNIQUE (game_id, team_id, bat_order, sub_index),
  UNIQUE (league_id, id),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id) ON DELETE CASCADE,
  FOREIGN KEY (league_id, team_id) REFERENCES teams(league_id, id),
  FOREIGN KEY (league_id, roster_id, team_id) REFERENCES season_rosters(league_id, id, team_id),
  FOREIGN KEY (league_id, position_id) REFERENCES positions(league_id, id)
);

CREATE TABLE batting_lines (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  lineup_id BIGINT NOT NULL,
  ab SMALLINT NOT NULL DEFAULT 0,
  bb SMALLINT NOT NULL DEFAULT 0,
  hp SMALLINT NOT NULL DEFAULT 0,
  sh SMALLINT NOT NULL DEFAULT 0,
  sf SMALLINT NOT NULL DEFAULT 0,
  pa SMALLINT GENERATED ALWAYS AS (ab + bb + hp + sh + sf) STORED,
  r SMALLINT NOT NULL DEFAULT 0,
  h SMALLINT NOT NULL DEFAULT 0,
  b2 SMALLINT NOT NULL DEFAULT 0,
  b3 SMALLINT NOT NULL DEFAULT 0,
  hr SMALLINT NOT NULL DEFAULT 0,
  rbi SMALLINT NOT NULL DEFAULT 0,
  so SMALLINT NOT NULL DEFAULT 0,
  sb SMALLINT NOT NULL DEFAULT 0,
  cs SMALLINT NOT NULL DEFAULT 0,
  gidp SMALLINT NOT NULL DEFAULT 0,
  e SMALLINT NOT NULL DEFAULT 0,   -- 失策: per-player fielding errors (JP Match Data sheet records this per player; v1.9 reinstated)
  UNIQUE (lineup_id),
  FOREIGN KEY (league_id, lineup_id) REFERENCES game_lineups(league_id, id) ON DELETE CASCADE,
  CHECK (h >= b2 + b3 + hr),
  CHECK (ab >= 0 AND bb >= 0 AND hp >= 0 AND sh >= 0 AND sf >= 0 AND r >= 0 AND h >= 0
     AND b2 >= 0 AND b3 >= 0 AND hr >= 0 AND rbi >= 0 AND so >= 0 AND sb >= 0 AND cs >= 0 AND gidp >= 0 AND e >= 0)
);

CREATE TABLE pitching_lines (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL,
  team_id BIGINT NOT NULL,
  roster_id BIGINT NOT NULL,
  seq SMALLINT NOT NULL CHECK (seq > 0),
  outs SMALLINT NOT NULL DEFAULT 0,
  np SMALLINT NOT NULL DEFAULT 0,
  bf SMALLINT NOT NULL DEFAULT 0,
  ab SMALLINT NOT NULL DEFAULT 0,
  h SMALLINT NOT NULL DEFAULT 0,
  hr SMALLINT NOT NULL DEFAULT 0,
  bb SMALLINT NOT NULL DEFAULT 0,
  hp SMALLINT NOT NULL DEFAULT 0,
  so SMALLINT NOT NULL DEFAULT 0,
  r SMALLINT NOT NULL DEFAULT 0,
  er SMALLINT NOT NULL DEFAULT 0,
  wp SMALLINT NOT NULL DEFAULT 0,
  gs BOOLEAN NOT NULL DEFAULT false,
  cg BOOLEAN NOT NULL DEFAULT false,
  sho BOOLEAN NOT NULL DEFAULT false,
  is_win BOOLEAN NOT NULL DEFAULT false,
  is_loss BOOLEAN NOT NULL DEFAULT false,
  is_save BOOLEAN NOT NULL DEFAULT false,
  is_hold BOOLEAN NOT NULL DEFAULT false,
  is_blown_save BOOLEAN NOT NULL DEFAULT false,
  is_save_opportunity BOOLEAN NOT NULL DEFAULT false,
  UNIQUE (game_id, roster_id, seq),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id) ON DELETE CASCADE,
  FOREIGN KEY (league_id, team_id) REFERENCES teams(league_id, id),
  FOREIGN KEY (league_id, roster_id, team_id) REFERENCES season_rosters(league_id, id, team_id),
  CHECK (er <= r),
  CHECK (outs >= 0 AND np >= 0 AND bf >= 0 AND ab >= 0 AND h >= 0 AND hr >= 0
     AND bb >= 0 AND hp >= 0 AND so >= 0 AND r >= 0 AND er >= 0 AND wp >= 0)
);

CREATE TABLE media (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL,
  tagged_league_player_id BIGINT,
  uploader_id BIGINT NOT NULL REFERENCES users(id),
  type media_type NOT NULL,
  url TEXT NOT NULL,
  status entity_status NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (league_id, id),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id),
  FOREIGN KEY (league_id, tagged_league_player_id) REFERENCES league_players(league_id, id)
);

CREATE TABLE reports (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT NOT NULL,
  game_id BIGINT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  content TEXT,
  cover_media_id BIGINT,
  author_id BIGINT NOT NULL REFERENCES users(id),
  template_version TEXT NOT NULL DEFAULT '1',
  published_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (league_id, game_id) REFERENCES games(league_id, id),
  FOREIGN KEY (league_id, cover_media_id) REFERENCES media(league_id, id)
);

CREATE TABLE audit_logs (
  id BIGSERIAL PRIMARY KEY,
  league_id BIGINT REFERENCES leagues(id),
  entity TEXT NOT NULL,
  entity_id BIGINT NOT NULL,
  action TEXT NOT NULL,
  reason TEXT,
  before JSONB,
  after JSONB,
  actor_id BIGINT REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE refresh_tokens (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id),
  token_hash TEXT UNIQUE NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ,
  replaced_by BIGINT REFERENCES refresh_tokens(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE account_tokens (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  email CITEXT NOT NULL,
  purpose account_token_purpose NOT NULL,
  token_hash TEXT UNIQUE NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_memberships_user ON league_memberships(user_id, status);
CREATE INDEX idx_rosters_season_team ON season_rosters(season_id, team_id, status);
CREATE INDEX idx_games_league_status ON games(league_id, status);
CREATE INDEX idx_games_season_status ON games(season_id, status);
CREATE INDEX idx_lineups_game_team ON game_lineups(game_id, team_id);
CREATE INDEX idx_pitching_game_team ON pitching_lines(game_id, team_id);
CREATE INDEX idx_audit_league_entity ON audit_logs(league_id, entity, entity_id, created_at);
```

Service rules not fully expressible by these FKs:

- Game team must be active and valid for the selected season.
- `game_team_totals.team_id` must be the game's home or away team.
- MVP must be an eligible roster member from either game team.
- Lineup and pitching registrations must belong to the game's season and be eligible on `game_date`.
- Report cover media must belong to the same game.
- A final non-tie game has at most one winner and one loser; a tie has neither.
- Same player may hold both `is_blown_save` and a later win/loss; therefore decision flags are independent.

### 3.1 Historical and aggregation rules

- Game stats reference roster/game snapshots, never a player's current team.
- Final and only final games count in leaderboards.
- MVP uses ordinary SQL views plus indexes. Do not refresh an entire materialized view inside finalize.
- If measured P95 exceeds the target, add transactionally updated aggregate tables; do not introduce scheduled eventual consistency without a product decision.
- Team games for qualification count final regular/playoff games for the same season/team; exhibition games are excluded by default.

## 4. Computation and validation

### 4.1 Formulas

Return `null` for division by zero and display `—`. Sort by raw values, not formatted values. Use explicit decimal rounding: rates 3 decimals; ERA/WHIP 2 decimals.

| Stat | Formula |
|---|---|
| PA | `ab + bb + hp + sh + sf` generated by DB |
| AVG | `h / ab` |
| OBP | `(h + bb + hp) / (ab + bb + hp + sf)` |
| SLG | `((h-b2-b3-hr) + 2*b2 + 3*b3 + 4*hr) / ab` |
| OPS | `obp + slg` |
| ERA | `er * league.innings_per_game * 3 / outs` |
| WHIP | `(bb + h) * 3 / outs` |
| OppAVG | `pitching.h / pitching.ab` |
| Qualified batting | `pa >= ceil(team_final_games * pa_factor)` |
| Qualified pitching | `outs >= ceil(team_final_games * ip_factor * 3)` |

Leaderboard tie method is SQL `RANK` (1,1,3). Use a stable secondary order of player display name and id, but do not break the shared displayed rank.

### 4.2 IP helpers

- `outs_to_ip_str(13) = "4.1"`
- `outs_to_ip_str(14) = "4.2"`
- `outs_to_ip_str(21) = "7.0"`
- `outs_to_ip_str(22) = "7.1"`
- `outs_to_ip_str(23) = "7.2"`
- `ip_str_to_outs("4.1") = 13`; `ip_str_to_outs("4.2") = 14`
- Reject fractional parts other than `.0`, `.1`, `.2`.
- Round-trip must pass for outs 0 through 90.

### 4.3 Innings and early endings

- `game_innings` has one row per inning. `home_runs=NULL` means the bottom half was not played; `0` means it was played with no run.
- `actual_innings` is the highest `inning_no` row, including a final inning whose home half is null.
- Fewer than regulation innings is valid only when finalization records `ended_early=true` and an end reason.
- More than regulation innings is a valid extra-inning game and does not set `ended_early`.
- A time-limit tie is valid. Reports must omit winner/loser and winning/losing pitchers in a tie.
- Never compare pitching outs to regulation innings. ERA always uses the league regulation constant.

### 4.4 Finalization checks

Draft saves are not blocked by cross-team mismatches. Impossible row values are rejected by DB constraints. Finalization runs these four checks in both directions:

1. Batting H equals opponent pitching H.
2. Batting R equals opponent pitching R and team inning-run total.
3. Batting SO equals opponent pitching SO.
4. Batting BB+HP equals opponent pitching BB+HP.

A fifth advisory check covers errors (v1.9): sum of a team's per-player `batting_lines.e` should equal that team's `game_team_totals.errors`. Per-player E feeds individual fielding records; team E feeds the boxscore/line-score E column and the report PNG. If a league only tracks team-level errors, per-player E may be left 0 and this check is skipped rather than warned.

Response shape: `{name, ok, detail}` with a Chinese gap explanation. If warnings exist, the first finalize call returns `needs_confirmation=true` and does not transition. A second call with the same `data_version` and `force=true` finalizes. This is confirmation, not an unresolvable block.

Finalize is transactional for game state, version, audit, and any synchronous aggregates. Expensive report-image generation happens after commit. Repeated finalize with the same idempotency key returns the same result.

### 4.5 Reopen and correction

- A final game cannot be edited directly.
- `POST /games/{id}/reopen` requires Admin and a non-empty reason; status becomes `reopened`.
- Re-finalize increments `data_version`, reruns checks, records audit before/after, rebuilds report draft, and invalidates cached report images.
- `void` excludes the game from leaderboards but preserves data and audit history.
- Whole-team score PUTs require `If-Match`/`data_version`; stale writes return 409.

### 4.6 Chinese labels

Keep authoritative short/full labels in `/shared/src/stat-labels`. No bare English stat abbreviation appears in the UI. The API may use `pa`, `ab`, `hr`, etc.

### 4.7 Auto report and image

`build_report_draft(game_id)` is deterministic and template-based. It derives score, W/L, hold/save, multi-hit batters, HR counts, MVP, and notable pitching totals. It does not invent inning/out details.

The scoreboard columns are defined as:

- R = runs
- H = hits
- B = batting walks (BB)
- K = batting strikeouts (SO)
- E = team errors from `game_team_totals`

`render_report_png(game_id, variant="template")` renders exact DB values through HTML/CSS + Playwright. Cache key is `(game_id, data_version, template_version, variant)`. AI background is future/optional and never renders text or numbers.

## 5. Roster import and score-entry UX

### 5.1 Excel roster import

- Sheet name: `roster`
- Columns: `number, name, positions, bats_throws, email, phone, birthdate`
- Only name and number are required.
- Position codes must exist in the active league position list.
- Flow: upload → validate → preview all rows/errors → confirm → commit.
- `append` adds/updates specified active registrations.
- `replace` applies only to the selected season/team, requires confirmation, and soft-deactivates existing registrations not present in the file. It never deletes player identity, linked user, or historical stats.
- Duplicate active number or duplicate active player within a season fails atomically.

### 5.2 Two-step score entry

Step 1 builds the game lineup from the selected season roster:

- Bat order auto-numbers and supports 15+ slots.
- `+代打` appends a row using the same order with increasing `sub_index`.
- Entering jersey number resolves the season roster and shows player name read-only.
- Position is selected by `position_id`; no free text.
- The saved lineup snapshots team, number, order, and position.

Step 2 enters aggregate batting/pitching counts:

- Batting fields: AB, BB, HP, SH, SF, R, H, 2B, 3B, HR, RBI, SO, SB, CS, GIDP, E (per-player 失策, v1.9). PA is read-only/generated.
- Team totals: E required (drives the boxscore/PNG E column); LOB optional. Per-player E is optional — leagues tracking only team errors leave it 0.
- Pitching decision markers are independent flags: win, loss, save, hold, blown save, save opportunity.
- Keyboard Tab/arrows, row copy, draft autosave, clear dirty/saved state, and 409 conflict recovery are required.
- Mobile width does not expose score entry.

## 6. REST API `/api/v1`

Error shape: `{"detail":"...","code":"...","field_errors":[]}`. List shape: `{"items":[],"total":0,"limit":50,"offset":0}`. All list sort fields are whitelisted.

### 6.1 Authentication and membership

```text
POST /auth/login                 -> tokens + memberships
POST /auth/context               {league_id} -> scoped access token
POST /auth/refresh               rotating refresh token
POST /auth/logout                revoke refresh-token family
POST /auth/forgot-password
POST /auth/reset-password
POST /auth/activate
GET  /me                         user + active membership + memberships
```

### 6.2 System and league administration

```text
GET    /admin/leagues
POST   /admin/leagues            super-admin; seeds positions
PATCH  /admin/leagues/{id}
POST   /admin/leagues/{id}/admins invitation for first admin

GET    /memberships              admin
POST   /memberships/invitations  admin
PATCH  /memberships/{id}         admin; role/team/status
GET    /seasons
POST   /seasons                  admin
PATCH  /seasons/{id}             admin
POST   /seasons/{id}/make-current admin
GET    /positions
POST   /positions                admin; custom position
PATCH  /positions/{id}           admin; custom only
DELETE /positions/{id}           admin; soft-deactivate custom only
```

### 6.3 Teams, players, and rosters

```text
GET/POST       /teams
GET/PATCH      /teams/{id}
GET            /teams/{id}/roster?season_id=
POST           /teams/{id}/roster             admin
PATCH/DELETE   /rosters/{id}                   admin; delete=soft deactivate
POST           /teams/{id}/roster/import       preview/commit contract
GET            /teams/{id}/roster/template.xlsx
GET/PATCH      /players/{id}                   admin
PATCH          /players/{id}/photo             owner|admin
POST           /players/{id}/link-user         admin
DELETE         /players/{id}/link-user         admin
```

### 6.4 Games and scoring

```text
GET/POST       /games
GET/PATCH      /games/{id}
PUT            /games/{id}/innings
PUT            /games/{id}/team-totals
PUT            /games/{id}/lineups/{team_id}
PUT            /games/{id}/batting/{team_id}
PUT            /games/{id}/pitching/{team_id}
POST           /games/{id}/validate
POST           /games/{id}/finalize           {force,data_version}; Idempotency-Key required
POST           /games/{id}/reopen             {reason,data_version}
POST           /games/{id}/void               {reason,data_version}
GET            /games/{id}/boxscore
```

All PUT/PATCH score endpoints require current `data_version`. `final` games reject them until reopened.

### 6.5 Records and export

```text
GET /leaderboards/batting?season_id=&team_id=&game_kind=&date_from=&date_to=&position_id=&sort=&order=&qualified=&limit=&offset=
GET /leaderboards/pitching?season_id=&team_id=&game_kind=&date_from=&date_to=&sort=&order=&qualified=&limit=&offset=
GET /players/{id}/stats?season_id=
GET /players/{id}/gamelog?season_id=
GET /teams/{id}/stats?season_id=
GET /exports/leaderboards.xlsx
GET /games/{id}/boxscore.xlsx
```

### 6.6 Reports and media

```text
GET  /games/{id}/report/draft            admin; final game only
PUT  /games/{id}/report                  admin; create/update/publish
GET  /games/{id}/report
GET  /games/{id}/report/image?variant=template
POST /games/{id}/media                   photo or external video link
GET  /games/{id}/media
DELETE /media/{id}                       uploader|admin; soft delete
POST /media/{id}/hide                    admin
```

Template image generation is rate-limited and cached. AI variant is not enabled in MVP.

### 6.7 Boxscore contract

The response includes game metadata/version/status, normalized inning rows, R/H/E totals, optional LOB, both lineup/batting tables, aggregate batting notes, pitching tables, MVP, media, and published report link.

Example batting note:

```json
{"hr":[{"player_id":42,"name":"陳大明","count":2}],"b2":[],"b3":[],"sb":[]}
```

No note contains inning number or out count because those events are not entered.

## 7. Phased implementation

### Phase 0 — Scaffold, CI, design foundations

- Repo, Docker, health/readiness, Alembic, env examples, CI.
- Platform-neutral design tokens and Chinese label map exist before UI work.
- DoD: clean clone boots; CI green; no hardcoded secrets/URLs.

### Phase 1 — Schema and Golden Dataset skeleton

- Implement §3 DDL and migrations, including composite FKs and partial unique indexes.
- Seed two leagues, seasons, teams, users with multi-league memberships, rosters, and positions.
- DoD: downgrade/upgrade clean; tenant-invalid FKs and negative stats fail; seed idempotent.

### Phase 1.5 — Auth, System Admin, tenancy

- Login/context switch/refresh/logout, bootstrap, league/membership APIs.
- Tests: one user switches between league A and B; scoped tokens see only their active league; forged cross-league read/write is 404; suspended membership/token cannot access.
- DoD: team/player/game/leaderboard cross-tenant read and write tests pass.

### Phase 2 — Seasons, teams, players, rosters, Excel

- CRUD, linking, season roster snapshots, positions, import preview/commit/replace.
- Tests include same player in two leagues, next-season transfer, reused number after inactive roster, replace preserving history.
- DoD: historical team attribution remains unchanged after transfer.

### Phase 3 — Score backend and lifecycle

- Game/inning/team-total/lineup/batting/pitching APIs, formulas, four checks, finalize/reopen/void, optimistic concurrency.
- Tests: 7-inning normal, 5-inning time limit, no bottom half, extra innings, tie, walk-off, 15-player lineup, stale write, force finalize, correction and re-finalize.
- DoD: all formula/check pass+fail tests green; finalize transactional/idempotent.

### Phase 4 — Web vertical slice and Boxscore

- Create game → two-step entry → validate → confirm finalize → Chinese Boxscore.
- Boxscore notes show counts only; printable light stylesheet and shareable authenticated URL.
- DoD: scorer completes Golden Dataset game without leaving keyboard; mobile width cannot enter scores.

### Phase 5 — Auto report and exact PNG

- Deterministic report draft and template PNG with cache/version invalidation.
- DoD: injected values equal DB for all Golden Dataset games; long names, 7/9/extra innings, missing bottom half, tie, and multiple pitchers fit without clipping.

### Phase 6 — Leaderboards, player/team records, export

- Views, filters, RANK, qualification, career/season/game log, Excel exports.
- DoD: all sortable fields work; raw-value ranking and qualifiers match formulas; P95 <2s on at least 10k stat lines.

### Phase 7 — Media and moderation

- Photo upload/thumbnail; external video links; owner delete/admin hide; PII-safe export.
- DoD: MIME/size/dimension validation, cross-game cover rejection, authorization tests.

### Phase 8 — Mobile PWA (view-only)

- Installable PWA: Web App Manifest (name, 192/512 icons, theme colour `paper`, `display: standalone`), service worker caching the app shell + recently viewed pages.
- Mobile screens: login and league-context switch (multi-league memberships), leaderboards (tap column to sort), team view, player record (career/season/game log), boxscore, game report + scoreboard PNG, media upload, own avatar. Tables become cards or key-column-first layouts per DESIGN_SPEC §7.
- **No score entry, no roster administration at mobile widths** — those routes are not registered, not just visually hidden.
- Offline: banner shown; cached view pages open read-only; every mutation requires connectivity. New version prompts an update and never force-reloads mid-entry.
- Verification: install to home screen on iOS Safari and Android Chrome; log in as `user`, switch league context, view leaderboards/player page/boxscore/report, upload a photo; confirm score-entry and roster routes 404 at mobile widths; a player in two leagues sees only the active league's data; safe-area and 44×44px touch targets hold.
- DoD: installable on iOS + Android; view parity with desktop; refresh token not persisted in localStorage; all Chinese; no mutations beyond media/avatar.

### Phase 9 — Visual, accessibility, operations, UAT

- Apply DESIGN_SPEC, loading/empty/error/conflict states, AA contrast, focus, reduced motion, print.
- Restore drill, logging/alerts, rate limits, security review, UAT sign-off.
- DoD: Golden Dataset E2E green; restore test documented; stakeholder sign-off.

## 8. Non-functional requirements

- Performance: leaderboard P95 <2s; finalize <5s; image render is asynchronous/cached.
- Security: HTTPS, RBAC, composite tenant FKs, upload validation, reset/login rate limits, secrets rotation procedure.
- Privacy: contact email/phone/birthdate visible only to Admin and self; exports exclude PII by default.
- Audit: roster mutations, score lifecycle changes, report publish, media moderation, system actions.
- Backup: daily DB backup; object storage versioning where available; pre-launch restore drill. Target RPO 24h, RTO 8h.
- Observability: structured logs, correlation id, error tracing, health/readiness, backup/job failure alerts.
- Accessibility: WCAG AA, visible keyboard focus, reduced motion, screen-reader labels, printable light Boxscore.
- Browser target: current and previous major Chrome/Edge/Safari; mobile current iOS Safari and Android Chrome.

## 9. Golden Dataset and acceptance fixtures

Store machine-readable input and expected output under `/fixtures/golden`:

1. Standard 7-inning completed game.
2. 5-inning time-limit game.
3. Home team does not bat bottom of final inning.
4. Extra-inning game.
5. Time-limit tie with no W/L pitchers.
6. Walk-off game.
7. 15-slot lineup with multiple pinch hitters.
8. Player in two leagues under one user account.
9. Player transfers next season; past team totals remain unchanged.
10. Final → reopen → correction → re-finalize; report cache/version updates.
11. Excel append/replace, duplicate number, minimal name+number row.
12. Cross-league read/write attempts.

Each fixture contains source input, expected four-check results, expected Boxscore JSON, expected leaderboard totals/ranks, expected report payload, and image-layout snapshot. The RTBA sample score sheet and scoreboard reference image must be included or the dependent visual/data acceptance is blocked.

## 10. Open items

1. Video MVP currently uses YouTube/external links. Confirm whether self-hosted video is required later.
2. Public no-login historical leaderboard/report pages are out of MVP. Confirm whether authenticated share links are sufficient.
3. Same-season dual-team registration is disallowed in MVP. A future change requires transfer-effective dates and qualification rules.
4. (Resolved v1.9) Report scoreboard B/K/E = batting BB, batting SO, team E — consistent with the league's reference scoreboard artwork; template frozen on this definition. Revisit only if the league supplies different artwork.

## 11. Global Definition of Done

- All phase DoDs pass in order.
- Migrations, tenant integrity, formula, authorization, lifecycle, import, and Golden Dataset tests pass in CI.
- A scorer can create a game, build lineups, enter aggregates, validate, finalize with warning confirmation, view Boxscore, generate a correct report/PNG, reopen/correct/re-finalize, and see consistent leaderboards.
- One account can switch between multiple league contexts without any cross-tenant leakage.
- Historical team attribution remains correct after roster changes or next-season transfers.
- Players can install the PWA on iOS/Android, view their stats and boxscores, and upload media, but cannot enter scores or edit rosters.
