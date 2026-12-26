# Packaging validation

Run from the repository root with existing developer dependencies. These checks
do not start containers, query a normal database or authorize deployment.

```bash
python3 deploy/docker/check.py
docker compose --profile maintenance --env-file deploy/docker/base-images.env \
  --env-file deploy/docker/.env.example -f deploy/docker/compose.yaml \
  config --format json > /FRESH-EXTERNAL-OUTPUT/compose-example.json
PACKAGING_CONFIG_JSON=/FRESH-EXTERNAL-OUTPUT/compose-example.json \
  python3 -B -m unittest discover -s deploy/docker/tests -v
ruff check deploy/docker
ruff format --check deploy/docker
sh -n deploy/docker/proxy/entrypoint.sh
node apps/web/scripts/run-unit-tests.mjs
```

On Windows use the existing `.venv/Scripts/python.exe`; save Compose stdout as
UTF-8 rather than Windows PowerShell's UTF-16 redirection. An empty Docker CLI
configuration may need an explicitly installed Compose plugin path; never copy
registry credentials into the repository to make a configuration test work.

The unit tests exercise file-secret behavior, URL encoding, origin/role/SMTP
refusal, secret-error sanitization, explicit migration gates and restricted
Compose topology. Permission snapshots are pure refusal tests, not PostgreSQL ACL
qualification. Example refs intentionally fail release validation. No successful
deployment should be inferred from an example-config pass.

The initial packaging evidence also resolves the Linux marker/extra dependency
closure from public package metadata and downloads all43 CPython3.12/Linux amd64
wheels with `pip download --no-deps --require-hashes --only-binary=:all:` and explicit
target tags. This downloads files outside the repository, **does not install host
dependencies**, and does not replace a real Linux image install/build test.

With a separately approved Docker engine and disposable target, build locally,
inspect filesystem/image history for excluded secrets, test non-root/read-only
startup and actual nginx/TLS config, then run the PostgreSQL/backup/restore and
application acceptance matrix in README/OPERATIONS. Do not use the normal database
or target server as a substitute build/qualification sandbox.
