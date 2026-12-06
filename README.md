# ParikshaHub

A platform that takes a government recruitment exam from application to final selection: fees, seat allocation, admit cards, answer sheet scanning, scoring, objections, results and notifications.

## What makes this build different

- **Failures are shown, not claimed.** Workers can be killed mid-run and the events are retried with nothing lost or duplicated (scenarios 4, 11 and 16 are runnable).
- **Measured load numbers** are in `docs/operations.md`, including where the target is missed.
- **Exam-day edge cases** (damaged, missing, corrupt and withdrawn sheets; doubtful answers reviewed by scanning staff) are listed with what is and is not covered in `docs/solution.md`.
- **The subject expert can never see a candidate sheet**, enforced and tested (403).
- **Scoring in quarter-marks**, normalised across shifts, with merit tie-breaks and revisions published at a release time.
- **Admit-card QR checks without exposing personal data.**
- **Real SMTP mail and Twilio WhatsApp** are supported alongside the local Mailpit mailbox.

## Documents

| Document | Content |
|---|---|
| [docs/solution.md](docs/solution.md) | Requirements, conflicts and decisions, architecture, ADRs, scenarios, bugs, AI use |
| [docs/events.md](docs/events.md) | Events, producers, consumers and delivery rules |
| [docs/openapi.yaml](docs/openapi.yaml) | API, generated from the code |
| [docs/operations.md](docs/operations.md) | Running, scaling, failures, measured numbers |
| [docs/system-design.pdf](docs/system-design.pdf) ([html](docs/system-design.html)) | System design: HLD, LLD, load balancing, tech stack, user flows |

## Status

**The path from application to published result works, including the five minimum scenarios (1, 2, 4, 7, 10) and scenarios 3, 11, 12, 13 and 16.** Scenarios 5 and 9 (photos, objections) are not built. This section is updated with every change.

| Item | State |
|---|---|
| Folder structure (backend, frontend, docker) | Done |
| One-command setup (gateway, 5 services, PostgreSQL, Redis, RabbitMQ, S3 store) | Done |
| One database and login per service | Done, checked by a script |
| CI (lint, tests, stack start) | Added |
| Database migrations (outbox and inbox tables) | Done |
| Messaging: outbox relay, inbox, retries, dead-letter queues | Done |
| Test clock and fault controls under `/test`; trace ID | Done |
| Demo data loaded on start | Done |
| Department simulator; signed selection notices, sent until accepted | Done |
| Scenarios 11 (scoring crash), 12 (result day), 13 (SMS limit and loss), 16 (corrupt sheet) | Done: scenario runner |
| Admit card prints the registration number (the application ID only for cards made before this change) | Done |
| Scenario 18: merit list checked against history, or deleted and rebuilt from it; each result carries a fingerprint (controller screen, `GET /exam/revisions/{n}/verify`, `POST /exam/revisions/{n}/rebuild`) | Done |
| Scenario 17: an event in an older, current and newer shape is read by three services (`tests/test_event_versions.py`) | Done |
| Invariants 2 to 4 under random action sequences, checked after every step (`tests/test_random_sequences.py`, 16 seeds) | Done |
| Scenario 14: a corrected revision after publication (same key, sheets left out of one shift's statistics), published and sent to every affected department, with one department down for a day (controller screen, `POST /exam/revisions/{n}/correct`) | Done |
| Answer key per shift (optional; the shared key covers any shift without one) | Done |
| Web app: home, role pages, system status, application form, fee payment, results and staff screens | Done |
| Posts catalogue (40 departments, 3,200 vacancies) and post preferences | Done |
| Applications and fee payment (with reconciliation and automatic refund of a second capture) | Done; no waivers yet |
| Payment gateway simulator and payment worker | Done |
| Scenario 1 (timeout, repeated and late callback) | Done: automated test and scenario runner |
| Scan hub and messaging simulators, seeded demo data | Done |
| Seat allocation: centres, runs, checks, activation, controller screen | Done |
| Scenario 2 (nine lakh candidates seated, rerun identical) | Done: automated tests and scenario runner |
| Admit cards: PDF with QR code, batch workers, download, replacement, gate check | Done; no photograph yet |
| Scenario 4 (workers killed during generation) | Done: automated test and scenario runner |
| Answer sheet upload, reading, rescan and review; scanning hub simulator | Done; scanning staff see the sheet beside what was read |
| Paper of 75 questions; exam day command; candidate sees answers question by question | Done |
| Scenario 7 (broken, damaged and repeated uploads) | Done: automated test and scenario runner |
| Scoring, revised keys, normalisation, merit list and post selection | Done |
| Result publication at a set time, with reasons and earlier revisions | Done |
| Notifications by WhatsApp and SMS with fallback; vendor simulator | Done |
| Scenario 10 (revised key, with scoring workers killed) | Done: automated test and scenario runner |
| Load test of result lookups | Done; target not yet shown, see operations |
| Solution, events, API and operations documents | Done |
| Result page without sign-in, for result day | Done |
| Applicant accounts by email, with a four-step application | Done |
| Payment and admit card messages by phone and mail, shown in the account | Done |
| Staff email logins; controller's applicant list | Done |
| Sheets accepted only for paid candidates; absent, lost or unreadable sheets can be left out | Done; attendance records not built |
| Scenario 3 (a centre cancels): seats and cards of everyone else kept | Done: automated test and scenario runner |
| Server settings: refuses published secrets, fault switches off | Done |
| Live URL | Not provided: the organisers said a live deployment is not required. Run it locally with the steps below |
| Video | Linked in the submission form |

## Project structure

```
parikshahub/
├── docs/                       solution, events, API, operations
├── backend/                    Python 3.13 + FastAPI
│   ├── app/
│   │   ├── services/           one folder per service, each started separately
│   │   │   ├── gateway/
│   │   │   │   ├── main.py     the gateway app and /status
│   │   │   │   ├── status.py   asks every service whether it is ready
│   │   │   │   ├── controls.py test clock and fault switches
│   │   │   │   └── proxy.py    forwards requests to a service
│   │   │   ├── registration/       applications and payments
│   │   │   │   ├── main.py         the service app
│   │   │   │   ├── api.py          apply, pay, view, gateway callback
│   │   │   │   ├── payments.py     the fee rules
│   │   │   │   ├── models.py       applicant, payment, signal and refund tables
│   │   │   │   ├── gateway_client.py  calls the payment gateway
│   │   │   │   ├── worker.py       reconciles payments and sends refunds
│   │   │   │   └── config.py       settings
│   │   │   ├── allocation/         seats and admit cards
│   │   │   │   ├── main.py         the service app
│   │   │   │   ├── api.py          centres, runs, activation (staff only)
│   │   │   │   ├── allocate.py     the allocation rules, a pure function
│   │   │   │   ├── runs.py         stores, runs, checks and activates
│   │   │   │   ├── worker.py       takes in paid candidates and runs allocations
│   │   │   │   ├── cards.py        queues and generates admit cards
│   │   │   │   ├── card_pdf.py     draws a card and signs its QR code
│   │   │   │   ├── card_api.py     candidate download and gate check
│   │   │   │   ├── card_worker.py  admit card worker
│   │   │   │   ├── config.py       settings
│   │   │   │   ├── demo.py         seeded made-up centres and candidates
│   │   │   │   └── models.py       centre, candidate, run and seat tables
│   │   │   ├── exam/               sheets, scoring and merit
│   │   │   │   ├── main.py, api.py, config.py
│   │   │   │   ├── ingest.py       declares, receives, reads and reviews sheets
│   │   │   │   ├── sheet_image.py  reads the simplified sheet
│   │   │   │   ├── ingest_worker.py, scoring_worker.py
│   │   │   │   ├── marking.py      marking, normalisation and merit (pure)
│   │   │   │   ├── scoring.py      keys, scoring batches, revisions, publication
│   │   │   │   └── models.py       batch, sheet and upload attempt tables
│   │   │   ├── results/            publication.py, api.py, worker.py, models.py
│   │   │   └── notify/             delivery.py, vendor.py, worker.py, models.py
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
│   │       ├── signing.py      signs and checks callbacks
│   │       ├── lookup.py       hash for finding a result on result day
│   │       ├── staff.py        staff sessions and machine token
│   │       ├── storage.py      reads and writes files in the S3 store
│   │       ├── districts.py    the 30 fictional districts
│   │       ├── departments.py  department codes and notice signatures
│   │       ├── faults.py       names of fault switches
│   │       ├── posts.py        departments, posts, duties, vacancies and pay
│   │       ├── database.py     SQLAlchemy connection and readiness check
│   │       └── models.py       outbox and inbox tables
│   │   ├── simulators/             payment_gateway, scan_hub (draws sheets), messaging (SMS and WhatsApp), department
│   │   └── tools/              scenario runner, demo data, exam day, load test, API document generator, server secrets check
│   ├── migrations/             Alembic database changes
│   │   ├── env.py              connects Alembic to a database
│   │   ├── script.py.mako      template for new migrations
│   │   └── versions/
│   │       ├── shared/         tables every service has
│   │       ├── registration/   tables only registration has
│   │       ├── allocation/     tables only allocation has
│   │       ├── exam/           tables only exam has
│   │       ├── results/        tables only results has
│   │       └── notify/         tables only notify has
│   ├── tests/
│   │   ├── test_app.py             health and readiness behaviour
│   │   ├── test_gateway_status.py  one dead service does not hide the others
│   │   ├── test_messaging.py       crashes, duplicates, retries, dead letters
│   │   ├── test_payments.py        scenario 1 and invariant 1, including random actions
│   │   ├── test_application_form.py  what an application must contain
│   │   ├── test_allocation.py      scenario 2, seat rules and keeping seats, on random inputs
│   │   ├── test_admit_cards.py     scenarios 4 and 5, card replacement, QR signatures
│   │   ├── test_ingest.py          scenario 7 and invariant 4 on random uploads
│   │   ├── test_scoring.py         scenario 10, marking and merit rules
│   │   ├── test_publication.py     release time and notification rules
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
│   │   ├── applications.ts     application data and calls
│   │   ├── districts.ts        the district list shown in the form
│   │   ├── posts.ts            loads posts and checks qualification
│   │   ├── *.test.ts           unit tests
│   │   ├── cards.ts            admit card calls
│   │   ├── components/             Layout, ExamInfo, PostChoices, AdmitCard, SheetImage
│   │   └── pages/              Home, Posts, Apply, ApplicationForm, Allocation, Verify, RolePage, SystemStatus, Results, NotFound
│   ├── index.html              the web page shell
│   ├── package.json            libraries and commands
│   ├── tsconfig.json           TypeScript settings
│   └── vite.config.ts          development server settings
├── docker/
│   ├── backend.Dockerfile      builds the backend image and the test image
│   ├── frontend.Dockerfile     tests and builds the web app, served by nginx
│   ├── nginx.conf              serves the app, forwards /api to the gateway and result lookups to results
│   ├── check-isolation.sh      checks no service reaches another's database
│   └── postgres/
│       ├── Dockerfile          PostgreSQL with the startup script built in
│       └── 01-databases.sh     creates one database and login per service
├── .github/
│   ├── workflows/ci.yml            checks run on every pull request
│   └── pull_request_template.md    headings for PR descriptions
├── docker-compose.yml          starts the whole platform with one command
├── docker-compose.server.yml   extra settings for a server
├── .env.example                settings you may override
├── .gitignore                  files Git must not store
├── .dockerignore               files Docker must not copy
└── README.md                   this file
```

## Services

| Service | Responsible for |
|---|---|
| gateway | Entry point. Login, roles, routing and trace ID (planned) |
| registration | Applications and fees; waivers, objection payments and their refunds (planned) |
| allocation | Centres, seats, allocation and admit cards |
| exam | Sheet uploads, attendance, answer keys, scoring, merit (planned) |
| results | Publication, result lookup from its own copy, department notices |
| notify | SMS, WhatsApp and mail to candidates; alert mails to staff |

## Stack

Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Redis, RabbitMQ, SeaweedFS (S3-compatible), Docker Compose and GitHub Actions. The frontend uses React, Vite and TypeScript, served by nginx.

**Departure from the brief:** the brief lists Node.js, Express, TypeScript, and Prisma or Drizzle. This backend uses Python instead. The choice is explained in `docs/solution.md`.

## Messaging

```
service: change data + outbox row, one transaction
relay:   outbox -> RabbitMQ (confirmed) -> mark published
consumer: inbox row + effect, one transaction -> acknowledge
failure:  retry after 5 s, 30 s, 5 min -> dead-letter queue + ALERT log line
```

- Delivery is at least once; the inbox makes a repeat harmless.
- An event with no subscriber is kept in `events.unrouted`.
- Each consumer is listed in `SUBSCRIPTIONS` in `broker.py`. So far: `allocation.intake` (FeeSettled) `allocation.run` (AllocationRequested) `admitcard.bulk`, `ingest.sheet`, `exam.intake`, `scoring.batch`, `scoring.merit`, `results.intake`, `notify.intake`, `notify.results`, `notify.cards` and `notify.alerts` (see `broker.py`).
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
| Test mail inbox | http://127.0.0.1:8025 |
| PostgreSQL | 127.0.0.1:5433 |

Local defaults work without any configuration. To override them, copy `.env.example` to `.env` **before the first start**; database logins are created only when the volume is new. These defaults are for local use only.

Stop with `docker compose down` (add `-v` to delete all local data).

### Demo data

The first start of an empty platform loads made-up data through the public interfaces: 30 centres, 21 paid applicants with seats and admit cards, and one applicant who has not paid. Each has an account (`candidate3@example.com` to `candidate22@example.com` use the same demo password) and a registration number, so the exam day command sends a sheet for every one of them. It is skipped if the platform already holds data, and switched off with `DEMO_DATA=false` (always off on a server).

| Demo applicant (local) | Password | State |
|---|---|---|
| `demo@example.com` | `demo-password-1` | Paid, admit card released |
| `demo2@example.com` | `demo-password-1` | Applied, fee not paid |

Staff logins are listed under [Sign-in and demo logins](#sign-in-and-demo-logins). To take these candidates through to results, run [the exam day command](#exam-day).

### Test clock and fault switches

For reviewers and the scenario runner. All need the machine token (`x-staff-token`, locally `local_staff_only`) and exist only while `FAULTS_ENABLED` is true.

| Request (through the gateway) | Effect |
|---|---|
| `GET`, `PUT`, `DELETE /test/clock` | Read, set (`{"now": "2027-02-01T10:00:00+05:30"}`) or reset the time every service uses |
| `PUT /test/faults/payments/{applicant_id}` | Slow answers, missing or repeated callbacks, a disagreeing status query |
| `POST /test/payments/orders/{order_id}/callback` | Send the gateway's callback again |
| `PUT /test/faults/messaging` | Loss percentage and per-second limit of SMS and WhatsApp |
| `GET /test/messaging/ledger` | What the vendors received, refused and got twice |
| `PUT /test/faults/departments` | `{"down": ["D01"]}`: those department servers refuse notices |
| `GET /test/departments/{code}/notices` | What a department's server holds |
| `PUT /test/faults/workers/{admit-card or scoring}` | `{"key": "<run ID or key version>", "kills": 2}`: workers kill themselves mid-job |
| `PUT /test/faults/exam` | `{"down": true}`: the exam service refuses every request |

To set the clock:

```bash
curl -X PUT http://127.0.0.1:8080/test/clock -H "x-staff-token: local_staff_only" -H "content-type: application/json" -d '{"now":"2027-02-01T10:00:00+05:30"}'
```

```bash
curl -X DELETE http://127.0.0.1:8080/test/clock -H "x-staff-token: local_staff_only"
```

A component can also be stopped for real, for example `docker compose stop scoring-worker` or `docker compose kill notify-worker`; queued work waits for it.

## Departments

When a revision becomes visible, each recruiting department whose list of selected candidates changed is sent a signed notice with the whole list and what was added, withdrawn or changed. A notice is sent until the department's server accepts it: after 5 s, then doubling up to hourly, with an `ALERT` line after eight refusals. Notices to one department arrive in revision order. How to verify one is in [docs/events.md](docs/events.md#notices-to-departments).

| Request (through the gateway) | Who | Purpose |
|---|---|---|
| `GET /results/selections` | department (own), or name one | Current selections |
| `GET /results/department-notices` | department (own), controller | Notices and whether they arrived |

### On a server

The local defaults are published in this repository, so a server uses a second file. Copy `.env.example` to `.env`, replace **every** value (at least 12 letters, digits, `-` or `_`), then:

```bash
docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build --wait
```

- Nothing starts while a secret is missing, short or still an example value (`docker compose logs preflight` names it).
- Fault switches are off.
- The web app listens on `127.0.0.1:5173` for a TLS proxy to forward to. `WEB_ADDRESS=0.0.0.0:80` publishes it directly, without TLS.
- Account codes go by mail. Without `SMTP_HOST` in `.env` they stay in the test mail server, readable only on that machine (port 8025), so set a real mail server before anyone else registers.
- Database passwords take effect only when the volume is new.

## Application and fee

See what can be applied for at http://127.0.0.1:5173/posts. Selecting a post opens the application with it as the first preference. Apply at http://127.0.0.1:5173/apply, after signing in. The form has four steps (personal; contact and education; posts and districts; review); the fee is paid from the account page.

The catalogue has 40 departments, 120 posts and 3,200 vacancies, each with duties, minimum qualification and pay. All of it is made up (`GET /registration/posts`). An applicant chooses one to five posts in order of preference and only those the qualification allows; the server checks this too.

| Section | Asked for |
|---|---|
| Personal | Full name, guardian's name, date of birth (18 or older), gender |
| Contact | Email (the account's, already filled in), mobile number, address, PIN code, home district |
| Education | Highest qualification |
| Posts | One to five, in order of preference |
| Exam centre | Three different districts in order of preference |
| Accessibility (optional) | Wheelchair accessible room, scribe |
| Declaration | Must be ticked |

The server checks the same rules as the form. The districts are 30 fictional names. The minimum age of 18 is an assumption; the brief gives none. `FeeSettled` carries the district and post preferences and accessibility needs for seat allocation.

| Request (through the gateway) | Purpose |
|---|---|
| `POST /registration/applications` | Apply without an account: operators and the scenario runner only (machine token) |
| `POST /registration/applications/{id}/payment` | Start or reuse the fee order (`x-applicant-token`) |
| `GET /registration/applications/{id}` | Status, orders, gateway messages, refunds (`x-applicant-token`) |
| `POST /registration/payments/callback` | Used by the gateway; signed with HMAC (`x-signature`) |

How the fee is taken once (invariant 1):

- The database allows one open order and one captured fee per application.
- An order is saved before the gateway is called. A timeout leaves it pending, and paying again reuses it.
- Repeated and late callbacks are recorded and change nothing. A failure never undoes a success.
- The payment worker asks the gateway about open orders after 30 s, 2 min, 10 min, then hourly.
- A success arriving after a failure is accepted. If another order was already captured, the extra one is refunded once, using the refund ID as the gateway's idempotency key.
- The first capture saves a `FeeSettled` event in the same transaction.

Scale the worker:

```bash
docker compose up -d --scale payment-worker=2
```

## Applicant accounts, payment page and account page

1. Anyone can browse the posts. Applying asks the visitor to sign in or create an account with an email address: a 6-digit code is mailed, then a password is chosen. **In a local run no mail leaves the computer: read it at http://127.0.0.1:8025.**
2. One account holds one application, which gets a registration number (`PH26-…`). Sign in later at `/login` from any device. Five wrong passwords lock the account for 15 minutes; a forgotten password is reset with a mailed code.
3. `/dashboard` shows the application, fee, admit card and result, and says what each is waiting for.
4. **Pay ₹500** opens a simulated gateway page (`/pay/…`): choose a method, then approve, decline or leave it pending. No card or bank details are asked for. A paid fee has a printable receipt.

| Request | Purpose |
|---|---|
| `POST /registration/accounts/code` | Mail a code (valid 10 minutes, five guesses, one every 30 s) |
| `POST /registration/accounts` | Create an account with email, password and code |
| `POST /registration/accounts/login`, `POST /registration/accounts/password` | Sign in; set a new password |
| `GET /registration/account` | The account and its application (`x-account-token`) |
| `POST /registration/account/application` | Submit the application (`x-account-token`) |
| `GET`, `POST /gateway-checkout/{order}` | The simulator's payer page (web server only) |

The code proves the email address; the mobile number is only checked for format. A request for a code is answered the same way whether or not the address has an account. To send real mail, set `SMTP_HOST` and the other `SMTP_` values in `.env` (see `.env.example`).

Passwords are stored as salted scrypt hashes, computed off the request loop; registration runs two processes (`REGISTRATION_PROCESSES`). The candidate's access key is derived from `CANDIDATE_KEY_SECRET` and the applicant ID; changing that secret locks every account out of its records, and a password reset does not change the key. The account session lasts 8 hours. Registrations made before email accounts cannot sign in; their data is kept.

An admit card appears only after the controller runs seat allocation, activates it and releases cards. A candidate who pays after a run waits for the next one.

## Real mail and WhatsApp

A local run sends nothing outside the computer. Both can be switched on with a `.env` file beside `docker-compose.yml` holding only the lines needed, followed by `docker compose up -d`. `.env` is ignored by Git.

**Mail (any SMTP server).** With Gmail, create an app password in the Google account (it needs 2-step verification):

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_USER=your-address@gmail.com
SMTP_PASSWORD=your-app-password
MAIL_FROM=ParikshaHub <your-address@gmail.com>
```

Account codes and notices then reach real inboxes. Addresses at `example.com`, `example.net`, `example.org`, `*.test`, `*.example`, `*.invalid` and `*.localhost` still go to the test inbox, so demo candidates, staff alerts and scenario runs mail nobody.

**WhatsApp (Twilio).** In a Twilio account, open the WhatsApp sandbox and send its `join …` message from your phone:

```
TWILIO_ACCOUNT_SID=from-the-Twilio-console
TWILIO_AUTH_TOKEN=from-the-Twilio-console
WHATSAPP_REAL_NUMBERS=your-10-digit-number
```

Only the listed numbers (comma separated) get real messages; every other number goes to the simulator, because made-up numbers can belong to real people. Register a candidate with a listed number and pay the fee to get the first message. The sandbox accepts these free-text messages only within 24 hours of your last message to it; beyond that Twilio requires approved templates, which are not built. A message with no delivery receipt in 30 seconds falls back to SMS, which is always simulated. This path is tested against a stand-in for Twilio, not against a Twilio account.

## Seat allocation

Controller screen: http://127.0.0.1:5173/allocation. Sign in as `controller@parikshahub.test` first. Load the demo centres, run the allocation, then activate the run.

Rules (the ordering within groups and the fallback are our assumptions):

1. Candidates needing a wheelchair accessible seat or a scribe are placed first, then everyone else; each group by application time, then ID.
2. Each gets the first preferred district with a suitable seat, in the least filled centre and shift there, so the three shifts fill evenly.
3. If all three are full, the nearest other district in the fixed district list is used and the seat is marked as outside the preferences.
4. A wheelchair user is only ever given an accessible seat. Scribes do not use a seat, but each centre and shift has limited scribe places.
5. If anyone cannot be seated, the run is `INCOMPLETE` and cannot be activated.
6. A new run keeps every seat of the active run that still exists and still suits the candidate. So late payers are added without moving others, and closing a centre (`POST /allocation/centres/{id}/close`, or the controller screen) moves only the people seated there.

Safety:

- Only candidates whose fee is settled are known to allocation.
- A run happens in one transaction. If the worker dies, nothing is saved and the run starts again with the same result.
- The database refuses two candidates in one seat, or two seats for one candidate, within a run. Capacity, accessibility and scribe limits are checked again before activation.
- Only one run can be active.
- Each run stores a fingerprint of its input and output, so two runs can be compared.

Measured on an 8 GB Mac with about 3.8 GB given to Docker, 903,001 candidates and 945,000 seats:

| Measure | Result |
|---|---|
| Full run (two runs) | 4.6 min and 3.0 min, same fingerprint |
| Allocation worker memory | about 1 GB at peak (earlier run) |
| Seated | all; 19,480 outside their preferences |

Scale the worker with `--scale allocation-worker=2`; separate runs then proceed side by side, one run is not split.

## Admit cards

After activating a run, press **Release admit cards** on the controller screen. Each candidate is told that the card is ready and downloads it from their account. The card's QR code opens `/verify`, which checks it live.

- Cards are queued in batches of 100. Each batch is one transaction taken by one worker (two run by default).
- If a worker dies, its batch is delivered again and the files are written again under the same names. Finished batches are untouched.
- The database allows one live card per candidate and one card per version.
- Activating a new allocation withdraws only the cards whose centre, shift or seat changed; their holders are told once, and new cards get the next version.
- The QR code holds a signed card ID and nothing about the person.
- The card prints the exam date, reporting time and start of the shift. The dates are made up (`app/shared/schedule.py`): shift 1 on 16 January 2027 at 10:00, shift 2 at 14:30, shift 3 on 17 January at 10:00; report one hour before.
- Files are kept in the S3 store; the service checks each file's hash before sending it.

Scale the workers:

```bash
docker compose up -d --scale admit-card-worker=4
```

**Urgent reissues.** `POST /allocation/cards/{applicant_id}/regenerate` (controller) revokes one candidate's card and makes the next version on a separate queue, `admitcard.urgent`, read only by `admit-card-urgent-worker`. A bulk run, however long, never delays it. Scenario 5 shows it: with 1,020 bulk cards still waiting, the reissued card was ready in 1 second. No photo upload exists, so nothing but the controller triggers it.

Measured speed on the 8 GB Mac: about 16 to 23 cards a second with two workers, including two injected crashes. Nine lakh cards at that rate would take over 15 hours, so a full release needs more workers on a larger machine or faster drawing. This is not yet tested.

## Answer sheets

All requests need a signed-in role (`x-staff-token`) or the machine token.

| Request (through the gateway) | Purpose |
|---|---|
| `POST /exam/batches` | The hub declares its sheets with a SHA-256 for each file |
| `POST /exam/sheets/{barcode}/image` | Send one file (`x-sha256`) |
| `GET /exam/sheets/{barcode}/image` | Scanning or controller: the stored file, if it is unaltered |
| `GET /exam/sheets/{barcode}` | Scanning or controller: the status and the answers read from one sheet (the expert cannot ask) |
| `GET /exam/batches/{id}` | What is missing, needs a new scan, or waits for review |
| `POST /exam/sheets/{barcode}/review` | A person enters the answers of a doubtful sheet |
| `GET /exam/outstanding` | Sheets holding up scoring, and those left out |
| `POST /exam/sheets/{barcode}/withdraw`, `…/restore` | Controller: leave a sheet out, or put it back |

- A manifest naming anyone who is not a paid candidate is refused as a whole, and the barcodes are listed. The check does not yet compare the seat or shift.
- A missing or unreadable sheet blocks scoring until the controller leaves it out (`ABSENT`, `LOST` or `UNREADABLE`) with a note; it is recorded under the controller's sign-in. If it then arrives it is refused and raises an alert; the controller can put it back, and a new key is needed to include it.
- A file that arrives intact but cannot be read is set aside and the scanning staff are mailed (`ALERT_EMAIL`); the sheets behind it are read as usual.
- A damaged file is refused; a repeated file changes nothing.
- After a broken connection the hub asks what is missing and sends only that.
- A different image of a sheet already received is refused and raises an alert. Only a sheet that could not be read accepts a new scan.
- The ingest worker reads each sheet once. Faint marks go to a person.
- The sheet is a simplified image with one fixed cell for each of 75 questions and 4 options. Real scanning is out of scope.
- On the scanning screen the operator opens a doubtful sheet (or any sheet by barcode), sees its bubbles beside what was read, and corrects the answers.
- The paper is scaled down: the brief has 150 questions and a different paper for each shift; this build has 75, and a key can carry its own answers for each shift (shifts without one use the shared answers). A database that already holds 100-question sheets or keys cannot be scored with this version: start from empty volumes (`docker compose down -v` deletes all local data).

### Exam day

Candidates with a released admit card can be made to sit the examination. The command draws a made-up paper for each, declares it as a hub would and uploads it. It prints a made-up answer key to paste into the expert's screen.

```bash
docker compose run --rm exam-day --all
```

For one candidate, with question 7 marked faintly so that it goes to the scanning operator:

```bash
docker compose run --rm exam-day PH26-1A2B3C4D --faint 7
```

Replace the registration number with one shown in an applicant's account. The same candidate always gets the same paper.

## Sign-in and demo logins

Staff sign in at `/staff` with an email address and password given to them. There is no staff sign-up. The gateway returns a signed session (8 hours) naming the person and role; every service checks it. Sheet reviews and withdrawals are recorded under that name. Applicants use their own accounts (below). While a staff member is signed in, the posts, applying and the other candidate pages are hidden and lead back to the staff desk.

| Email | Local password | Can |
|---|---|---|
| `controller@parikshahub.test` | `local_controller` | Applicant list, centres, allocation, admit cards, publication, notification state |
| `expert@parikshahub.test` | `local_expert` | Publish answer keys |
| `scanning@parikshahub.test` | `local_scanning` | Sheet uploads and manual review |
| `finance@parikshahub.test` | `local_finance` | Payments, refunds, unsettled orders |
| `department@parikshahub.test` | `local_department` | Selection list of the Revenue department only |

These addresses and passwords exist only for local runs. A server sets `STAFF_DOMAIN`, `PASSWORD_*`, `SESSION_SECRET` and `STAFF_TOKEN` (machine access for the scenario runner) in `.env`. There is one login per role, no lockout and no log of staff actions.

The controller's screen lists applicants fifty at a time, with search and a fee filter: paid or not, seat, admit card, and whether the "card is ready" message went out.

| Request (through the gateway) | Who | Purpose |
|---|---|---|
| `GET /registration/staff/applicants` | controller | One page of applicants |
| `POST /allocation/cards/status` | controller | Seat and card of up to 100 applicants |
| `POST /notify/notices/status` | controller | Their card messages |

## Messages to applicants

| When | Message |
|---|---|
| Fee captured | Fee received |
| Admit card generated (each new version) | Your admit card is ready |
| A new allocation changes a seat | Your seat has changed; the old card is not valid |
| Result released | Your result is available |

- Each goes once to the phone (WhatsApp first, SMS if no receipt) and once by mail. Locally both are simulated: the vendor in `messaging`, mail at http://127.0.0.1:8025.
- A mail server gives no receipt, so a mail that may have gone is not sent again.
- A message waits until the notify service has heard how to reach the candidate.
- SMS is paced at 95 a second across all copies of the worker (`SMS_PER_SECOND`); a message the vendor refuses for its limit waits and goes again on the same channel.
- The account page lists them (`GET /notify/messages/mine/{id}` with `x-applicant-token`).

## Scoring, publication and notices

| Request (through the gateway) | Who | Purpose |
|---|---|---|
| `POST /exam/keys` | staff | Publish an answer key (75 entries: `A`, `AC`, or `X` for dropped) and score every sheet |
| `GET /exam/overview` | staff | Sheets, keys, merit list revisions |
| `POST /exam/revisions/{n}/publish` | staff | Send a revision for publication with `release_at` |
| `GET /results/results/{id}` | candidate (`x-applicant-token`) | Result with each answer and the accepted ones, why it changed, earlier revisions |
| `POST /results/results/lookup` | anyone with the registration number and date of birth | The same, without signing in |
| `GET /notify/counts`, `GET /notify/unreached` | staff | Delivery state and the helpdesk list |

**Result day:** http://127.0.0.1:5173/result asks for the registration number and date of birth and talks only to the results service, so it needs neither sign-in nor registration. This is weaker than a password: anyone who knows both sees that result. The web server allows 5 lookups a second per address (bursts of 20) to slow guessing; behind a proxy or a shared network that limit is shared. Results holds only a hash of the two values. Candidates whose fee settled before this change are not found here and use the dashboard.

Rules:

- Marks are whole quarter-marks: +1, −0.25, 0. A dropped question gives +1 to everyone; several accepted options all count; marking two options is wrong.
- Normalised = (raw − shift mean) / shift deviation × overall deviation + overall mean, rounded half up to 2 places. Population deviation; absentees excluded; a shift with no spread gets the overall mean. These choices are assumptions.
- Ties: fewer wrong answers, then earlier date of birth, then ID. Posts are filled down the merit list by preference.
- Each score names the image hash and key version; each revision stores the statistics used.
- A revision can be published only if it uses the latest key and every declared sheet that has not been left out is scored. Nothing is visible before the release time or until all its rows have arrived. A correction is a new numbered revision with a reason.
- Results keeps its own copy, so lookups do not depend on scoring.
- Each candidate gets at most one message per channel and revision. A message is marked before the vendor is called; without a receipt the other channel is tried; if both fail the candidate is listed for follow-up.

## Scenarios

With the stack running:

```bash
docker compose run --rm --build scenario 1 --seed 42
```

| Scenario | What happens | Result |
|---|---|---|
| 1 | Gateway times out, then sends the success callback twice, one an hour late | Passes locally |
| 2 | Seats allocated for nine lakh: no overfill, needs met, rerun identical | Passes locally |
| 3 | A centre cancels: only its candidates move, old cards refused, new ones issued, told once | Passes locally |
| 4 | Workers killed while generating admit cards: no gaps, no duplicates | Passes locally |
| 5 | One card reissued while the bulk run is going: made first on its own urgent queue and worker, nobody else changes (no photo feature; the controller triggers it) | Passes locally |
| 7 | Hub uploads break off, arrive damaged and repeat: no sheet lost or taken twice | Passes locally |
| 10 | Revised key changes 3 answers and drops 1, scoring workers killed | Passes locally |
| 11 | Scoring worker crashes halfway through re-scoring | Passes locally at 20,000 sheets |
| 12 | Results live at the announced minute; lookups with scoring down | Passes locally; lookups reached 554 a second (556 needed), measured on one laptop |
| 13 | SMS vendor limited to 100 a second, 2% silently lost | Passes locally at 2,000 candidates |
| 16 | A corrupt sheet blocks nothing and someone is told | Passes locally |

```bash
docker compose run --rm --build scenario 2 --seed 42
```

Scenario 2 sends 3,000 candidates as events, shuffled and partly repeated. The full size loads them straight into the allocation database and takes about 9 minutes; the data stays until `docker compose down -v`:

```bash
docker compose run --rm scenario 2 --seed 9 --bulk 900000
```

```bash
docker compose run --rm --build scenario 4 --seed 42
```

Scenario 4 really kills the worker process halfway through a batch, using a fault switch that must be off on a public server (`FAULTS_ENABLED=false`). It makes cards for every stored candidate, so it refuses to run if more than 50,000 are stored.

```bash
docker compose run --rm --build scenario 7 --seed 42
```

```bash
docker compose run --rm --build scenario 10 --seed 42
```

```bash
docker compose run --rm scenario 12 --seed 42
```

Scenario 12 publishes results two hours ahead on the test clock, takes every department's server and the exam service down, moves to the announced minute and reads results.

```bash
docker compose run --rm scenario 13 --seed 42
```

Scenario 13 queues 2,000 result notices with WhatsApp delivering nothing, so all depend on SMS at 100 a second with 2% silently lost.

```bash
docker compose run --rm scenario 16 --seed 42
```

```bash
docker compose run --rm scenario 11 --seed 42
```

Scenario 11 loads 20,000 already-read sheets straight into the exam database and kills scoring workers halfway through re-scoring them (`--applicants 300000` for the full size, not yet measured here). Run it last: the sheets stay until `docker compose down -v`, and every later scoring run includes them.

Scenarios 7, 10, 11 and 12 expect all earlier sheets to have been read; a scenario 7 run that fails midway needs `docker compose down -v`. CI is set up to run all of them. The scenario 1 runner moves the shared test clock forward and resets it afterwards, so do not run it beside other time-dependent work.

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

## Load test and generated API document

```bash
docker compose run --rm --build loadtest --rows 900000 --seconds 60
```

```bash
cd backend && .venv/bin/python -m app.tools.openapi > ../docs/openapi.yaml
```

The web server sends `/api/results/results/…` straight to the results service, which runs several processes (`RESULTS_PROCESSES`). Measured numbers are in [docs/operations.md](docs/operations.md).

## Known limitations

- Candidates whose fee settles after a run need a new run, activation and release. Closing a centre cannot be undone except by saving the centre again. Seat notices say only that the seat changed.
- Staff screens are basic: one login per role, one fixed department login, no log of staff actions beyond sheet decisions.
- Admit cards have an empty photograph box; photo upload is not built. Exam dates are fixed and made up.
- Candidates recorded before this change have no name on their card and cannot download it.
- There is no separate urgent queue for single replacement cards yet.
- `FeeSettled` events published before the allocation queue existed stay in `events.unrouted`.
- No photo or document upload yet, and no upper age limit. Reservation categories are out of scope.
- Mobile numbers are checked for format only, not verified.
- There is no captcha. Requests for a mailed code are limited per address only.
- A candidate's access key never changes, so a stolen one stays valid.
- The result page accepts a registration number and date of birth; there is no captcha or per-candidate limit.
- API description pages are off in running services (`API_DOCS=true` shows them); see `docs/openapi.yaml`.
- Duplicate registrations are refused only for the same name, mobile and date of birth.
- Fee waivers, objection payments and a finance screen are not built.
- The candidate sees what was read from their sheet, not the sheet image. Results published before this change have no answer table.
- The gateway simulator keeps its orders in memory.
- Callbacks have a signature but no expiry; repeats are harmless.
- Apart from unreadable sheets, which are mailed, alerts are log lines only.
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
