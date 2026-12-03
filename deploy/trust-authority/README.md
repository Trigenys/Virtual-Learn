# Virtual Learn — private authority staging deployment

Actual Auth registration: Trigenys/trigenys-auth PR #23. Resource identifier https://virtual-learn.trigenys.com/trust; public PKCE client virtual-learn-trust, no default privileges. The client must be reconciled on the actual IdP and an operator must be explicitly assigned before login. The server is loopback HTTPS only; do not expose via Caddy before reviewing production gates, authenticating the service endpoint, configuring TLS, manufacturer roots and actual enrollment.

## Start on an authorized Linux host (not executed on VPS)
Use a dedicated service account and a private persistent state directory, never the client device or shared backups. Node 24.23.0, Python 3.13, OpenSSL 3 and tpm2-tools; the container image pins `node:24.23.0-trixie-slim` by digest (Debian 13: python3.13, SQLite 3.46.1, OpenSSL 3.5), exact versions declared and drift-checked in `security/supply-chain/components.json`. Install the existing exact package lock with npm ci --ignore-scripts. Supply absolute paths to the state directory, an approved JSON ACL, the separate signing keys, approved TLS material and tuf-js. The service refuses missing files and unsafe key modes. No default assignment, no automatic enrollment, no secrets committed. Example ACL (empty = deny all): {"schema":1,"assignments":[]}. Add explicit approved sub/org/device/repository/epoch tuples; changes take effect on the next request, no restart. Never grant by organization membership alone.

Start:
```bash
python spikes/tuf-offline/authority_service.py --state /var/lib/virtual-learn-trust --keys /etc/virtual-learn-trust/keys --config /etc/virtual-learn-trust/acl.json --tuf-module "$PWD/spikes/tuf-offline/node_modules/tuf-js" --port 8794
```

This is a runnable private service entrypoint using real OIDC discovery/JWKS, not a production rollout. Endpoint /health is unauthenticated status only. All trust routes require the exact client_id, issuer, audience, explicit role and approved tuple. The native operator auth_client.login() opens system browser with the exact registered loopback and returns an in-memory access token; never log it. Actual operator login requires their interaction.

Deployment gates: authenticated access to host, available disk/RAM and port, private service identity, actual signed manufacturer trust policy and enrollment procedure, independently protected backups/checkpoint restoration, Auth registration live and operator assignment, Caddy TLS/ACL review and end-to-end qualification. No production secret or VM provisioned by this commit. No change to other applications.

## Private deployment in one command

On the authorized Linux host, from the exact archived revision: `bash deploy/trust-authority/apply-private.sh --initialize` (or `--update` for existing state). Checks available resources, generates distinct keys locally, initializes a new state only on explicit command, builds and starts the isolated container, verifies TLS health on loopback. No published public route or default ACL, no Auth/Caddy changes. Missing state on update is an incident; no reset. Staging certificate 30 days: rotate under operator procedure before expiration. Use an SSH tunnel for restricted verification. Approved enrollment, manufacturer roots, actual role grants, key custody, independent recovery and operational qualification remain necessary.
