# HexStrike execution backend — isolated deployment

Spec 006 (T001). This directory holds the compose overlay that runs the HexStrike backend on
an **internal, ingress-less network reachable only from the worker**. It is the operational
half of the constitution's isolation requirement (Principle II, FR-013): the platform points
tools at a target only after the gate clears it, and the backend those tools run on is
unreachable from anywhere but the worker.

## Run it

```bash
docker compose -f docker-compose.yml -f deploy/hexstrike/docker-compose.yml \
  --profile engine up -d
```

Set `HEXSTRIKE_IMAGE` to the HexStrike AI image you built (see `BUILD.md` — upstream ships
no image and installs no tools, so the backend image is ours to build), and point the
worker at it with `HEXSTRIKE_BASE_URL=http://hexstrike:8888` (the overlay sets this). An
optional `HEXSTRIKE_TOKEN` is sent as a bearer header and is never logged.

## What the overlay guarantees

- **No published port.** The `hexstrike` service declares no `ports:`; nothing on the host or
  the outside can reach it.
- **Internal network.** `hexstrike_internal` is `internal: true`, so Docker gives it no
  gateway. Only services that join it can talk to the backend.
- **Only the worker joins it.** The API and the relay are not members, so a request that
  reaches the platform can never be proxied through to the backend.
- **Hardened runtime.** Non-root, read-only root filesystem, all capabilities dropped,
  `no-new-privileges`, a pids cap, and CPU/memory limits.
- **No free-form command path.** `/api/command` is in no profile and the typed client exposes
  no method that can construct it (asserted by `test_hexstrike_client_no_command.py`).

## Operator isolation check (manual, isolated host only)

From an external vantage, confirm the backend has **no reachable port**:

```bash
# From the host (not inside the worker): the port is not published, so this must fail.
curl -sS --max-time 3 http://localhost:8888/health && echo "REACHABLE — FAIL" || echo "unreachable — ok"

# From inside the worker, it must succeed:
docker compose exec worker curl -fsS http://hexstrike:8888/health
```

Confirm the container is non-root with caps dropped:

```bash
docker compose exec hexstrike id          # uid=10001, not 0
docker inspect "$(docker compose ps -q hexstrike)" \
  --format '{{.HostConfig.CapDrop}} pids={{.HostConfig.PidsLimit}}'
```

See `specs/006-hexstrike-integration/quickstart.md` ("Operator check") and
`docs/operations.md` §11.
