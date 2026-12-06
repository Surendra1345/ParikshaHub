# ParikshaHub: solution document

A recruitment examination platform for a fictional state board: application, fee, seats, admit cards, answer sheets, scoring, results and notices.

## 1. The problem in numbers

| Load | Size | What it forces |
|---|---|---|
| Applicants | about 9 lakh | Set-based database work; nothing per request that scans everyone |
| Centres, shifts | 450 centres of 200–1200 seats, 30 districts, 3 shifts over 2 days | Allocation must be a repeatable batch |
| Posts | about 3,200 in about 40 departments | Merit and preference based selection |
| Result day | 20 lakh lookups in the first hour (556 a second on average) | A separate read model |
| Notices | 9 lakh in 30 minutes (500 a second) | Queued, rate limited by vendors |

## 2. Invariants and where each is enforced

| # | Rule | Enforced by | State |
|---|---|---|---|
| 1 | Fee taken once, refunded once | Partial unique indexes on captured and open payments; unique refund per order | Done for fees; waivers and objection fees not built |
| 2 | No centre overfilled | Pure allocator, unique seat constraint, SQL checks before activation | Done |
| 3 | One seat each, deterministic allocation | Fixed ordering, run fingerprint, one active run | Done |
| 4 | No sheet lost or scored twice | Manifest of expected sheets naming only paid candidates, content hashes, key `(barcode, key_version)`; leaving a sheet out is a recorded decision | Done; seat and shift of a sheet are not checked |
| 5 | Every mark traceable | Score stores image hash and key version; revision stores normalisation statistics | Done; staff can view the stored sheet, and the candidate sees each answer read and accepted |
| 6 | Publish only when complete and final; nothing early | Publication gate; visibility needs release time and every row | Done. "Final" means the latest key |
| 7 | Corrections are numbered revisions with a reason, visible to candidates and departments | One revision per key version; each affected department gets a signed notice until it accepts it | Done; a correction needs a new key |
| 8 | Replaced card or selection invalid everywhere | Card versions, live-card index, QR check reads current state; only changed seats are replaced | Done for cards; selections are read from the latest visible revision |
| 9 | Notified at least once, never twice on a channel | Primary key per candidate, revision and channel; marked before sending; fallback; helpdesk list | Done, with the limit in section 3 |
| 10 | No access to others' data | Per-service database logins, hashed candidate keys, role sessions; result page by registration number and date of birth | Done at a basic level |

Invariants 2 to 4 are also tested under random sequences of actions (`backend/tests/test_random_sequences.py`, eight seeds each, every failure names its seed and step). The seat test mixes candidates arriving, repeated messages, centres closing, runs requested twice, runs redelivered, runs activated and a worker dying before it commits, and checks each run against the capacity rules when it is made and again when it is activated, plus one seat per candidate and one active run at all times. The sheet test mixes good, damaged, changed and repeated uploads, reading, review, withdrawal, restoring and publishing keys with every message delivered twice, and checks after each step that no declared sheet is lost, none is scored twice, and every score names the image stored for its sheet. A small test shows the checker does catch a doubled or missing score. The checks are on the stored state, not on the code that wrote it. The limit: the sequences are short (18 and 40 steps) and small (under 100 candidates, 10 sheets), and they run in one process, so true parallel workers are covered by the earlier concurrency tests, not these.

## 3. Conflicts, ambiguities and decisions

| Question | Decision | Cost |
|---|---|---|
| Gateway callback and status query disagree | A success from either is accepted; a failure only after the query confirms it | A false success would be believed |
| Money captured twice | Second capture is recorded and refunded automatically | Candidate waits for the refund |
| "Reached by at least one channel" against "never twice on a channel" when a vendor call has an unknown outcome | Never resend on that channel; try the other; if both are silent, list the candidate for people to contact | Some candidates depend on follow-up |
| 9 lakh notices in 30 minutes against SMS at 100 a second | SMS alone could send 1.8 lakh in that time, so WhatsApp goes first and SMS covers silence | The target depends on WhatsApp capacity, which is unknown |
| Silent SMS loss (about 2%) and late WhatsApp receipts | Receipts are asked for; silence after 30 s counts as unconfirmed | A late receipt can cause a second message on the other channel |
| Normalisation detail | Population standard deviation, present candidates only, shift with no spread gets the overall mean, 2 places half up | Assumptions; the board would have to confirm |
| Candidate marks two options | Wrong (−0.25), unless the question is dropped | Assumption |
| Departments want changes "at once, even if our server was down" | Signed webhook of the whole list, retried without limit, in revision order | A department long down gets every missed revision, not only the last |
| "150 questions per shift, with a different paper for each shift" | Scaled down to 75 questions; a key can carry its own answers for each shift | Shifts are normalised, and each shift is marked against its own key when one is given |
| Ties | Fewer wrong, then earlier date of birth, then ID | The last rule only makes the order deterministic |
| How an applicant proves who they are | An account by email address, proved by a mailed code; the mobile number is secondary. Locally the mail goes to a test server | The mobile number is not verified |
| Mail has no delivery receipt | A notice is mailed once and never retried; the phone channels carry the delivery guarantee | A lost mail is not noticed |
| Staff logins | Given out, never self-registered: one email per role, passwords from the settings | No person-level accounts or revocation |
| Exam dates | Not in the brief; fixed made-up dates per shift | Assumption |
| Result day against signing in | A result page takes registration number and date of birth and asks only the results service, rate limited per address | Weaker than a password |
| Preferred districts full | Nearest other district in a fixed list; the run reports the count | "Nearest" is not real geography |
| Stack | Python and FastAPI instead of the listed Node.js | A departure from the brief, chosen so the author can maintain and explain it. Nothing in the design depends on the language: the outbox and inbox tables, the unique indexes and constraints, and the RabbitMQ queues and retry rules would work the same in Node.js, for example with Express, Drizzle and amqplib. The risks that matter (money, seats, sheets) are held by PostgreSQL and the broker, not by Python |
| Board chairman and helpdesk logins | No separate roles. The exam controller schedules and releases results, which covers the chairman's "exact minute"; `/notify/unreached` and the candidate's own message list cover what the helpdesk needs | A chairman or helpdesk screen with its own login is not built |
| Questions per paper | 75, set once as `QUESTIONS` in `sheet_image.py`, not 150 | The sheet image generator and the answer reader both depend on it; changing it late risked both, and no rule depends on the count |

## 4. Architecture

```mermaid
flowchart LR
  B[Browser] --> W[Web server]
  W --> G[Gateway: sign-in, routing]
  W -- result lookups --> RS
  G --> R[Registration] & A[Allocation] & E[Exam] & RS[Results] & N[Notify]
  R --- RDB[(registration_db)]
  A --- ADB[(allocation_db)]
  E --- EDB[(exam_db)]
  RS --- SDB[(results_db)]
  N --- NDB[(notify_db)]
  R & A & E & RS -- outbox --> Q{{RabbitMQ}}
  Q --> AW[Allocation and admit card workers]
  Q --> EW[Ingest and scoring workers]
  Q --> SW[Results worker]
  Q --> NW[Notify worker]
  PW[Payment worker] --> PG[Payment gateway sim]
  R <--> PG
  A & AW & E & EW --> S3[(S3 storage)]
  NW --> V[SMS and WhatsApp sim]
```

One PostgreSQL server holds five databases, each with its own login. Redis holds only the test clock and fault switches.

### When something goes wrong

| Failure | What happens |
|---|---|
| Payment gateway times out | Order is already saved; the worker queries until it is settled |
| Callback repeated or late | Recorded as a signal; state changes at most once |
| Worker killed mid-batch | Transaction rolls back, broker redelivers, batch runs again |
| Handler keeps failing | Retries, then dead-letter queue |
| Broker down | Events wait in outboxes |
| Upload broken or damaged | Hash mismatch rejects it; the manifest shows what is still missing |
| Scoring down on result day | Lookups continue from the results database |
| Vendor silent | Other channel, then helpdesk list |

## 5. Decisions

| ADR | Decision | Instead of | Why, and what it costs |
|---|---|---|---|
| 1 | Five services with separate databases | One application | Result reads survive scoring problems; costs events and eventual consistency |
| 2 | RabbitMQ with quorum queues | Kafka | Work queues, retries and dead letters fit; no replay of history |
| 3 | Outbox and inbox | Publishing directly from requests | No lost or double effects; costs a relay and two tables |
| 4 | Batch job inside the consumer's transaction | Per-item checkpoints | Simple and correct after a kill; a killed batch is redone, and long transactions limit batch size |
| 5 | Allocation as a pure function | Assigning inside SQL | Easy to test with random cases; needs memory (about 1 GB for 9 lakh) |
| 6 | Whole quarter-marks and decimal output | Floating point totals | Exact comparisons |
| 7 | Results keeps its own copy | Querying the exam database | Fast, isolated lookups; copying takes time before release |
| 8 | Signed role sessions checked by every service | Gateway-only checks | A request that reaches a service is still checked; secrets are shared |
| 9 | A mark before calling a notification vendor | Retrying the send | Never twice on a channel; an unknown send is not repeated |
| 10 | Candidate access key derived from a server secret | A new key at each sign-in, copied to every service | Signing in needs no cross-service change; the key cannot be rotated |

## 6. Scenarios

Each has an automated test and a seeded run against the live system.

| Scenario | Subject | State |
|---|---|---|
| 1 | Gateway timeout, repeated and late callback | Passes |
| 2 | Allocation for 9 lakh | Passes (903,001 candidates, two identical runs; not repeated at that size since seats are kept) |
| 3 | A centre cancels before the exam | Passes (900 added candidates, 30 centres) |
| 4 | Worker killed during admit cards | Passes |
| 7 | Broken and repeated uploads | Passes |
| 10 | Revised key with scoring workers killed | Passes |
| 11 | Scoring worker crashes halfway through re-scoring | Passes at 20,000 sheets loaded without images; 3 lakh not run |
| 12 | Results live at the announced minute, lookups with scoring down | Passes; the laptop reached 554 lookups a second with no failures, just under the 556 needed |
| 13 | SMS at 100 a second with 2% silent loss | Passes at 2,000 candidates; 9 lakh not run |
| 16 | A corrupt sheet enters the queue | Passes |
| 14 | Normalisation found wrong after publication; corrected revision; departments told, one offline a day | Passes (automated test, not in the scenario runner): the controller names sheets that should not shape one shift's statistics; a new revision is made on the same key, published like any other, and each department whose list changed gets a signed notice that replaces the earlier one. The test takes one department down for 30 hours and checks it still receives the notice. The only correction offered is leaving sheets out of a shift's statistics; other causes of a wrong normalisation are not modelled |
| 18 | The merit list is deleted and rebuilt from history | Passes (automated tests and the controller screen; not in the scenario runner): marks are recomputed from the stored sheets and key, ranked by the same function, and compared rank by rank with the published list. History here means the stored sheets, keys and scores, not a replay of the event log |
| 17 | One event type changes shape; old and new versions side by side | Passes (automated test, not in the scenario runner): `FeeSettled` in an older, the current and a newer version-2 shape goes through the allocation, exam and notify consumers, each takes all three, and a repeat is counted once |
| 5 | Photo change regenerates one card first | Built without photos: `POST /allocation/cards/{applicant}/regenerate` revokes the card and makes the next version on its own `admitcard.urgent` queue, served by its own worker, so it never waits behind a bulk batch. Passes in the scenario runner and in tests. The photo itself is not built, so nothing triggers it except the controller |
| 9 | 12,000 paid objections | Not built |
| 6, 8, 15 | | No runner entry. Parts exist (department notices for 14; withdrawing absent sheets for 15) but are not claimed |

## 7. Bugs found while testing

| Found by | Bug | Fix |
|---|---|---|
| 9 lakh run | PostgreSQL ran out of shared memory | Larger shared memory for the container |
| 9 lakh run | Viewing a run checked every seat and timed out at the gateway | Checks run before activation only; statistics refreshed after bulk copy |
| First start of the exam service | The answer pattern was an invalid expression | Escaped, with a test |
| Scenario 10 | A candidate lost on both channels was reported as missing | Helpdesk list added |
| Scenario 10 rerun | The runner reused candidate IDs | New IDs each run |
| Load test | A department's selection list scanned every result row and starved lookups | Indexed post column |
| Load test | Overflow database connections timed out under load | Fixed pool; requests queue for a connection |
| Candidate journey run | The payment worker required the new sign-in secret and kept restarting | Only the web service asks for it |
| Releasing cards on 9 lakh test records | Activation outlasted the web server's wait; applicants without a seat were told nothing | Longer wait; the dashboard says what the card is waiting for |
| Scenario 10 on a busy machine | An upload failed because a new database connection was given only 2 s | 10 s allowed |
| Fresh volume | RabbitMQ sometimes failed its first start | Restart policy |
| Review before scenario 11 | Building the merit list loaded whole objects for every sheet | Only the needed columns are read; inserts in chunks |
| Scenario 3 on a database used before | The check counted older admit card notices of the same candidates and failed although nothing was wrong | It counts only the card versions the scenario withdrew |

## 8. Not built

Fee waivers, answer key objections and their fee, photographs, attendance records, malpractice holds, tracing screens, staff action audit, backups, TLS between containers. Measured numbers and their limits are in [operations.md](operations.md).

### Edge cases covered and not covered

Covered by tests or by a scenario run (see section 6 for each scenario's state):

| Area | Edge case |
|---|---|
| Payment | The gateway times out; the callback arrives twice or late. The fee is taken once and refunded once. |
| Account | Five wrong passwords lock the account for 15 minutes. A second application by the same name, mobile and date of birth is refused. |
| Seats | Candidates needing a wheelchair seat or a scribe are placed first. One seat each, and the same input gives the same result. |
| Centre closes | Only the people seated there move; only their cards are replaced and their holders told. |
| Admit card | A worker killed during generation. A replaced card fails the QR check at once. |
| Sheets | An upload breaks halfway and resumes; the same batch is uploaded twice; a file arrives damaged; a mark is faint; a sheet belongs to someone who has not paid (the whole list is refused); a corrupt file enters the queue. |
| Missing sheets | A candidate who was absent or a lost sheet is a recorded decision (who, why) and can be put back. |
| Key change | A revised key changes answers or drops a question. Scoring is killed halfway and resumes. |
| Publication | Nothing is visible before the release time, and a result is published only when every sheet is scored. |
| Messages | Never twice on one channel; WhatsApp falls back to SMS; the SMS limit and 2% silent loss. |
| Result day | Lookups keep working with the scoring service stopped. |
| Departments | A notice is retried until accepted and applied in revision order. A department sees only its own candidates. |

Not covered, or covered only in part:

- Scenarios 5 and 9 (a photo change, 12,000 paid objections), fee waivers and expiry of abandoned payments are not built.
- A key may carry its own answers per shift; shifts without one use the shared answers. The demo data and scenario runners publish one shared key.
- A scanning hub signs in with the shared scanning role. There is no separate login or key per hub, and uploads are not tied to the hub named in the list.
- The size targets for 9 lakh notices and 9 lakh admit cards are not shown at full size (see [operations.md](operations.md)).
- The department list shows applicant IDs, not registration numbers, because the results service does not hold them.
- Real mail and WhatsApp were tested against stand-ins only; a Gmail login was accepted but no real message was checked end to end.

## 9. Use of AI, and how the work was checked

Claude Code (Anthropic) was used to analyse the brief, propose the design and write most of the code, tests and documents, with the author choosing direction and reviewing and merging pull requests.

Checks used: unit and integration tests, including randomised cases for allocation and uploads; seeded scenario runs that kill real worker processes; independent recounts inside the scenario runner (marks, and normalisation recomputed in SQL); a script proving database isolation; runs at 9 lakh candidates; a load test of lookups. What no test covers should be assumed unverified.
