# Biometric audio: what is stored and how to purge old recordings

## Current behaviour

The biometric challenge records the participant reading a phrase aloud. The
browser sends the recording (base64 WebM) to `POST /api/challenge/submit`.

1. The verifier (`backend/challenges/biometric.py`) runs on the full response.
2. Before the trial is saved, `privacy.redact_response` (`backend/privacy.py`)
   replaces `audio_b64` with metadata only:

   ```json
   {"audio_present": true, "audio_b64_length": 41236, "audio_bytes": 30927, "audio_redacted": true}
   ```

3. The pass/fail columns (`correct`, `passed`, `latency_fail`,
   `correctness_fail`) and the latency are stored as before.

The raw audio is never written to the database, logs or exports.

CSV exports (`/api/admin/export`) also redact `response_raw` on the fly. Old
rows that still contain audio are therefore exported without it.

## Legacy rows

Trials submitted **before** this change still hold the full recording in
`trials.response_raw`. On a copy of the database at
`/mnt/c/Deusto/paper/hco app/backend/hco_study.db` (dated 2026-06-26), a dry
run found 25 such trials (about 3 MB). The production database on the VPS was
not inspected.

These recordings were **not** deleted. Deleting them is a decision for the
study owner and depends on the ethics approval and consent text. The consent
page says data is "stored anonymously", and a voice recording is arguably
personal or biometric data.

Copies to consider:

- the live database (Docker volume `hco-db-data`, file `/data/hco_study.db`)
- every backup made by `scripts/backup_db.sh` (`backups/*.db`)
- any CSV exports made before this change (their `response_raw` column contains the audio)
- local copies used for analysis

## How to purge (when you decide to)

1. Take a backup and keep it somewhere access-controlled. Delete it later if
   the goal is full removal.
2. Count the affected rows. This is a read-only dry run:

   ```bash
   python scripts/purge_audio.py path/to/hco_study.db
   ```

3. Stop the backend, so nothing writes during the purge:

   ```bash
   docker compose stop hco-backend
   ```

4. Redact and compact:

   ```bash
   python scripts/purge_audio.py path/to/hco_study.db --apply
   ```

   This replaces `audio_b64` with the metadata above, then runs `VACUUM` so
   that the freed pages holding audio are not left in the file. It exits
   non-zero if any audio remains.
5. Start the backend again, and purge or delete older backups and CSV exports.

For the Docker volume, either run the script inside the container
(`docker compose exec hco-backend python ...`, after copying the script in) or
copy the file out with `scripts/backup_db.sh`, purge the copy, and restore it
while the backend is stopped.

Equivalent SQL, without the `audio_bytes` field:

```sql
UPDATE trials
SET response_raw = json_set(
      json_remove(response_raw, '$.audio_b64'),
      '$.audio_present', json(CASE WHEN length(json_extract(response_raw, '$.audio_b64')) > 0
                                   THEN 'true' ELSE 'false' END),
      '$.audio_b64_length', length(json_extract(response_raw, '$.audio_b64')),
      '$.audio_redacted', json('true'))
WHERE json_extract(response_raw, '$.audio_b64') IS NOT NULL;
VACUUM;
```
