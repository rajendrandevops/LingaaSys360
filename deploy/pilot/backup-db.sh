#!/usr/bin/env bash
# Reviewed local Ubuntu lab only. No remote connection or password arguments.
set -euo pipefail
umask 077
if [[ $# -ne 3 || "$1" != "--approved-local-backup" ]]; then
    echo 'Usage: backup-db.sh --approved-local-backup LAB_MANIFEST PILOT_ENV' >&2
    exit 2
fi
pilot_here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python3 "$pilot_here/pilot_lab.py" check-host --manifest "$2" >/dev/null
python3 "$pilot_here/pilot_lab.py" check-env --manifest "$2" --env-file "$3" >/dev/null
pilot_root="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["root"])' "$2")"
pilot_project="$(python3 -c 'import json,sys; print("lingaasys360-pilot-"+json.load(open(sys.argv[1]))["lab_id"])' "$2")"
pilot_docker=(env -i "PATH=$PATH" HOME=/nonexistent DOCKER_CONFIG=/nonexistent docker)
pilot_compose=("${pilot_docker[@]}" compose --env-file "$pilot_here/../docker/base-images.env"
    --env-file "$3" -f "$pilot_here/compose.yaml" -p "$pilot_project")
# Refuse a replaced backup directory. Parent path approval is still an operator gate.
[[ -d "$pilot_root/backups" && ! -L "$pilot_root/backups" ]]
[[ "$(stat -c '%u:%a' "$pilot_root/backups")" == '0:700' ]]
pilot_backup="$pilot_root/backups/$(date -u +%Y%m%dT%H%M%SZ)-$$.dump.partial"
# noclobber prevents replacing an earlier backup. Failed partials are retained.
set -o noclobber
"${pilot_compose[@]}" exec -T db sh -eu -c \
    'exec pg_dump -U ls360_bootstrap -d "$POSTGRES_DB" --format=custom' > "$pilot_backup"
"${pilot_compose[@]}" exec -T db pg_restore --list < "$pilot_backup" >/dev/null
pilot_final="${pilot_backup%.partial}"
[[ ! -e "$pilot_final" ]]
mv -n -- "$pilot_backup" "$pilot_final"
sha256sum -- "$pilot_final" > "$pilot_final.sha256"
echo 'PILOT_BACKUP_CREATED_NOT_RESTORE_QUALIFIED'
# Local mode-0600 dump is not encrypted. Approved encryption/off-host custody and
# a successful independent restore are mandatory before pilot acceptance.
