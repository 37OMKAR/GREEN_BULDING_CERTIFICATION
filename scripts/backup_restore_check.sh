#!/usr/bin/env bash
# Backup, restore into a scratch database, and compare. Usage: PGHOST=.. PGPORT=.. PGUSER=.. scripts/backup_restore_check.sh <source_db> [dump_file]
# It never touches the source beyond reading it, and drops/creates only "<source_db>_restorecheck".
set -euo pipefail
SRC="${1:?source database name}"; OUT="${2:-/tmp/${SRC}_$(date +%Y%m%d%H%M%S).dump}"; DST="${SRC}_restorecheck"
now() { date +%s.%N; }
psql postgres -qc "drop database if exists \"$DST\"" -c "create database \"$DST\" encoding 'UTF8' template template0"
t0=$(now); pg_dump -Fc -f "$OUT" "$SRC"; t1=$(now)
pg_restore -d "$DST" --no-owner "$OUT"; t2=$(now)
cnt() { psql "$1" -At -c "select string_agg(relname||'='||(xpath('/row/c/text()', query_to_xml('select count(*) as c from public.'||quote_ident(relname), false, true, '')))[1]::text, ',' order by relname) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'"; }
pol() { psql "$1" -At -c "select count(*) filter (where relrowsecurity)||' tables with RLS, '||(select count(*) from pg_policies where schemaname='public')||' policies' from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'"; }
dur() { awk -v a="$1" -v b="$2" 'BEGIN{printf "%.2f", b-a}'; }
echo "dump: $(dur "$t0" "$t1")s, restore: $(dur "$t1" "$t2")s, file: $OUT ($(stat -c%s "$OUT") bytes)"
[ "$(cnt "$SRC")" = "$(cnt "$DST")" ] && echo "row counts identical in all tables" || { echo "ROW COUNTS DIFFER"; exit 1; }
[ "$(pol "$SRC")" = "$(pol "$DST")" ] && echo "security: $(pol "$DST") (same as source)" || { echo "RLS/POLICIES DIFFER"; exit 1; }
echo "alembic revision in restored copy: $(psql "$DST" -At -c 'select version_num from alembic_version')"
echo "Remove the scratch database when done: psql postgres -c 'drop database \"$DST\"'"
