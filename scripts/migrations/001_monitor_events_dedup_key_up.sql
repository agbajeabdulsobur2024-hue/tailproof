-- 001: D-WS5V-2 (master closure B4, 6 Dec 2026) — UNIQUE constraint on
-- the monitor-event dedup_key.
--
-- Forward migration. Idempotent: safe to run on a database that
-- already has the index, or on an empty events table. This repo has
-- no migration runner; the same two statements run inside
-- backend/store.py _SCHEMA on every _ensure_schema, so a fresh
-- deploy applies them automatically. This file is the operator
-- copy: run it manually (psql) when the index must be applied or
-- re-applied without restarting the app.
--
-- 1. De-duplicate rows a pre-fix deployment already wrote (same
-- dedup_key twice): keep the earliest (created_at, id), delete
-- the rest. Rows with no dedup_key are untouched (the index is
-- partial to non-NULL keys).
DELETE FROM tailproof_monitor_events a USING tailproof_monitor_events b
WHERE a.data->>'dedup_key' IS NOT NULL
AND a.data->>'dedup_key' = b.data->>'dedup_key'
AND (a.created_at, a.id) > (b.created_at, b.id);
-- 2. The constraint itself: a UNIQUE index on the dedup_key
-- expression, partial to non-NULL keys.
CREATE UNIQUE INDEX IF NOT EXISTS tailproof_monitor_events_dedup_key_uidx
ON tailproof_monitor_events ((data->>'dedup_key'))
WHERE data->>'dedup_key' IS NOT NULL;
