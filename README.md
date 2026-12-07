# Academic-to-Industry Skill Bridge

The Academic-to-Industry Skill Bridge compares the skills that industry roles require with the
skills a student can show evidence for. It identifies the student's skill gaps, measures how
ready they are for a role, and recommends what to learn next.

## How it works

```text
  C01 Industry Skill Extraction             C02 Student Skill Profile
  ─────────────────────────────             ─────────────────────────
  Industry skill profile for a role         Evidence-based student skill profile
  (required skills, importance,             (skills, proficiency, evidence
   required proficiency)                     confidence, evidence sources)
                 │                                        │
                 └───────────────────┬────────────────────┘
                                     ▼
                 C03 Skill Gap Analysis and Career Readiness
                 ───────────────────────────────────────────
                 Compares the two profiles and produces
                 skill gaps, a readiness score and learning priorities
                                     │
                                     ▼
                 C04 Learning assistant and mock interview
                 ─────────────────────────────────────────
                 Learning help and practice interviews for the priorities


  Shared Skill Knowledge: canonical skills, aliases, roles and verified
  skill relationships, used by C01, C02, C03 and C04
```

## Components

Every component is built and runs with Docker Compose; each has a README in its folder.

| Component | Folder | What it does |
|---|---|---|
| C01 Job Market Intelligence Engine | `services/job-market-intelligence-engine/`, `ml/c01-skill-ner/` | Collects Sri Lankan job ads every day, finds the skills each job role asks for, and publishes a role profile per role and career level for C03. Also: the Market Pulse page, market insights (skill clusters, trends, salaries) and company job posts. |
| C02 Evidence-Based Student Skill Profile | `services/evidence-based-skill-profile/` | Builds a student's skill profile from a CV, projects, certificates and GitHub, with how confident the evidence is. |
| C03 Readiness Engine | `services/readiness-engine/` | Compares a role profile with a student profile: skill gaps, a readiness score and learning priorities. |
| C04 Learning assistant and mock interview | `services/learning-service/`, `services/interview-service/` | A learning assistant with cited answers, and AI mock interviews with feedback. |
| Shared Skill Knowledge Service (SSKS) | `services/shared-skill-knowledge/` | The single source of canonical skills, roles, domains, aliases and verified skill relationships for all components. |
| Auth Service | `services/auth-service/` | Accounts (students, companies, admins): registration, login, password reset. Issues signed access tokens. |
| Frontend | `frontend/` | The web application. |
| API Gateway | `infrastructure/gateway/` | The single entry point to the backend services. |

## Shared skill knowledge

All components refer to skills by canonical ID, so different names for the same skill are
treated as one skill. The Shared Skill Knowledge service owns:

- **Canonical skill and role IDs**: `SK-` or `RL-` and six digits (`RL-000030` is Software Engineer)
- **Aliases** that lead to a canonical skill: `"JS"` → JavaScript
- **Domains** (`DOM-IT`, `DOM-HR`, `DOM-BUS`, `DOM-AGR`)
- **Verified skill relationships**, each with a type, a direction and a verification status:
  Amazon Web Services → Cloud Computing

No other component keeps its own copy of this knowledge.

## Research focus: two ways to measure readiness

C03 measures career readiness with two methods, using the same C01 and C02 input for both, so
that their results can be compared experimentally.

| Method | What it uses |
|---|---|
| Baseline | Canonical exact matching + industry importance + student proficiency + evidence confidence |
| Proposed | Everything in the baseline + coverage through validated skill relationships |

For example, a role requires Cloud Computing and the student has evidence of Amazon Web
Services. The baseline sees no exact match, so Cloud Computing counts as missing. The proposed
method finds the verified relationship between the two skills, so the student's AWS skill can
count towards Cloud Computing.

Only relationships verified in the Shared Skill Knowledge service can earn readiness credit.
Similarity between skill embeddings alone never does.

## Technology

- **Backend services:** Python, FastAPI, Pydantic
- **Frontend:** Next.js, TypeScript, Tailwind CSS
- **Database:** PostgreSQL with pgvector on Neon: one database `skillaro`, one schema and login per component
  (`infrastructure/neon/`)
- **Architecture:** microservices behind an Nginx API gateway, one folder per service in a single repository, run with Docker Compose
- **Planned:** RabbitMQ for messaging between services

## Repository structure

```text
├── frontend/          Next.js + TypeScript web application
├── services/          One folder per backend service
│   ├── auth-service/
│   ├── job-market-intelligence-engine/   C01
│   ├── evidence-based-skill-profile/     C02
│   ├── readiness-engine/                 C03
│   ├── learning-service/                 C04
│   ├── interview-service/                C04
│   └── shared-skill-knowledge/           SSKS
├── ml/c01-skill-ner/  C01's skill NER models and their evaluation
├── shared/            Contracts shared between services
├── infrastructure/    Docker Compose, API gateway, Neon database setup
├── docs/              Reports and documentation
└── scripts/           Development and setup scripts
```

## Running locally

Every service uses the shared Neon database, so no local database is needed. Ports, logins and keys
live in `infrastructure/.env`. The first time, create it from the example and fill in the empty values
(ask the team lead privately for the shared ones; the example shows how to make random ones):

```bash
cp infrastructure/.env.example infrastructure/.env   # Windows: copy infrastructure\.env.example infrastructure\.env
docker compose -f infrastructure/docker-compose.yml up --build
```

Then start the frontend:

```bash
cd frontend
npm install
npm run dev
```

| What | Where |
|---|---|
| Web app | http://localhost:3000 |
| API gateway (single entry point to all services) | http://localhost:8080 |
| Auth Service | http://localhost:8080/auth/… (API docs at `/auth/docs`) |
| SSKS | http://localhost:8080/ssks/… |
| C01 job market data (Market Pulse, insights, company jobs) | http://localhost:8080/jobs/… (API docs at `/jobs/docs`) |
| C02 student skill profile | http://localhost:8080/api/v1/profile/… |
| C03 readiness | http://localhost:8080/readiness/… |
| C04 learning assistant and interviews | http://localhost:8080/api/v1/learning/…, http://localhost:8080/api/v1/interview/… |

C01's daily sync runs in its own container, switched on separately (see its README):
`docker compose -f infrastructure/docker-compose.yml --profile job-market-sync up -d --build job-market-sync`.

### Mock interview: choosing the interviewer

The mock interview's video interviewer is set by `AVATAR_PROVIDER` in `infrastructure/.env`:

| Value | Interviewer | Needs |
|---|---|---|
| `local` (default) | Local avatar: LivePortrait head motion and blinking, MuseTalk lip-sync | The avatar engine running on the host Mac (Apple Silicon) |
| `liveavatar` | HeyGen LiveAvatar stream | `LIVEAVATAR_API_KEY`; sandbox sessions end after about a minute |
| `none` | Still portrait and browser voice | Nothing |

The local engine uses the Mac's GPU, which Docker can't access, so it runs outside Docker and
the interview service reaches it at `http://host.docker.internal:8768`. Start it before Docker:

```bash
./start-avatar.sh        # in the Huggingbay folder; serves http://127.0.0.1:8768
```

The interviewer is the engine's `elena` avatar (`LOCAL_AVATAR_NAME`), created from
`frontend/public/interviewer/avatar_neutral.jpg`. When a question is generated, the interview
service starts rendering its video straight away; the frontend plays it when it's ready (usually
15–30 seconds on an M4 Air) and shows the avatar's idle loop in between. If the engine isn't
running, the frontend falls back to the portrait and browser voice.

If the container can't reach the engine, start the engine with `AVATAR_HOST=0.0.0.0` (this also
exposes it to your local network).

## Status

All components are built and run on the shared Neon database. The links between them are still being
finished (C03 reading C01's and C02's profiles, C03 → C04); each component's README says what is done and
what is left.
