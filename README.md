# ParikshaHub

A platform that takes a government recruitment exam from application to final selection: fees, seat allocation, admit cards, answer sheet scanning, scoring, objections, results and notifications.

## Status

**Folder structure only. Nothing runs yet.** This section is updated with every change.

| Item | State |
|---|---|
| Folder structure | Done |
| One-command setup | Not started |
| Scenarios 1, 2, 4, 7, 10 | Not started |
| Live URL and video | Not available yet |

## Planned stack

React and Vite, Node.js with Express and TypeScript, PostgreSQL with Drizzle, Redis, RabbitMQ, an S3-compatible store, npm workspaces, Docker Compose and GitHub Actions.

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
