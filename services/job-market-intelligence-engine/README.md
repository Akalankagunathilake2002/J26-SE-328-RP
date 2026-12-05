# Job Market Intelligence Engine (C01)

Collects job advertisements from Sri Lankan job sites, responsibly, and works out which skills
each job role demands in four sectors: **IT / Software, HR, Management and Agriculture**.

**Status:** all 8 steps done. Ads are collected from two sites, topjobs.lk (flyer images, read
with OCR) and itpro.lk (full-text RSS feeds), synced once a day, loaded into PostgreSQL and turned
into a skill demand profile per job role that the Market Pulse page shows. Also built: NER skill
extraction (spaCy and JobBERT, trained on SkillSpan) and linking of skills to the Shared Skill
Knowledge Service; both are off by default. Next: the topjobs test set for the NER comparison and
more job roles in the role taxonomy. See [Progress](#progress).

## Sources

| Site | Collected? | Why |
|---|---|---|
| topjobs.lk | Yes | No robots.txt restrictions and no scraping clause in its terms. Ads are mostly flyer images (OCR). |
| itpro.lk | Yes | IT job board. Read through the RSS feeds it publishes; robots.txt allows them (10 s between requests) and its terms have no clause against it. Full-text ads, no OCR. No HR or Agriculture categories. **Since December 2026 its robots.txt disallows every feed, so nothing new is collected** (checked on 5 Dec 2026); its stored ads expire 30 days after they were last seen. |
| xpress.jobs | No | Its terms prohibit scraping |
| ikman.lk | No | Its terms forbid storing content without written permission |
| jobeka.lk | No | Its terms allow only "personal, non-commercial transitory viewing" and forbid copying |
| rooster.jobs | No | Its terms forbid scraping without written authorisation |
| SmartRecruiters (company career pages) | No | Its API's robots.txt allows only LinkedIn's bot |
| lankacareer.lk, jobs.paths.lk | No | robots.txt blocks AI crawlers / the job data API |
| Government Gazette | Not now | The vacancies section is published only in Sinhala |

Checked in October 2026.

The site categories for each sector are in [`config/sector_mapping.yaml`](config/sector_mapping.yaml).

## Responsible collection

- robots.txt is checked before every request
- a random 3–5 second wait between requests; stop on HTTP 403 or 429
- an identifying User-Agent naming the project (`SkillBridge-Research-Bot`); a contact address
  can be added with `SKILLBRIDGE_CONTACT`
- no logins, CAPTCHAs or rate limits are bypassed
- personal data (e-mails, phone numbers, contact names) is removed from processed data;
  collected data (`data/`) is never committed

## Structure

```text
job-market-intelligence-engine/
├── app/
│   ├── collectors/          collecting ads (scraper, sync, storage, deduplication, quality report)
│   ├── processing/          analysis (OCR, job roles, skill demand, NER extractor, SSKS candidates)
│   ├── integrations/        client for the Shared Skill Knowledge Service (SSKS)
│   ├── database/            PostgreSQL tables and the loader
│   └── main.py              the Market Pulse API
├── config/
│   ├── sector_mapping.yaml  site categories → the four sectors
│   ├── role_taxonomy.yaml   job titles → roles and seniority (editable)
│   └── skills_lexicon.yaml  skills with their aliases (editable)
├── scripts/sync.sh          sync with a log file
├── tests/                   279 tests on saved pages and feeds, a fake SSKS and SQLite; no live requests
├── Dockerfile
└── pyproject.toml
```

## Setup

Requires Python 3.11+, and Tesseract for reading flyer images (`brew install tesseract`).

```bash
cd services/job-market-intelligence-engine
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Usage

```bash
python -m app.collectors.run --site topjobs --sector HR --limit 25   # collect new ads from one site
scripts/sync.sh                                                      # sync all sites: statuses + new ads, logged
python -m app.collectors.run --reparse                               # offline: rebuild from data/raw/
python -m app.processing.skills                                      # skill profile only
python -m app.collectors.schedule --status                           # the last and the next daily sync
```

`--site` is `all` (the default) or one site; a run for one site still rebuilds the processed data
from every site's stored ads.

A sync (`scripts/sync.sh`, or `run --sync`) marks every stored ad **active**, **expired**
(closing date passed, or not seen on the site for 30 days) or **removed** (taken down early), and
downloads new ads only. The 30 days cover ads without a closing date on a site that can no longer be
checked (itpro.lk since December 2026); an ad seen again is active again. An ad counts
as removed only if it is missing from both its listing and the site's own list of live ads:
- **topjobs.lk:** the homepage, which lists every live ad posted directly by an employer. Ads posted
  through recruitment agencies are not on it, so they are never marked removed; they expire at
  their closing date.
- **itpro.lk:** its sitemap (`/sitemap.xml`), which lists every live job. Its ads have no closing date.

Ads are never deleted, so their history stays available. A flyer that is missing or isn't an image
(e.g. the site's maintenance page) is downloaded again on the next sync.

Outputs in `data/processed/`: the cleaned ads per site (`topjobs.jsonl`, `itpro.jsonl`) and all
together (`combined.csv`),
`quality_report.md`, `sync_log.csv` (one row per sync), and the skill demand per job role
(`skill_profile.md`, and `skill_profile.json` for the Market Pulse page). Sync logs are in
`data/logs/`.

## Daily sync (step 8)

The `job-market-sync` Docker container syncs both sites once a day, at 06:00 Sri Lanka time, and
loads the result into `job_market_db`. It is opt-in, so only the C01 owner's computer collects
ads, and the data stays in this folder's `data/` on that computer.

```bash
cd infrastructure
docker compose --profile job-market-sync up -d --build job-market-sync   # switch on
docker compose --profile job-market-sync logs job-market-sync           # when syncs ran
docker compose --profile job-market-sync stop job-market-sync           # switch off
```

- It checks every hour. A sync missed while the computer or Docker was off runs as soon as they
  are back, so switching it on after a break syncs straight away. A failed sync (e.g. no
  internet) is tried again an hour later, at most 3 times a day.
- It stays on after restarts until it is switched off, but only runs while Docker Desktop does:
  turn on "Start Docker Desktop when you sign in" in Docker Desktop's settings.
- Each sync's output goes to `data/logs/sync-<date>.log`, as with `scripts/sync.sh`. Only one run
  at a time can use `data/`: a run started while another is going stops with "another run is
  using …".
- Another time: `JOB_MARKET_SYNC_TIME=HH:MM` in `infrastructure/.env`. After code changes, run the
  `up` command again (`--build` rebuilds the image).
- Why Docker and not a macOS launchd job: macOS doesn't let background jobs read `~/Documents`,
  where the project is (tested: "Operation not permitted"), and giving bash or Python Full Disk
  Access would weaken the Mac's security. Docker Desktop already has access to the project folder.

## Skill extraction and SSKS

| Setting | Values |
|---|---|
| `SKILLBRIDGE_SKILL_EXTRACTOR` | `lexicon` (default): the skill list in `config/skills_lexicon.yaml`. `ner`: a trained NER model (`ml/c01-skill-ner/`). `both`: the two combined. |
| `SKILLBRIDGE_NER_MODEL` | the model folder, for `ner` and `both` (needs `pip install -e ".[ner]"` and Python 3.12) |
| `SKILLBRIDGE_SSKS_URL` | the Shared Skill Knowledge Service, e.g. `http://localhost:8080/ssks`. Not set: no SSKS IDs. |
| `SKILLBRIDGE_SSKS_SERVICE_KEY` | SSKS's internal service key (its `INTERNAL_SERVICE_KEY`), sent as `X-Internal-Service-Key`. SSKS refuses services without it (401), so skills then get no SSKS IDs. In Docker it comes from `SSKS_INTERNAL_SERVICE_KEY` in `infrastructure/.env` (any random value of 32+ characters; the Neon override gives the same value to SSKS and C01). |
| `SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES` | `true` (default) or `false`: whether C01 proposes the skills and roles SSKS doesn't know as candidates (see [SSKS candidates](#ssks-candidates)). In Docker: `C01_SSKS_SUBMIT_CANDIDATES` in `infrastructure/.env`. |
| `SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS` | a skill or role from the ads is proposed once it is in this many ads of the last 90 days (default 2) |

- With SSKS, every skill mention is normalized (`POST /ssks/normalize/skills`, cached in
  `processed/ssks_cache.json`) and stored with its raw text, SSKS ID and match type (exact, alias,
  fuzzy, unmatched, pending) in `processed/ad_skills.jsonl`.
- `lexicon` counts skills as before and adds their SSKS IDs. `ner` counts only skills SSKS matches
  exactly or through a verified alias; the rest are listed as **unverified** (visible, not counted).
- If SSKS is down, mentions stay "pending" and collection continues; they are looked up on the next run.
  SSKS is asked 3 times (1 s and 2 s apart) before C01 gives up for that run; a wrong or missing key (401/403)
  is not retried, and the log names the setting to fix.
- Job roles are normalized too (`POST /ssks/normalize/roles`), without their seniority (see below).
- Each SSKS role's domain (`GET /ssks/roles/{id}/domains`, `DOM-IT`, `DOM-HR`, `DOM-BUS` …) becomes the
  profile's `domain_id` (cached like the lookups). SSKS has let services read it since 5 Dec 2026; an older SSKS
  answers 401, and the profiles then get their sector's domain (see below).
- Skills and roles SSKS doesn't know are proposed to it as candidates: see [SSKS candidates](#ssks-candidates).

### SSKS candidates

C01 proposes the skills and roles SSKS doesn't know (`POST /ssks/candidates/entities`) and follows what SSKS's
admins decide. The code is `app/processing/ssks_candidates.py` (the rules are at its top) and
`app/database/candidates.py`; C01 keeps its record in the table `job_market.ssks_candidates`
(`infrastructure/neon/migrations/2026-12-03-c01-ssks-candidates.sql`).

- **What is proposed** (after each sync, before the role profiles are published): lexicon skills (not
  qualifications) without an SSKS id, and job roles without one, each in at least 2 ads of the last 90 days; and the unknown
  role and skills of every live job of a verified company (right after it is saved or the company is verified,
  in the background). Vague roles that only name a level ("Executive", "Assistant Manager") are never proposed.
  A role is the taxonomy's name, or the title without seniority, a place or team after " - " and notes in
  brackets: "Senior Compliance Officer - Head Office" → "Compliance Officer".
- **What is sent with it:** `source_component` `C01`, `submission_method` `SERVICE`, `source_reference`
  (`job_market.job_ads` or `job_market.company_vacancies:<id>`), the ads (`topjobs:123, …`) or the job as
  `evidence_reference`, a one-line `submission_context` (how many ads, sectors, roles or titles) and SSKS's own
  answer as `normalization_context` (a fuzzy suggestion is sent along, never used by C01 as a match).
- **SSKS's answers:** a new candidate or one already waiting (409 `PENDING_CANDIDATE_EXISTS`): C01 keeps its
  candidate id, and profiles use it (mapping `CANDIDATE`). Already approved, or a name SSKS already knows (409
  `APPROVED_CANDIDATE_EXISTS`, `CANONICAL_ENTITY_EXISTS`, `VERIFIED_ALIAS_EXISTS`): C01 uses the canonical id
  at once. Invalid name (422): kept as `INVALID`, never sent again. SSKS down: kept as `UNSENT`, sent later.
- **Reconciliation** (every hour in the `job-market-sync` container, or by hand): sends what is `UNSENT`, then
  asks SSKS about every waiting candidate (`POST /ssks/candidates/entities/status`, 500 per request). Approved
  (new or mapped to an existing entry): C01 keeps the `SK-`/`RL-` id next to the candidate id. Rejected: marked
  `REJECTED`, no id, never proposed again. SSKS no longer knows it: proposed again. When anything changed, the
  role profiles are published again and company job profiles get a new version, so C03 sees the new ids.
  RabbitMQ events from SSKS can replace this polling later.

```bash
python -m app.processing.ssks_candidates               # C01's candidates and their status
python -m app.processing.ssks_candidates --dry-run     # what C01 would propose now (asks SSKS, sends nothing)
python -m app.processing.ssks_candidates --reconcile   # send queued names, read SSKS's decisions, republish
```

The NER models, their training and the evaluation are in [`ml/c01-skill-ner/`](../../ml/c01-skill-ner/README.md).
Measured so far ([evaluation report](../../ml/c01-skill-ner/reports/evaluation.md)):

| On the SkillSpan test split (3,569 sentences) | Exact-span F1 | Partial-overlap F1 |
|---|--:|--:|
| Lexicon | 0.240 | 0.421 |
| spaCy NER | 0.475 | 0.731 |
| JobBERT NER | 0.573 | 0.871 |

- SSKS (its seed: 1,842 skills) gives an ID to 66 of the 145 lexicon skills (46%), but matches
  only 10–12% of the NER mentions exactly or by alias: NER often returns phrases ("communication
  and teamwork skills") where SSKS has short names. That is why `lexicon` stays the default.
- The comparison that matters, on hand-labelled topjobs ads, is still to be done (see below).

## Role profiles for C03 (the Readiness Engine)

After every load, the sync publishes what each job role needs, per career level, into the contract
tables C03 reads (`Skillaro_DB_Contract_v2`): `role_profiles`, `role_profile_requirements`,
`role_profile_education`, `role_profile_experience`, `role_profile_certifications` and
`requirement_evidence`. By hand: `python -m app.database.role_profiles`. The rules are at the top of
`app/database/role_profiles.py`; in short:

- Only roles with an SSKS role id or candidate id are published (the contract needs one): `ssks_role_id`
  in `config/role_taxonomy.yaml`, else SSKS's match of the role name, else an approved candidate (VERIFIED),
  else a candidate waiting for review (CANDIDATE). Career level comes from the title's seniority. SSKS can't
  match taxonomy names like "Payroll" or "Network / Systems Administrator", so those have a hand-set id where
  SSKS has a clear equivalent (14 roles on 5 Dec 2026).
- One profile per SSKS role (or candidate) and career level: role names with the same id are one profile,
  titled with the name of most of its ads.
- `domain_id`: the role's domain in SSKS; for roles SSKS doesn't know yet (candidates), or when SSKS can't
  say, the domain of the ads' main sector (`ssks_domains` in `config/sector_mapping.yaml`: IT → `DOM-IT`,
  HR → `DOM-HR`, Management → `DOM-BUS`, Agriculture → `DOM-AGR`). Company jobs work the same way, with the
  company's sector ("Other" has no domain). A new domain is a new version, like any other change.
- `demand_weight` = ads asking for the skill ÷ ads with readable text for that role and level.
  Skills get an SSKS id from the lexicon, an exact/alias SSKS match or an approved candidate, else a
  candidate id (CANDIDATE); otherwise they are UNMAPPED. Proficiency is never invented.
- When SSKS approves a candidate, the next publish writes a new version with the canonical id; the
  profiles written under a role's candidate id are archived.
- Degrees go to education (`SLQF_1`…`SLQF_12`), professional qualifications and licences to
  certifications, "2–3 years" to experience (median of the minimums).
- A profile counts every ad seen on its site in the last 90 days, still open or closed since: an ad that
  closed last week still shows what employers ask for, and profiles don't jump with every ad that closes.
  An ad leaves the profiles 90 days after it was last seen. (Market Pulse still shows only open ads.)
- Fewer than 3 readable ads: DRAFT. Versions are immutable; a new one is written only when the
  content changes, and the previous published one becomes ARCHIVED.
- Only the newest version of a role and level that still has ads in the 90 days stays current; all other
  ROLE profiles are ARCHIVED, drafts too. So a role with fewer than 3 ads (or none) in the last 90 days has
  no PUBLISHED profile, and C03 never reads one built from old ads. This is skipped in a run where
  SSKS didn't answer every role name (or the candidate table couldn't be read), so that roles don't
  disappear for one run because SSKS was down.

First run on Neon (24 Nov 2026): 11 published and 16 draft profiles for 10 roles, 581 requirements
(229 with an SSKS skill id). Checked on the same ads on 5 Dec 2026 against the live SSKS (nothing written):
22 of 84 roles have an SSKS id (108 of 221 ads, was 91), and all 47 profiles get a domain from SSKS
(`DOM-IT` 18, `DOM-HR` 15, `DOM-BUS` 14).

## Database (PostgreSQL)

With `SKILLBRIDGE_DATABASE_URL` set, every run ends by loading the data into the database
`job_market_db` (needs `pip install -e ".[db]"`):

```bash
export SKILLBRIDGE_DATABASE_URL="postgresql+psycopg://skillbridge:<POSTGRES_PASSWORD>@localhost:15432/job_market_db"
python -m app.database.loader        # or just run a sync: it loads at the end
```

| Table | One row per |
|---|---|
| `job_ads` | ad: listing details, cleaned text (no personal data), status, role, seniority, flags |
| `job_ad_sectors` | ad and sector |
| `job_ad_skills` | skill mention: raw text, position, extractor, lexicon skill, SSKS ID, match type, what it counts as |
| `job_ad_status_history` | status change (active, expired, removed) |
| `sync_runs` | sync |
| `role_skill_demand` (view) | role, sector and skill: active ads asking for it, and the share |

Loading is safe to repeat and never deletes anything (expired and removed ads keep their history).
If the database is down, the run still finishes and the next run loads everything. The database
is created by `infrastructure/postgres/init-dbs.sh`, and the daily sync loads it after every sync.

Checked on the Docker PostgreSQL 16 on 19 November 2026: 229 ads, 4,017 skill mentions, 237 status
changes and 3 syncs loaded, and loading again changed nothing. The PostgreSQL test runs with
`SKILLBRIDGE_TEST_DATABASE_URL` set to an empty database.

## Market Pulse API

The Market Pulse page gets its data from this service, through the API gateway:

| Endpoint | Returns |
|---|---|
| `GET /jobs/health` | service status |
| `GET /jobs/market-pulse` | skill demand per job role and sector, totals, and the job sites with their status |

With `SKILLBRIDGE_DATABASE_URL` set, `/jobs/market-pulse` is built from the database tables (`app/database/market_pulse.py`, the same `build_profile` as the file, so the numbers match) and says `"data_source": "database"`. It is cached for `MARKET_PULSE_CACHE_SECONDS` (600), warmed at start-up and refreshed in the background. Without the variable, or if the database can't be reached, it reads `data/processed/skill_profile.json` (`"data_source": "file"`).

In Docker the service runs on port 8003 (`JOB_MARKET_INTELLIGENCE_PORT`) and is reached at
http://localhost:8080/jobs/ (API docs at `/jobs/docs`). The API container mounts only
`data/processed/`, read-only. Ads are collected by the daily sync or with the commands above, and
a refresh of the page shows the new data.

## Company job posts

Companies post their own vacancies on Skillaro; students see them on the Jobs page (`/jobs`, a link in the site
header) and apply on Skillaro. The code is `app/companies/` (endpoints listed at the top of `api.py`); the frontend
pages are `/company/*`, `/admin/companies` and `/jobs` (tabs All jobs and My applications).

1. A company account (Auth Service `account_type: company`, role `hr`) adds its company: `PENDING`.
2. It posts a job. `POST /jobs/company/skills` finds the skills, education, minimum years and certificates
   in the description with the same lexicon as Market Pulse; the company marks each skill Required or Preferred.
   The skills are the vacancy's `VACANCY` role profile (`demand_weight` 1.0 Required, 0.5 Preferred), so C03
   can use it later. Each save writes a new profile version (v1, v2 …). The job's role and skills get SSKS ids
   (or candidate ids) and a `domain_id` like the role profiles; a new version is written when they change
   (checked when the job is saved, after SSKS decides, and after each daily sync).
3. An admin verifies the company (`/admin/companies`). A job is live when it is published, its company is
   verified and its closing date hasn't passed.
4. A student applies: phone, education, an optional note, a PDF CV (up to 2 MB) and consent. The company sees
   only that, for its own jobs: no skill profile and no readiness score. Opening an application marks it Seen;
   the company can shortlist or mark it Not selected, and the student sees each status. Withdrawing deletes it.

Needs `SKILLBRIDGE_DATABASE_URL` (the tables come from `infrastructure/neon/setup.sql`, see
`infrastructure/neon/migrations/2026-11-28-company-job-posts.sql`) and `SKILLBRIDGE_AUTH_URL` (C01 checks each
caller's token with the Auth Service's `/auth/me`; no JWT secret is shared). Without them these endpoints
answer 503. Tests: `tests/test_companies.py` (SQLite, fake logins).

## Progress

One branch per step (`Akalanka-Job-market-intelligence-engine/<step>`), merged into `main`
before the next one starts.

| # | Step | What it adds | Status |
|--:|---|---|---|
| 1 | `project-setup` | Folders, `pyproject.toml`, `.gitignore`, sector mapping | ✅ Done |
| 2 | `web-scrapping` | Polite HTTP client, robots.txt, topjobs scraper, storage, deduplication, CLI | ✅ Done |
| 3 | `data-quality-report` | Data quality report per sector | ✅ Done |
| 4 | `ocr` | Text from flyer images (Tesseract), with personal data removed | ✅ Done |
| 5 | `skill-profile` | Job roles, skills per role, the Market Pulse API and page | ✅ Done |
| 6 | `scraper-sync` | Active / expired / removed ads, new ads only, sync log | ✅ Done |
| – | `skill-ner` | NER skill extraction (spaCy, JobBERT) compared with the lexicon; SSKS IDs for skills; candidate proposals | 🔄 In progress: test set labelling |
| 7 | `database-loader` | Load ads, statuses, skill mentions and SSKS IDs into PostgreSQL (`job_market_db`) | ✅ Done |
| – | `itpro-collector` | itpro.lk as a second source (RSS feeds, removals via its sitemap); one quality report for all sites | ✅ Done |
| 8 | `scheduled-sync` | The sync runs every day by itself (Docker), catches up missed days and loads `job_market_db` | ✅ Done |

The Market Pulse page was also redesigned in the style of the Skill Analysis page
(`Akalanka-Frontend/market-pulse-redesign`).

**Data so far** (sync of 22 October 2026): 221 active ads, 171 from topjobs.lk and 50 from itpro.lk.
By sector: IT 73, HR 50, Management 69, Agriculture 35 (an ad can be in more than one). They have
92 job roles, 66 of them not yet in `config/role_taxonomy.yaml`, and 137 different skills.

### Still to do

- **NER evaluation on topjobs:** draw 100 test ads (`ml/c01-skill-ner/src/export_label_studio.py`;
  165 topjobs ads qualify), label them by hand (`LABELLING.md`) and run the evaluation: lexicon vs
  spaCy vs JobBERT on Sri Lankan ads. Then decide the extractor.
- **Role taxonomy:** add the 66 job roles that are not mapped yet, so their ads are grouped
  correctly on Market Pulse.
- **Dead skills on Market Pulse:** skills that ads ask for less and less. Needs a few weeks of
  daily syncs first.
- **Data improvements:** filter the non-agriculture ads out of topjobs' Agriculture category
  (already flagged) and tune the skill list on the larger sample.
- **SSKS:** C01 proposes its unknown skills and roles automatically (see [SSKS candidates](#ssks-candidates));
  run `--dry-run` first and agree the list with the SSKS owner.
- **Flyer storage:** flyers take about 1.2 MB each (224 MB for the first 184), and the daily sync
  keeps adding them. Decide whether to keep the flyers of expired ads.

### Known limitations

- Only two sites can be collected (see [Sources](#sources)), and itpro.lk has IT and Management
  ads only, so HR and Agriculture come from topjobs.lk alone. Since December 2026 itpro.lk's
  robots.txt disallows its feeds, so topjobs.lk is the only source of new ads.
- Almost every topjobs ad is a flyer image, so skills depend on OCR. Badly designed or garbled
  flyers give fewer or wrong skills, and only English text is read.
- Skills are found by matching the skill list, so a skill missing from
  `config/skills_lexicon.yaml` is not counted (unless the NER extractor is switched on).
- Agency ads can't be confirmed as removed, so they stay active until their closing date.
- The daily sync runs only while the computer and Docker Desktop are on; a missed day is synced
  when they are back, but ads that opened and closed in between are not collected.
- Fewer than half of the lexicon skills, and few NER phrases, have an SSKS ID with the current
  SSKS seed (no agriculture skills, few soft skills).
