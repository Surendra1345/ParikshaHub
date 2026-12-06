# Operations

## Start, stop, check

```bash
docker compose up -d --build --wait
```

```bash
curl http://127.0.0.1:8080/status
```

```bash
docker compose logs -f --tail 100
```

Logs are one JSON object per line and carry a `trace_id`. Search for `ALERT` for things a person must act on: a second captured payment, an unreadable or repeatedly failing message, a candidate no channel reached.

## Scaling workers

Workers take work from a queue, so more copies share it without other changes.

```bash
docker compose up -d --scale scoring-worker=4 --scale admit-card-worker=4
```

`RESULTS_PROCESSES` (default 3) sets the number of processes answering result lookups. Each holds up to 8 database connections; keep the total below PostgreSQL's limit of 100 and watch memory.

## Settings for a server

Copy `.env.example` to `.env` before the first start, replace every value, and start with both files:

```bash
docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build --wait
```

The start stops if a secret is missing or still an example value, and fault switches are off. Keep `CANDIDATE_KEY_SECRET` for the life of the data. Publish only the web port, behind TLS; the gateway, database and RabbitMQ screen ports are bound to the machine itself. The [README](../README.md#on-a-server) lists the other settings.

## When things break

| Symptom | Check | Action |
|---|---|---|
| A service is unhealthy | `docker compose ps`, its logs | `docker compose restart <service>`; queued work waits |
| Messages in a `.dlq` queue | RabbitMQ screen, port 15672 | Fix the cause, then move the messages back to the main queue |
| Events in `events.unrouted` | RabbitMQ screen | Expected for events without a consumer ([events.md](events.md)) |
| Payments stay unsettled | Finance screen | The payment worker keeps asking; check the gateway |
| Hub says it sent sheets that are missing | `GET /exam/batches/{id}` | Send the listed sheets again |
| Candidates not reached | `GET /notify/unreached` | Contact them another way |
| A key is refused: sheets are not read | `GET /exam/outstanding` | Rescan or review; or leave the sheet out on the controller screen |
| A centre cannot be used | | Close it on the allocation screen, then run, activate and release |
| A published result is wrong | | Publish a new key or revision with a reason; earlier ones stay listed |
| A department has not received a notice | `GET /results/department-notices` | Nothing to resend: it is retried until accepted; contact the department |
| A worker dies | | Nothing: the broker redelivers and the batch runs again |

There is no automated backup, metrics dashboard or alert delivery. On a server, at least dump the databases before allocation and before publication:

```bash
docker compose exec -T postgres pg_dumpall -U postgres > backup.sql
```

## Rough monthly cost

An estimate for running at this scale in one cloud region, not a quotation: list prices change and were not checked for this document. Amounts are in rupees.

| Part | Ordinary month | Exam peak weeks |
|---|---|---|
| Application and worker servers (2 × 4 vCPU, 16 GB; 8 in peaks) | 25,000 | 1,00,000 |
| Managed PostgreSQL with a standby (4 vCPU, 32 GB; larger in peaks) | 35,000 | 70,000 |
| RabbitMQ (3 nodes) and Redis | 20,000 | 20,000 |
| Object storage (about 20 lakh cards and sheet images) and traffic | 3,000 | 12,000 |
| Load balancer, logs, monitoring, backups | 8,000 | 15,000 |
| **Total** | **about 90,000** | **about 2,20,000** |

Messages are the larger cost and are per exam, not per month: at an assumed ₹0.15 an SMS and ₹0.35 a WhatsApp message, each notice to 9 lakh candidates costs about ₹1.4 lakh by SMS or ₹3.2 lakh by WhatsApp.

## Measured numbers

All on one laptop (Apple silicon, 8 GB memory, about 4 GB given to Docker) running every service, the databases and the load generator together. They show behaviour, not the capacity of a server.

| What | Measured |
|---|---|
| Seat allocation, 903,001 candidates | 4.6 min and 3.0 min, identical results, worker about 1 GB at peak |
| Admit cards, 2 workers | 16 to 23 cards a second |
| Rescoring in scenario 10 with 2 injected worker kills (3,000 sheets) | 12.6 s to the new merit list |
| Result lookups, 9 lakh results, 100 connections, first version | 25 a second while a department list was open; 116 after indexing it (1 process, through the gateway) |
| Same, 3 result processes, direct from the web server, best run | 365 a second, p50 209 ms, p95 681 ms, p99 1.3 s, no failures |
| Same, 3 result processes, fresh clone of `dev` on 8 cores and 4 GB given to Docker (2026-12-06), load generator on the same laptop | 523 a second, p50 139 ms, p95 427 ms, p99 697 ms, no failures |
| Same, with `exam` and `scoring-worker` stopped | 554 a second, p50 129 ms, p95 436 ms, p99 881 ms, no failures; the test needs 556 and so reports a failure by 2 |
| Same as the best run above, repeated while the laptop was swapping heavily | As low as 63 a second, with failures; 6 processes ran out of memory |

### What these mean

- **Admit cards are the slowest step.** At about 20 a second, 9 lakh cards take over 12 hours with two workers. They are released days ahead, but a server run needs more workers, and the speed-up has not been measured.
- **The result lookup target (556 a second on average) is almost met, not met.** The laptop reached 554 a second with no failures when the exam and scoring services were stopped, and 523 with everything running. The load generator shares the laptop, so a server with the generator elsewhere should do better; that has not been measured.
- **9 lakh notices in 30 minutes has not been measured, and SMS alone cannot do it.** SMS is paced at 95 a second, so 9 lakh would take about 2.6 hours; the target depends on WhatsApp, whose capacity is unknown. Payment and card-release messages share the queue, and mail is sent one at a time beside it.
- Scoring all 9 lakh sheets has not been run.

## Load test

```bash
docker compose run --rm --build loadtest --rows 900000 --seconds 60
```

It adds published test results, reads random candidates through the web server for the given time after a warm-up, prints throughput and latency, removes the rows, and fails if there were errors or fewer than 556 lookups a second. Stop `exam` and `scoring-worker` first to show that lookups do not depend on them.
