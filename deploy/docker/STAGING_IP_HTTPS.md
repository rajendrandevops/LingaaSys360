# Explicit staging-only IP HTTPS

This opt-in is limited to a canonical RFC1918 IPv4 HTTPS origin on port 443.
Production remains DNS-only. The application still runs with
`LINGAASYS_ENVIRONMENT=production` so production cookie/security settings remain
in force; `DEPLOYMENT_MODE=staging-ip` is a separate container admission policy.

For the requested host, the non-secret example uses:

```dotenv
STAGING_HTTPS_IP=172.16.49.59
APP_HOST=172.16.49.59
APP_ORIGIN=https://172.16.49.59
WEBAUTHN_RP_ID=webauthn-disabled.invalid
WEBAUTHN_ENABLED=false
```

Both the explicit Compose overlay and exact approved IP are required. There is
no automatic fallback. Unknown modes, public/loopback/link-local/IPv6 addresses,
HTTP, alternate ports, paths, wildcard/additional allowed origins, missing/true
WebAuthn flags and IP RP IDs are refused. The inactive RP sentinel deliberately
cannot match the IP origin. Switching back to a DNS deployment requires the base
Compose configuration and its original exact DNS/RP settings, not a flag toggle.
Existing backend WebAuthn and CSRF code is unchanged.

## Certificate prerequisite

Supply an approved, browser-trusted server certificate whose **iPAddress SAN**
contains `172.16.49.59`; a DNS SAN spelling the IP or a common name alone is not
enough. The staging backend/maintenance mount only the same public certificate
used by the proxy. Before secrets/DB access the entrypoint checks its current
validity, IP SAN, leaf status and server-auth EKU when present. Nginx retains its
existing TLS 1.2/1.3 configuration and certificate/key matching checks.

These leaf checks do not establish chain trust/revocation or prove what the browser
received. The client must trust the approved issuing chain and successfully verify
the exact HTTPS IP without a warning. Never use browser exceptions, curl -k,
disabled verification, a DNS-to-IP RP substitution or trust-store changes to force
a pass. No certificate, key or trust store is generated/modified by this change.

## Validate and build (no container/database startup)

Copy the example to an external reviewed non-secret release env; supply the
existing protected paths and real image refs separately. Do not edit actual
secrets, database volumes or running containers to run these configuration checks.
From the repository root:

```bash
python3 -B deploy/docker/check.py --staging-ip \
  --env-file deploy/docker/.env.staging-ip.example
# After supplying reviewed image refs and actual protected files:
python3 -B deploy/docker/check.py --release --staging-ip \
  --env-file /APPROVED-EXTERNAL-PATH/staging-ip.env
```

Example preflight checks structure only. Release preflight also inspects the public
certificate. Neither starts containers or authorizes a rollout. All release refs
in the example are placeholders until genuine image builds/publication succeed.

After the security/packaging tests pass, an already approved Linux Docker/Buildx
engine can build a new version locally:

```bash
python3 -B deploy/docker/build_images.py --registry lingaasys360 \
  --version 0.1.0-staging-ip.1 --output /FRESH-EXTERNAL-PATH/build-staging-ip.json
```

The tool refuses an existing tag and does not push/deploy/start services. Use the
existing README/OPERATIONS release procedures; explicit staging deployments must
combine `-f deploy/docker/compose.yaml -f deploy/docker/compose.staging-ip.yaml`.
Do not run migration/provisioning commands merely to switch presentation origins.
Previously produced source archives/images do not contain this correction; retain
those historical artifacts unchanged and build a new reviewed version.

## Scope and verification limits

Password-first login, TOTP and recovery remain the existing workflows. Passkey
registration/authentication cannot be activated in this mode. The capability API
continues to report its real false rollout flag. Allowed origins remain exactly
`["https://172.16.49.59"]`; cookies still require the exact Origin and browser
request header for mutations. This mode adds no administrative authority or MFA
exception. No production/staging SQL, secret, volume or running container is touched.

Unit tests use ephemeral synthetic public certificates; they do not prove trusted
HTTPS on the target server. Real image execution, proxy TLS and the client's
certificate-chain acceptance remain release checks, not implied passing results.

References: [WebAuthn RP ID](https://www.w3.org/TR/webauthn-3/),
[cryptography X.509](https://cryptography.io/en/latest/x509/reference/).

## Stabilization networking

The API network now reserves distinct PROXY_API_IP (172.29.236.2) and BACKEND_API_IP
(172.29.236.3) defaults. The entrypoint trusts only PROXY_API_IP; never add the
backend address, a subnet or a wildcard to that trust setting. Preflight refuses
collisions, unspecified/dynamic backend addresses and reserved network/gateway IPs.
See [CLIENT_TRUST.md](CLIENT_TRUST.md); no CA trust was installed automatically.
