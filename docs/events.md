# Events

Services share no database. They tell each other what happened through RabbitMQ.

## Envelope

| Field | Meaning |
|---|---|
| `event_id` | Unique. Consumers use it to ignore repeats. |
| `type`, `version` | Event name and shape. Unknown payload fields are ignored, and fields a producer did not yet send are read with defaults. Tested for `FeeSettled` in three shapes (`tests/test_event_versions.py`). |
| `occurred_at` | When it happened. |
| `trace_id` | Follows one action across services and logs. |
| `aggregate_id`, `sequence` | The thing the event is about. |
| `payload` | See below. |

## Delivery rules

1. A state change and its event are written in one transaction (outbox). A relay publishes afterwards and marks the row only once the broker confirms.
2. Delivery is at least once. Each consumer records `(event_id, consumer)` in an inbox in the same transaction as its effect, so a repeat does nothing.
3. A failing handler is retried after 5 s, 30 s and 5 min, then the message is kept in `<queue>.dlq`.
4. All queues are durable quorum queues, declared by publishers too, so nothing is lost before a consumer first starts. An event nobody subscribes to is kept in `events.unrouted`.
5. No consumer depends on message order. Where order matters the database decides (for example, a result revision is visible only when all its rows have arrived).

## Catalogue

| Event | Published by | Consumed by (queue) | Payload |
|---|---|---|---|
| `FeeSettled` | registration | allocation (`allocation.intake`), exam (`exam.intake`), notify (`notify.intake`) | applicant_id, name, registration_no, date_of_birth, token_hash, lookup_hash, mobile, email, district_preferences, post_preferences, needs_wheelchair_access, needs_scribe, applied_at |
| `AllocationRequested` | allocation | allocation worker (`allocation.run`) | run_id |
| `AllocationActivated` | allocation | none yet | run_id, seated, output_hash |
| `AdmitCardsReplaced` | allocation | notify worker (`notify.cards`) | run_id, cards (up to 500: applicant_id, version withdrawn) |
| `AdmitCardBatchRequested` | allocation | admit card worker (`admitcard.bulk`) | run_id, batch |
| `AdmitCardUrgentRequested` | allocation | urgent admit card worker (`admitcard.urgent`) | run_id, batch (-1), applicant_id |
| `AdmitCardsIssued` | admit card worker | notify worker (`notify.cards`) | run_id, batch, count, cards (up to 100: applicant_id, version) |
| `SheetUploaded` | exam | ingest worker (`ingest.sheet`) | barcode, sha256 |
| `SheetRejected` | ingest worker | notify worker (`notify.alerts`): mails the scanning staff | barcode, batch_id, reason |
| `ScoreBatchRequested` | exam | scoring worker (`scoring.batch`) | key_version, batch, barcodes (up to 500) |
| `ScoringCompleted` | exam | scoring worker (`scoring.merit`) | key_version |
| `ResultsPrepared` | exam | results worker (`results.intake`) | revision, reason, release_at, total, rows (up to 500: applicant_id, token_hash, lookup_hash, result) |
| `ResultPublished` | results | notify worker (`notify.results`) | revision, applicant_ids (up to 500) |

Each `result` in `ResultsPrepared` carries the marks, the statistics used, and `answers` (as read from the sheet) with `accepted` (the key, space separated).

`token_hash` is a SHA-256 of the candidate's access key; the key itself never travels. `lookup_hash` is a SHA-256 of registration number and date of birth, for the result page without sign-in. `FeeSettled` carries name, date of birth, mobile and email because consumers need them; the broker is not reachable from outside.

Events without a consumer today land in `events.unrouted`.

## Notices to departments

Departments are outside the platform, so they are called over HTTP instead of reading the broker. The results service saves a notice in the same transaction that announces a revision, and its worker sends it until it is accepted.

`POST {DEPARTMENT_URL}/departments/{code}/notices`, JSON, version 1:

| Field | Meaning |
|---|---|
| `notice_id` | `<revision>:<code>`. A repeat of the same notice carries the same ID: keep one |
| `type`, `version` | `SelectionList`, 1 |
| `department_code`, `department` | For example `D01`, Revenue |
| `revision`, `replaces_revision`, `reason`, `released_at` | Which publication this is, what it replaces and why |
| `selected` | The whole current list: applicant_id, post, rank, normalised |
| `added`, `withdrawn`, `changed` | Applicant IDs compared with `replaces_revision`. A withdrawn selection is no longer valid |

Only departments whose list differs get a notice. Per department, notices arrive in revision order; retries wait 5 s, doubling to at most one hour, without limit.

**How a department verifies a notice.** Each department holds its own secret: `HMAC-SHA256(DEPARTMENT_SECRET, "department:<code>")`, hex, given to it by the board.

1. Read the headers `x-parikshahub-timestamp` (seconds since 1970) and `x-parikshahub-signature`.
2. Reject a timestamp more than 300 seconds from your clock.
3. Compute `HMAC-SHA256(your secret, timestamp + "." + raw body)`, hex, and compare in constant time.
4. Answer 2xx only once the notice is stored. If its `notice_id` is already stored, answer 2xx again.

The code for both sides is in `backend/app/shared/departments.py`. The URL is one setting for all departments in this build; real departments would each register their own.

## Synchronous calls

| From | To | Why |
|---|---|---|
| gateway | every service | Public requests |
| web server | results | Result lookups, without the extra hop |
| registration and payment worker | payment gateway (simulated) | Orders, status queries, refunds |
| payment gateway | registration | Signed callback |
| notify worker | SMS and WhatsApp vendor (simulated) | Send, ask for receipts |
| results worker | department servers (simulated) | Signed selection notices |
| registration and notify worker | mail server (a test server locally) | Account codes and notices |
| allocation, exam and their workers | S3 storage | Admit cards, sheet images |
