# Deploy a shared review ledger

Use a dedicated D1 database and a private device credential per computer. The Worker serves an HTTPS API. Keep provider credentials on the devices. Use this integration only between trusted clients. The server calculates reservations from the client-reported request size and model. It relies on clients to report actual usage and cannot limit calls made directly to OpenAI.

## Test locally

From this directory with Node.js 24 and npm, run the following commands.

```sh
npm ci
npm test
```

The test runs the TypeScript checks, starts a temporary Worker, D1 database and R2 bucket, and uses Python to exercise two devices with synthetic OpenAI responses. It tests concurrent claims, settlement, project access, revocation, stale approvals and export.

## Configure Cloudflare

1. Create a D1 database and apply [schema.sql](schema.sql) through the D1 console or API.
2. Build the ES module with `npx tsc --outDir dist`. Upload `dist/worker.js` as a module Worker with compatibility date 2026-01-01 or later. Bind the database under the name `DB`. Keep request body logging disabled.
3. Assign a default monthly cap in D1. A missing budget blocks new reservations. This example sets the recurring default to 10 USD. Use an integer in hundred-millionths of a dollar. Existing month rows override the default.

```sql
INSERT INTO budgets(period,cap) VALUES ('default',1000000000)
ON CONFLICT(period) DO UPDATE SET cap=excluded.cap;
```

4. From the repository root on each computer, run `python review.py connect https://YOUR-WORKER-HOST` once with your actual origin. The command creates a random device token in `~/.local-review/cloudflare.json` and prints only its SHA-256 hash. Keep the token file private. Give the operator the hash.
5. In D1, grant the hash access to a lowercase project slug. Replace both placeholders with your values.

```sql
INSERT INTO grants(token_hash,project) VALUES ('DEVICE_HASH','sample');
```

6. Verify access with `python review.py --cloud sample budget`. Each computer that submits paid reviews also needs a local OpenAI key. Devices used only for history need no model key.

## Operations

Delete a single grant with `DELETE FROM grants WHERE token_hash='DEVICE_HASH' AND project='sample';`. Delete all grants for that hash to revoke a computer completely. Revoking device access leaves historical records intact. Model credentials are managed separately at their providers.

D1 uses a single conditional insert to claim each approved round. It counts unsettled holds against the shared monthly cap and enforces the per-review limit across both rounds. Verification requires a settled first round and the current decision count. A duplicate claim never authorizes another call. History lists the most recent 100 rounds, with an export command for the entire project. Use D1 SQL export for full backups. Protect database backups because they include access metadata and review excerpts.

## Optional private case archive

Apply the updated schema to the existing D1 database. Bind a private R2 bucket
as `ARCHIVE` on the same Worker. Keep public bucket access disabled. Devices
need both the ordinary project grant and an explicit archive grant for that
project. After approving a device, use the same device hash and project slug.

```sql
INSERT INTO memory_grants(token_hash,project) VALUES ('DEVICE_SHA256','sample');
```

Remove the corresponding row to withdraw archive access. Remove both grants
when decommissioning a device. All archive grants allow reads and writes.
The Worker stores each collection under its project and content digest,
checks the stored bytes and then indexes the case summaries in D1. A retry
can complete an interrupted index write or restore a missing object. A
conflicting object is refused. Back up both D1 and R2 for recovery.
Archive requests do not call a model or reserve a review budget.
