# Client trust for internal staging HTTPS

These are separately approved administrator procedures, not operations executed by
the repository tools. The current staging URL is `https://172.16.49.59`; do not
connect to it automatically during source/build qualification.

## Obtain and verify public CA material

Obtain the approved public issuing CA chain from the organization's PKI owner and
compare its SHA-256 certificate fingerprint through an independent trusted channel.
Check CA basic constraints, validity and the intended certificate chain. Distribute
public certificates only: never distribute a CA/server private key or a PFX.
Do not install the server leaf as a trusted root to hide a chain/SAN problem.
The server must present its leaf plus intermediates and have an **iPAddress SAN**
for `172.16.49.59`, not merely a CN or DNS SAN spelling the IP.

Example public inspection, on an approved administrative machine:

```bash
openssl x509 -in APPROVED-ROOT-CA.crt -noout -subject -issuer -dates -fingerprint -sha256
openssl x509 -in APPROVED-SERVER-LEAF.crt -noout -ext subjectAltName
```

A matching fingerprint is an identity check, not an authorization to trust a CA.
Get approval for the trust scope/devices and record the exact CA thumbprint and
rollback owner. Enterprise GPO/MDM distribution is preferable to ad-hoc imports.

## Windows lab/client trust

With explicit local administrator approval, use the managed certificate console
or an elevated command prompt to import the verified **root CA** into the machine
Trusted Root Certification Authorities store:

```powershell
certutil -addstore Root "C:\APPROVED-PUBLIC-CA\staging-root-ca.cer"
```

Install verified intermediate certificates into the intermediate CA store according
to PKI policy, not the root store. A current-user import does not establish trust
for a LocalService agent; qualify the real service/account and Python TLS trust
behavior on a disposable VM. Browser trust and the frozen agent's TLS trust must
both be checked. No trust-store, service or registry command was run in this phase.

## Ubuntu lab/client trust

After verifying the public PEM root and obtaining approval:

```bash
sudo install -m 0644 APPROVED-ROOT-CA.crt /usr/local/share/ca-certificates/lingaasys-staging-root.crt
sudo update-ca-certificates
```

Record the original destination state first; do not overwrite another CA file.
Applications/browsers with their own trust stores require their own managed policy.
Container trust is separate from host trust. Do not mount a private key as a CA
bundle or replace the public CA bundle with an unrelated leaf.

## Acceptance and rollback

An authorized human must inspect the actual browser chain and verify a fresh visit
has no trust/SAN/expiry warning. Use normal verified HTTPS clients; never use
`curl -k`, ignore-certificate-errors, disabled certificate checking or browser
exception pages. IP staging continues to disable WebAuthn regardless of CA trust.
Trust does not remove the RP/domain requirement or constitute MFA verification.

Rollback must be separately approved and remove only the exact newly installed CA
from its recorded store/path after checking dependencies. Never clear a trust
store or delete unrelated certificates. Re-run normal verification afterward.

References: [Ubuntu CA installation](https://ubuntu.com/server/docs/how-to/security/install-a-root-ca-certificate-in-the-trust-store/),
[Microsoft certutil](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/certutil).
