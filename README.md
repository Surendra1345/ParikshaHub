# ParikshaHub

A platform that takes a government recruitment exam from application to final selection: fees, seat allocation, admit cards, answer sheet scanning, scoring, objections, results and notifications.

## Status

**The platform starts and the messaging foundation works and is tested. No exam features yet.** This section is updated with every change.

| Item | State |
|---|---|
| Folder structure (backend, frontend, docker) | Done |
| One-command setup (gateway, 5 services, PostgreSQL, Redis, RabbitMQ, S3 store) | Done |
| One database and login per service | Done, checked by a script |
| CI (lint, tests, stack start) | Added |
| Database migrations (outbox and inbox tables) | Done |
| Messaging: outbox relay, inbox, retries, dead-letter queues | Done |
| Test clock and trace ID | Library done; no clock endpoint yet |
| Web app: home, role pages, live system status | Done; no sign-in or exam actions yet |
| Workers, simulators, scenario runner, demo data | Not started |
| Scenarios 1, 2, 4, 7, 10 | Not started |
| Live URL and video | Not available yet |

## Project structure

```
parikshahub/
├── backend/                    Python 3.13 + FastAPI
│   ├── app/
│   │   ├── services/           one folder per service, each started separately
│   │   │   ├── gateway/
│   │   │   │   ├── main.py     the gateway app and /status
│   │   │   │   └── status.py   asks every service whether it is ready
│   │   │   ├── registration/main.py   applications and payments
│   │   │   ├── allocation/main.py     seats and admit cards
│   │   │   ├── exam/main.py           sheets and scoring
│   │   │   ├── results/main.py        publication and lookups
│   │   │   └── notify/main.py         notifications
│   │   └── shared/             code used by every service
│   │       ├── app.py          base web app with /health and /ready
│   │       ├── service.py      a service with its database and outbox relay
│   │       ├── config.py       settings read and checked with Pydantic
│   │       ├── events.py       the versioned message envelope
│   │       ├── outbox.py       saves events with data, then publishes them
│   │       ├── broker.py       RabbitMQ queues, retry queues, dead-letter queues
│   │       ├── consumer.py     handles each message once, retries failures
│   │       ├── clock.py        time that tests can move, shared through Redis
│   │       ├── trace.py        one ID carried across requests and messages
│   │       ├── logs.py         JSON logs including the trace ID
│   │       ├── database.py     SQLAlchemy connection and readiness check
│   │       └── models.py       outbox and inbox tables
│   ├── migrations/             Alembic database changes
│   │   ├── env.py              connects Alembic to a database
│   │   ├── script.py.mako      template for new migrations
│   │   └── versions/0001_messaging_tables.py
│   ├── tests/
│   │   ├── test_app.py             health and readiness behaviour
│   │   ├── test_gateway_status.py  one dead service does not hide the others
│   │   ├── test_messaging.py       crashes, duplicates, retries, dead letters
│   │   ├── test_clock_and_trace.py test clock, trace ID, newer message shapes
│   │   └── conftest.py             a throwaway database and connections per test
│   ├── migrate.py              migrates every service database
│   ├── alembic.ini             Alembic settings
│   ├── pyproject.toml          test and lint settings
│   ├── requirements.txt        libraries needed to run
│   └── requirements-dev.txt    extra libraries for tests and lint
├── frontend/                   React + Vite + TypeScript web app
│   ├── src/
│   │   ├── main.tsx            starts the app
│   │   ├── App.tsx             page addresses
│   │   ├── theme.css           colours and layout
│   │   ├── roles.ts            roles and their tasks
│   │   ├── api.ts              calls the gateway
│   │   ├── api.test.ts         unit tests for api.ts
│   │   ├── components/Layout.tsx   header, menu and footer
│   │   └── pages/              Home, RolePage, SystemStatus, NotFound
│   ├── index.html              the web page shell
│   ├── package.json            libraries and commands
│   ├── tsconfig.json           TypeScript settings
│   └── vite.config.ts          development server settings
├── docker/
│   ├── backend.Dockerfile      builds the backend image and the test image
│   ├── frontend.Dockerfile     tests and builds the web app, served by nginx
│   ├── nginx.conf              serves the app and forwards /api to the gateway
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

Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Redis, RabbitMQ, SeaweedFS (S3-compatible), Docker Compose and GitHub Actions. The frontend uses React, Vite and TypeScript, served by nginx.

**Departure from the brief:** the brief lists Node.js, Express, TypeScript, and Prisma or Drizzle. This backend uses Python instead. A question about this has been sent to the organisers.

## Messaging

```
service: change data + outbox row, one transaction
relay:   outbox -> RabbitMQ (confirmed) -> mark published
consumer: inbox row + effect, one transaction -> acknowledge
failure:  retry after 5 s, 30 s, 5 min -> dead-letter queue + ALERT log line
```

- Delivery is at least once; the inbox makes a repeat harmless.
- An event with no subscriber is kept in `events.unrouted`.
- Each consumer is listed in `SUBSCRIPTIONS` in `broker.py`. The list is empty until the first feature.
- Event order is not guaranteed; consumers must use `sequence`.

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
| Web app | http://127.0.0.1:5173 |
| Gateway | http://127.0.0.1:8080 |
| RabbitMQ screen | http://127.0.0.1:15672 |
| PostgreSQL | 127.0.0.1:5433 |

Local defaults work without any configuration. To override them, copy `.env.example` to `.env` **before the first start**; database logins are created only when the volume is new. These defaults are for local use only.

Stop with `docker compose down` (add `-v` to delete all local data).

### Frontend development

With the platform running, and Node 24 or later:

```bash
cd frontend && npm ci && npm run dev
```

Stop the `web` container first (`docker compose stop web`), because both use port 5173.

### Colours

Navy for headings and header, blue for actions, saffron for focus and accent. Green, red and amber show state, always together with words.

## Test it

```bash
docker compose run --rm --build tests
```

With the stack running, check that no service can reach another's database:

```bash
./docker/check-isolation.sh
```

The messaging tests need the Docker services, so they are skipped outside the command above.

Without Docker, using a virtual environment (Python 3.13):

```bash
cd backend && python3.13 -m venv .venv
```

```bash
source .venv/bin/activate && pip install -r requirements-dev.txt
```

```bash
ruff check . && pytest
```

## Known limitations

- Alerts are log lines only. Nothing sends them to a person yet.
- There is no tool yet to replay a dead-letter queue.
- The broker's limit for messages that crash a consumer is configured but not tested.
- Published outbox rows are never cleaned up (they are the event history).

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
