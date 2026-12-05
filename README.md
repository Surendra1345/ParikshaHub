# ParikshaHub

A platform that takes a government recruitment exam from application to final selection: fees, seat allocation, admit cards, answer sheet scanning, scoring, objections, results and notifications.

## Status

**The platform starts and each service answers health checks. No exam features yet.** This section is updated with every change.

| Item | State |
|---|---|
| Folder structure (backend, frontend, docker) | Done |
| One-command setup (gateway, 5 services, PostgreSQL, Redis, RabbitMQ, S3 store) | Done |
| One database and login per service | Done, checked by a script |
| CI (lint, types, tests, stack start) | Added |
| Messaging, workers, simulators, web app, demo data | Not started |
| Scenarios 1, 2, 4, 7, 10 | Not started |
| Live URL and video | Not available yet |

## Project structure

```
parikshahub/
├── backend/                    Node.js + Express + TypeScript
│   ├── src/
│   │   ├── services/           one folder per service, each started separately
│   │   │   ├── gateway/
│   │   │   │   ├── main.ts     starts the gateway and serves /status
│   │   │   │   └── status.ts   asks every service whether it is ready
│   │   │   ├── registration/main.ts   starts applications and payments
│   │   │   ├── allocation/main.ts     starts seats and admit cards
│   │   │   ├── exam/main.ts           starts sheets and scoring
│   │   │   ├── results/main.ts        starts publication and lookups
│   │   │   └── notify/main.ts         starts notifications
│   │   └── shared/             code used by every service
│   │       ├── app.ts          base web app with /health and /ready
│   │       ├── database.ts     PostgreSQL readiness check and shutdown
│   │       ├── env.ts          reads required settings
│   │       ├── start.ts        starts a service and stops it cleanly
│   │       └── index.ts        what services import from shared
│   ├── tests/
│   │   ├── app.test.ts             health and readiness behaviour
│   │   └── gateway-status.test.ts  one dead service does not hide the others
│   ├── package.json            libraries and commands
│   ├── tsconfig.json           TypeScript settings
│   └── eslint.config.js        code style rules
├── frontend/                   React + Vite web app (empty for now)
├── docker/
│   ├── backend.Dockerfile      builds the backend image and the test image
│   ├── check-isolation.sh      checks no service reaches another's database
│   └── postgres/
│       ├── Dockerfile          PostgreSQL with the startup script built in
│       └── 01-databases.sh     creates one database and login per service
├── .github/
│   ├── workflows/ci.yml            checks run on every pull request
│   └── pull_request_template.md    headings for PR descriptions
├── docker-compose.yml          starts the whole platform with one command
├── .env.example                settings you may override
├── .gitignore                  files Git must not store
├── .dockerignore               files Docker must not copy
└── README.md                   this file
```

## Services

| Service | Responsible for |
|---|---|
| gateway | Entry point. Login, roles, routing and trace ID (planned) |
| registration | Applications, fees, waivers, objection payments, refunds (planned) |
| allocation | Centres, seats, allocation, admit cards (planned) |
| exam | Sheet uploads, attendance, answer keys, scoring, merit (planned) |
| results | Publication, result lookup, card status, QR checks (planned) |
| notify | SMS, WhatsApp, department notifications (planned) |

## Stack

Node.js, Express, TypeScript, PostgreSQL, Redis, RabbitMQ, SeaweedFS (S3-compatible), Docker Compose and GitHub Actions. Planned and not yet in the code: Drizzle, React and Vite.

## Run it

Only Docker (with Compose) is needed.

```bash
docker compose up -d --build --wait
```

```bash
curl http://127.0.0.1:8080/status
```

| What | Address |
|---|---|
| Gateway | http://127.0.0.1:8080 |
| RabbitMQ screen | http://127.0.0.1:15672 |
| PostgreSQL | 127.0.0.1:5433 |

Local defaults work without any configuration. To override them, copy `.env.example` to `.env` **before the first start**; database logins are created only when the volume is new. These defaults are for local use only.

Stop with `docker compose down` (add `-v` to delete all local data).

## Test it

```bash
docker compose run --rm --build tests
```

With the stack running, check that no service can reach another's database:

```bash
./docker/check-isolation.sh
```

With Node 24 or later installed, inside `backend/`: `npm ci` then `npm run check`.

## Known limitations

- `/ready` checks a service's own database only, not Redis, RabbitMQ or the S3 store.
- The S3 store has no access control yet. It is not published to the host.
- SeaweedFS is used as the S3 store because the MinIO images tried could not be pulled.

## Git workflow

- `dev` is the default branch; `main` is the release branch.
- Each piece of work has its own branch from `dev` and a pull request into `dev`.
- The repository owner reviews and merges.
- Every pull request updates this README.

## AI use

AI tools (Claude Code) are used for design and code. Changes are reviewed by the author before merge.
