#!/usr/bin/env bash
# Only a separately approved NEW local Ubuntu pilot; never SSH or start app/MSI.
set -euo pipefail
if [[ $# -ne 3 || "$1" != "--approved-fresh-local-db" ]]; then
    echo 'Usage: start-db.sh --approved-fresh-local-db LAB_MANIFEST PILOT_ENV' >&2
    exit 2
fi
pilot_here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python3 "$pilot_here/pilot_lab.py" check-host --manifest "$2" >/dev/null
python3 "$pilot_here/pilot_lab.py" check-env --manifest "$2" --env-file "$3" >/dev/null
pilot_project="$(python3 -c 'import json,sys; print("lingaasys360-pilot-"+json.load(open(sys.argv[1]))["lab_id"])' "$2")"
# Ignore inherited Compose overrides, remote Docker contexts and stored logins.
pilot_docker=(env -i "PATH=$PATH" HOME=/nonexistent DOCKER_CONFIG=/nonexistent docker)
pilot_compose=("${pilot_docker[@]}" compose --env-file "$pilot_here/../docker/base-images.env"
    --env-file "$3" -f "$pilot_here/compose.yaml" -p "$pilot_project")
"${pilot_compose[@]}" config --quiet
# Refuse pre-existing project resources: no reuse, repair, recreation or cleanup.
for kind in container volume network; do
    pilot_resources="$("${pilot_docker[@]}" "$kind" ls --filter "label=com.docker.compose.project=$pilot_project" --quiet)"
    if [[ -n "$pilot_resources" ]]; then
        echo 'PILOT_PROJECT_ALREADY_EXISTS_REVIEW_REQUIRED' >&2
        exit 2
    fi
done
"${pilot_compose[@]}" up -d --no-build --pull never db
echo 'Fresh pilot DB started; schema, grants, API and native qualification still required.'
