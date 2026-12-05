# data_platform/ -- csvdyn Phase 2

The upload/warehouse/dashboard stack that `SECURITY.md`'s Phase 1
explicitly left unbuilt. This is a separate deployment from the csvdyn
desktop app -- it runs on server infrastructure (not an end user's
machine), and it only ever receives files a user has **already**
processed locally with csvdyn. No raw patient data crosses the network
anywhere in this stack.

## Architecture

```
staff member's PC                     this stack (server-side)
------------------                    -------------------------
csvdyn (local, offline)
  -> *.processed.csv
  -> *.manifest.json
        |
        | staff member uploads both files through a browser
        v
  +--------------+     +-----------+     +----------+     +----------+
  | upload-web   | --> | SeaweedFS | --> | pipeline | --> |  MySQL   |
  | (re-validates|     | (S3 API)  |     | (bronze  |     | bronze/  |
  |  server-side)|     |           |     |  ->silver|     | silver/  |
  +--------------+     +-----------+     |  ->gold) |     | gold     |
                                          +----------+     +----+-----+
                                                                 |
                                                                 v
                                                          +-------------+
                                                          |  Metabase   |
                                                          | (reads gold |
                                                          |  only, RO)  |
                                                          +-------------+
```

- **upload-web** (`./upload-web`) -- a small FastAPI page. Accepts a
  `*.processed.csv` + `*.manifest.json` pair, re-validates them (see
  "Server-side re-validation" below), and pushes them to SeaweedFS.
- **SeaweedFS** (`./seaweedfs`) -- S3-compatible object storage, the
  landing zone for uploaded files (`incoming/<rule>/<file>`).
- **pipeline** (`./pipeline`) -- polls SeaweedFS for new files, loads
  them into **bronze** (raw, 1:1, untyped), then rebuilds **silver**
  (typed/cleaned) and **gold** (dashboard-ready aggregates) in MySQL.
- **MySQL** -- three databases: `bronze`, `silver`, `gold`. A
  `pipeline` user has full access to all three; a separate `metabase`
  user has **read-only access to `gold` only** -- Metabase never sees
  bronze/silver, which still carry hashed-but-sensitive identifiers.
- **Metabase** -- dashboards, built on top of `gold`.

## Server-side re-validation (why upload-web doesn't just trust the file)

`upload-web` imports the real `csvdyn` package (mounted read-only from
`../csvdyn` and `../config` -- same source of truth, not a copy) and,
before uploading anything to SeaweedFS:

1. Confirms the filenames pair up as `<stem>.processed.csv` +
   `<stem>.manifest.json`.
2. Parses the manifest and confirms its `rule` field names a rule that
   actually exists in `config/rules.yaml`.
3. Recomputes the uploaded CSV's sha256 and confirms it matches the
   manifest's `output_sha256` -- catches corruption or tampering in
   transit, independent of anything the client claims.
4. Confirms the CSV's header is **exactly** that rule's expected output
   columns -- no more, no fewer.
5. Re-checks every column the rule requires to be hashed: in every row,
   it must be empty or a plausible hex digest for that column's hash
   mode (Argon2id or SHA-256) -- reusing `csvdyn.hashing.is_valid_hex_string_or_empty`
   directly, the exact same function csvdyn's own policy gate uses.

Only if all five pass does the pair get uploaded. **This does not
replace csvdyn's own local policy gate** -- it is a second, independent
check against a buggy or compromised client, not a substitute for the
first one.

## Bronze/silver/gold

- **bronze** schema is generated directly from `config/rules.yaml`
  (`pipeline/bronze_schema.py`, run at pipeline startup) -- one table
  per rule, every column `VARCHAR`, plus ingestion metadata
  (`_source_sha256`, `_output_sha256`, `_ingested_at`, etc.) and an
  `ingestion_log` table used to dedupe by `output_sha256` so re-uploading
  the same file is a no-op.
- **silver** (`pipeline/sql/silver/*.sql`) -- one typed/cleaned table per
  bronze table: dates parsed to `DATE`, times to `TIME`, money/counts
  cast to `DECIMAL`/`INT`, blank strings normalized to `NULL`.
- **gold** (`pipeline/sql/gold/*.sql`) -- twelve dashboard-ready tables
  covering OPD volume and wait times, IPD census and LOS, payor/finance
  summaries, discharge outcomes, referral/revisit/readmit quality
  metrics, no-show rates, and drug dispensing. Each file documents its
  own join/grouping choices and any real limitations of the underlying
  de-identified data (e.g. IPD diagnosis text is dropped by its csvdyn
  rule, so IPD diagnosis-frequency gold tables only have ICD-10 codes,
  not descriptions -- OPD's pre-aggregated `topdiagnosisreport.csv` is
  used instead where a human-readable label is needed).

Both layers rebuild via a **full TRUNCATE + INSERT SELECT** every time
new files are ingested, not incrementally -- correct by construction and
fast enough at this project's data volume (tens of thousands of rows);
a larger deployment would want incremental merge/upsert logic instead.

## Running it

```powershell
cd data_platform
Copy-Item .env.example .env
# edit .env: set real passwords/keys, never the placeholders
docker compose build
docker compose up -d
```

Then:

1. **Upload a file**: open http://localhost:8080, enter the shared
   secret from `.env`'s `UPLOAD_SHARED_SECRET`, and select a
   `*.processed.csv` + `*.manifest.json` pair -- e.g. run csvdyn against
   anything in [`../mock_data/`](../mock_data/) first to produce a real
   pair to try.
2. **Watch it land**: the `pipeline` container polls every 20 seconds
   (`POLL_INTERVAL_SECONDS`); `docker compose logs -f pipeline` shows
   ingestion and rebuild activity.
3. **Set up Metabase**: open http://localhost:3000, complete its
   first-run setup, then add a database connection: MySQL, host
   `mysql`, port `3306`, database `gold`, user `metabase`, password
   from `.env`'s `METABASE_DB_PASSWORD`. Build dashboards on the twelve
   `gold.*` tables from there.

## What this prototype does not solve

Flagged here deliberately rather than silently shipped as if solved:

- **Upload authentication is a single shared secret**, not per-user
  authentication. A real deployment needs the hospital's own SSO/AD
  integration, per-user audit logging of who uploaded what and when,
  and almost certainly a VPN/internal-network-only deployment rather
  than anything internet-facing.
- **No TLS is configured** anywhere in this compose file -- add a
  reverse proxy (e.g. Caddy/Traefik/nginx) with real certificates in
  front of `upload-web` and `metabase` before this touches a real
  network.
- **SeaweedFS and MySQL ports are exposed to the host** for local
  dev/debugging convenience (see the comment in `docker-compose.yml`);
  a real deployment should remove those port mappings and reach them
  only through the other services in this compose network.
- **No backup/retention policy** is configured for MySQL or SeaweedFS
  volumes.
- **The pipeline's SeaweedFS credentials have broad (Admin) access** to
  simplify polling/listing; a hardened deployment would scope this down
  further and/or run the poller with a narrower IAM-style policy.
- **No incremental silver/gold rebuild** -- see "Bronze/silver/gold"
  above.
- This data, once in `gold`, is **still built from de-identified-but-
  guessable hashes** (see `../SECURITY.md` A4) -- the warehouse and
  Metabase access must be controlled accordingly, same as the original
  csvdyn output folder.
