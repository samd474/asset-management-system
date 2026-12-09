#!/bin/sh
# Create .env with generated secrets. Never overwrites an existing one.
set -eu
cd "$(dirname "$0")"
if [ -e .env ]; then echo ".env already exists; leaving it alone."; exit 0; fi
secret() { printf 'Aa1_%s' "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"; }
umask 077
sed -e "s/^SECRET_KEY=\$/SECRET_KEY=$(secret)$(secret)/" -e "s/^SA_PASSWORD=\$/SA_PASSWORD=$(secret)/" \
    -e "s/^DB_PASSWORD=\$/DB_PASSWORD=$(secret)/" .env.example > .env
echo "Created .env. Next: docker compose up -d --build"
