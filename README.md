# ParikshaHub

A platform that takes a government recruitment exam from application to final selection: fees, seat allocation, admit cards, answer sheet scanning, scoring, objections, results and notifications.

## Status

**The platform starts and each service answers health checks. No exam features yet.** This section is updated with every change.

| Item | State |
|---|---|
| Folder structure | Done |
| One-command setup (gateway, 5 services, PostgreSQL, Redis, RabbitMQ, S3 store) | Done |
| One database and login per service | Done, checked by a script |
| CI (lint, types, tests, stack start) | Added |
| Messaging, workers, simulators, web app, demo data | Not started |
| Scenarios 1, 2, 4, 7, 10 | Not started |
| Live URL and video | Not available yet |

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
./infra/postgres/check-isolation.sh
```

With Node 24 or later installed: `npm ci` then `npm run check`.

## Known limitations

- `/ready` checks a service's own database only, not Redis, RabbitMQ or the S3 store.
- The S3 store has no access control yet. It is not published to the host.
- SeaweedFS is used as the S3 store because the MinIO images tried could not be pulled.

## Stack

Some of these are planned and not yet in the code.

React and Vite, Node.js with Express and TypeScript, PostgreSQL with Drizzle, Redis, RabbitMQ, SeaweedFS (S3-compatible), npm workspaces, Docker Compose and GitHub Actions.

## Folder structure

| Folder | Purpose |
|---|---|
| [`apps/web`](apps/web/README.md) | Web app |
| [`services/gateway`](services/gateway/README.md) | API gateway |
| [`services/registration`](services/registration/README.md) | Registration and payments |
| [`services/allocation`](services/allocation/README.md) | Allocation and admit cards |
| [`services/exam`](services/exam/README.md) | Exam and scoring |
| [`services/results`](services/results/README.md) | Results |
| [`services/notify`](services/notify/README.md) | Notifications |
| [`packages/platform`](packages/platform/README.md) | Platform library |
| [`packages/contracts`](packages/contracts/README.md) | Contracts |
| [`simulators/payment-gateway`](simulators/payment-gateway/README.md) | Payment gateway simulator |
| [`simulators/sms-vendor`](simulators/sms-vendor/README.md) | SMS vendor simulator |
| [`simulators/whatsapp-vendor`](simulators/whatsapp-vendor/README.md) | WhatsApp vendor simulator |
| [`simulators/scan-hub`](simulators/scan-hub/README.md) | Scanning hub simulator |
| [`simulators/department`](simulators/department/README.md) | Department simulator |
| [`tools/scenario-runner`](tools/scenario-runner/README.md) | Scenario runner |
| [`tools/load-test`](tools/load-test/README.md) | Load test |
| [`tools/seed`](tools/seed/README.md) | Seed data |
| [`tests/scenarios`](tests/scenarios/README.md) | Scenario tests |
| [`tests/invariants`](tests/invariants/README.md) | Invariant tests |
| [`infra/docker`](infra/docker/README.md) | Docker |
| [`infra/postgres`](infra/postgres/README.md) | PostgreSQL |
| [`docs`](docs/README.md) | Documents |

## Git workflow

- `dev` is the default branch; `main` is the release branch.
- Each piece of work has its own branch from `dev` and a pull request into `dev`.
- The repository owner reviews and merges.
- Every pull request updates this README.

## AI use

AI tools (Claude Code) are used for design and code. Changes are reviewed by the author before merge.
