#!/bin/sh
# Proves each service login reaches its own database and no other. Needs the stack running.
set -eu
services="registration allocation exam results notify"
failed=0
connect() {
  docker compose exec -T postgres sh -c \
    'PGPASSWORD="$SERVICE_DB_PASSWORD" psql -h 127.0.0.1 -U "$1" -d "$2" -tAc "select 1"' sh "$1" "$2" >/dev/null 2>&1
}
for user in $services; do
  for database in $services; do
    if connect "${user}_user" "${database}_db"; then reached=yes; else reached=no; fi
    if [ "$user" = "$database" ]; then expected=yes; else expected=no; fi
    if [ "$reached" != "$expected" ]; then
      echo "FAIL: ${user}_user -> ${database}_db reached=$reached expected=$expected"
      failed=1
    fi
  done
done
[ "$failed" -eq 0 ] && echo "PASS: every service can reach only its own database"
exit "$failed"
