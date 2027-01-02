# Deploy a shared review ledger

Use a dedicated D1 database and a private device credential per computer. The Worker serves an HTTPS API. Keep provider credentials on the devices. Use this integration only between trusted clients. The server calculates reservations from the client-reported request size and model. It relies on clients to report actual usage and cannot limit calls made directly to OpenAI.

## Test locally

From this directory with Node.js 24, npm and Python 3.10 or newer, run the following commands.

```sh
npm ci
npm test
```

The test runs the TypeScript checks, starts a temporary Worker and D1 database, and uses Python to exercise two devices with synthetic OpenAI responses. It tests concurrent claims, settlement, project access, revocation, stale approvals and export.

## Reservation recovery

The client sends its expected reservation in integer accounting units.
The Worker calculates the amount independently. If the two disagree,
it returns HTTP 412 before writing a hold. Update the Worker first.
Older clients that omit the expected amount still receive the server's
calculation without this check. Existing holds remain subject to settlement.

The budget groups the current cycle's open reservations by age. Holds at least
24 hours old stay reserved until settlement. No scheduled job or schema
change is required. The original client can replay settlement after checking
its saved usage against the reservation. The existing settlement endpoint
checks the owner, digest, round and cost and accepts an identical retry.
Deploy the Worker to expose the age breakdown. Client recovery uses the
existing history and settlement endpoints.

## Concurrent lesson submissions

The Worker checks for an existing initial feedback record in the same
insert that claims a rule. It compares exact lesson text
within the project, or across the bank for enrolled readers. The first
submission keeps its evidence and retirement history. The client confirms
the winner from its project records or checks the Worker's confirmation
against the submitted ID for a duplicate elsewhere in the bank. An exact
retry of the original request still returns its saved ID.

Use the updated client and Worker together for concurrent publication.
The check uses existing project notes and requires no schema migration.
Keep historical revisions until a deletion policy can preserve retirement
decisions without relying on the initial record.

## Seven-day activity across devices

The D1 operator can run the following read-only query. The view recalculates
from existing project records at query time.

```sql
SELECT * FROM project_activity_7d ORDER BY project;
```

The window uses UTC creation times. Completed first rounds count once,
with follow-up verifications separate. Spending includes settled incomplete
rounds. Pending holds remain separate. Client counts refer to credentials
per project and cannot be summed to count machines. Verified uploads count
each project's first upload per lesson origin, excluding restores, curated
collections and local copies. Upload time may differ from learning time.
Keep this view restricted to the operator.

For local usage, run `infertrim activity-summary` (0.7.0 or later) on each device. It reads the existing
history database without modifying it. Inclusions count lessons
sent with work. Recall and explicit ratings are separate. Missing devices
have unknown local totals. Neither query can count unobserved opportunities.

## Configure Cloudflare

1. Create a D1 database and apply [schema.sql](schema.sql) through the D1 console or API.
2. Build the ES module with `npx tsc --outDir dist`. Upload `dist/worker.js` as a module Worker with compatibility date 2026-01-01 or later. Bind the database under the name `DB`. Keep request body logging disabled.
3. Assign a default monthly cap in D1. A missing budget blocks new reservations. This example sets the recurring default to 10 USD. Use an integer in hundred-millionths of a dollar. Existing month rows override the default.

```sql
INSERT INTO budgets(period,cap) VALUES ('default',1000000000)
ON CONFLICT(period) DO UPDATE SET cap=excluded.cap;
```

4. From the repository root on each computer, run `python review.py connect https://YOUR-WORKER-HOST` once with your actual origin. The command creates a random device token in `~/.infertrim/cloudflare.json` and prints only its SHA-256 hash. Keep the token file private. Give the operator the hash.
5. For automatic Codex workspaces, authorize the device once. Replace
`DEVICE_HASH` with the credential hash. Use this only for a trusted device.
The Worker accepts any generated workspace ID from this credential. It cannot
verify local Codex trust. Existing named grants and bank access are separate.

```sql
INSERT OR IGNORE INTO grants(token_hash,project) VALUES ('DEVICE_HASH','ws-*');
```

6. Check `history(view="budget")` in a trusted Codex project. For a restricted
client, grant only the exact project ID in place of `ws-*`. Devices that
submit paid reviews also need a local OpenAI key.

## Production releases

In the upstream repository, [Checks](../.github/workflows/checks.yml) builds the Worker
after the Linux, Windows and Worker tests pass on a push to `main`. Pull requests
only run tests. Forks skip the deployment job. A superseded commit skips deployment. An identical build skips
the upload. For a changed build, check the deploy job for the previous and
active version IDs. The job verifies the code, traffic allocation and bindings.

The `worker-production` GitHub environment allows only the `main` branch.
Keep `CLOUDFLARE_API_TOKEN` as an environment secret scoped to editing the
`infertrim` Worker. Store `CLOUDFLARE_ACCOUNT_ID`, `INFERTRIM_D1_ID` and
`BUDGET_RESET_UTC` as environment secrets too so GitHub masks the account
and binding values in logs. If the bindings differ, reconcile them before retrying the job.
Apply any required D1 migrations separately before merging dependent code.

### Upgrade an existing lesson bank

1. Before merging the Worker update, reapply [schema.sql](schema.sql) to
   the bound database. This adds one version row and three triggers to
   track inserts, updates and deletions in `review_notes`. Existing notes,
   approvals and grants stay in place. The previous Worker can keep running.
2. Check that `SELECT count(*) FROM bank_version` returns 1 and that
   `SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='review_notes'`
   includes `bank_insert`, `bank_update` and `bank_delete`.
3. Deploy the Worker. With an enrolled device, request `bank?state=1` twice,
   sending the first response's `ETag` as `If-None-Match` on the second
   request. An unchanged bank returns HTTP 304 with an empty body.
4. Update the clients. Older clients continue to receive full responses.
   Updated clients also work with the previous Worker using full downloads.

## Monthly reset

Set the Worker text variable `BUDGET_RESET_UTC` to the renewal day and time.
For example, `15T08:00:00Z` starts each cycle on the 15th at 08:00 UTC.
Valid days are 01 through 28. Omitting the variable selects `01T00:00:00Z`.
Keep this binding when deploying new versions. Invalid settings block budget
reads and new reservations while existing settlements remain available.

The budget and both reservation paths use the cycle's start month. In the
example, January 1 still uses December's budget. January 19 at the reset
time selects January's override or the default cap. Unused funds do not
carry forward. Late settlements stay in the original period. Before changing
the schedule, check which period the new setting selects. Existing charges
and holds keep their assigned periods. The schedule does not check whether
the provider issued a new grant.

## Operations

For a private single-operator database, apply `schema.sql` and enroll each
device once with `INSERT OR IGNORE INTO bank_readers VALUES ('DEVICE_HASH');`.
The authenticated project's `GET /projects/PROJECT/bank` returns only active
verified text across the database. With `?state=1`, an explicit
restore adds `restored: true` so old caches can distinguish it from initial
approval. The latest explicit decision governs identical text.

Each client process keeps one bank response in memory. It can reuse that
response only after the Worker checks both grants and confirms the version
for the same device and project. If confirmation fails, recall omits cloud
guidance. Each lookup still makes a network request.

During publication, the client first reads the project's note history.
After an upload it reads newest pages until the previous head's cursor and
fingerprint match. This includes intervening retirements and restorations.
If the head is missing, the client reads the full history. This optimization
assumes append-only notes during publication. Use lifecycle decisions for
changes and pause writers before direct database maintenance.

The Worker serializes exact initial feedback duplicates across bank projects.
An enrolled device receives a confirmation for its own submission hash when
another source already owns the text. No foreign evidence is returned. Project grants still control
private history and edits. Remove the device from `bank_readers` to revoke
bank access. Remove that row too when decommissioning a credential.

With `--cloud`, set the default and the current cycle's start month in
`budgets` to the same cap (100000000 units per dollar). This leaves spent
amounts and holds intact. The optional `task` row caps each task across
rounds. For $5 per task use `INSERT INTO budgets VALUES ('task',500000000)
ON CONFLICT(period) DO UPDATE SET cap=excluded.cap;` The Worker checks both
limits atomically, including a prior round's actual spend.

Delete a single grant with `DELETE FROM grants WHERE token_hash='DEVICE_HASH' AND project='sample';`. To revoke a device, delete all its project grants and its `bank_readers` entry. Revoking device access leaves historical records intact. Model credentials are managed separately at their providers.

D1 uses a single conditional insert to claim each approved round. It counts unsettled holds against the shared monthly cap and enforces the per-review limit across both rounds. Verification requires a settled first round and the current decision count. A duplicate claim never authorizes another call. History lists the most recent 100 rounds, with an export command for the entire project. Use D1 SQL export for full backups. Protect database backups because they include access metadata and review excerpts.

## Optional verified lesson sets

Apply the schema before deploying. Read access to compact D1 lesson sets
requires a project grant and an additional memory grant.

```sql
INSERT INTO memory_grants(token_hash,project) VALUES ('DEVICE_SHA256','sample');
```

Use `python review.py --cloud sample memory list` to see pinned digests.
The Worker verifies the stored content digest on read. Both memory routes
are read-only. Removing the memory grant stops future downloads. Disable
the local index on each device to stop using previously selected checks.

For a legacy deployment, [migrate.mjs](migrate.mjs) converts one v1
collection in memory. Pass the original UTF-8 JSON, its digest and parsed
D1 case index to `compact`. Only confirmed and corrected cases are accepted.
Insert the returned digest, source digest and body into `lesson_sets` under
the original project. Verify every body against the original and test
retrieval before decommissioning legacy storage. No raw evidence belongs
in the new table. Existing ledger and note tables remain in place.
