# Building the HexStrike execution-backend image

Spec 006. This builds the image the worker talks to — the `HEXSTRIKE_IMAGE` that
`deploy/hexstrike/docker-compose.yml` runs on the isolated, ingress-less network.

## Why we build it at all

Upstream HexStrike AI ([0x4m4/hexstrike-ai](https://github.com/0x4m4/hexstrike-ai)) does
**not** publish an official image and does **not** install the tools itself. It is a Flask
API server (`hexstrike_server.py`, port 8888) that runs security tools via `subprocess` —
the tools must already be on the host. So there is nothing to simply `docker pull`; the
backend image is ours to build: the upstream server plus the tools, in one image.

We do **not** build the whole 150-tool catalogue. The image installs only the tools our
profiles can dispatch (allow-listed in
`backend/src/services/scans/backends/hexstrike/profiles.py`):

| Profile  | Tools |
|----------|-------|
| recon    | subfinder, dnsx, httpx, naabu |
| web      | + katana, nuclei |
| exploit  | + metasploit-framework (msfconsole/msfvenom), pwntools, angr |

Anything not on that list can never be routed to (the client has no method for it and the
denylist rejects `/api/command`), so it has no place in the image.

## Build and run

```bash
# Pin HEXSTRIKE_REF to a REVIEWED upstream commit — never ship `main`.
docker build \
  --build-arg HEXSTRIKE_REF=<reviewed-commit-sha> \
  -t hexstrike-ai:local \
  deploy/hexstrike

# Then point the worker at it via the overlay:
HEXSTRIKE_IMAGE=hexstrike-ai:local \
  docker compose -f docker-compose.yml -f deploy/hexstrike/docker-compose.yml \
  --profile engine up -d
```

## Not yet build-verified

The `Dockerfile` was authored in an environment without Docker; a multi-GB
Kali/Metasploit build could not be run or tested there. Treat it as a reviewed starting
point, not a proven image. Expect to confirm on a Docker host:

- the ProjectDiscovery package names in Kali (`httpx-toolkit` is deliberate — the bare
  `httpx` is the unrelated Python client);
- that `hexstrike_server.py`'s request/response shapes still match our typed client
  (`client.py`) at the pinned `HEXSTRIKE_REF`;
- `metasploit-framework` first-run database setup, if the exploit profile needs it.

## Non-root and raw sockets

The compose overlay runs the container as user `10001` with all capabilities dropped. With
`CAP_NET_RAW` gone, `naabu`/`nmap` fall back to TCP connect scans instead of SYN scans.
That is the intended trade: a tool-execution host is the one container most worth treating
as hostile to its own host, so it does not run as root. If SYN scanning is later required,
it must be a deliberate, narrow capability grant, not a return to root.
