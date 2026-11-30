#!/bin/sh
# Run with sh generate-schema.sh. PostgreSQL 15+ supports NULLS NOT DISTINCT.
set -eu
cd "$(dirname "$0")"
dir=$(pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/base.sql" "$tmp/final.sql" "$tmp/dbml-error.log"; rmdir "$tmp"' EXIT
(cd "$tmp" && dbml2sql "$dir/schema.dbml" --postgres -o base.sql)
test -s "$tmp/base.sql"
cat "$tmp/base.sql" invariants.sql > "$tmp/final.sql"
mv "$tmp/final.sql" schema.sql
