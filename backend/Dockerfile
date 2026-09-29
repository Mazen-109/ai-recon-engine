# syntax=docker/dockerfile:1.7
#
# T137 — production image for the API.
#
# Build context is `backend/`, not the repository root:
#
#     docker build -t recon-api:local backend/
#
# The frontend is a static bundle served by a CDN or reverse proxy; it has no
# business in this image, and a root-context build would copy it in along with
# `specs/` and `.git/`. `backend/.dockerignore` trims what is left.
#
# Three constitution requirements shape this file:
#
#   * "Docker; every service runs identically in dev, CI, and production"
#     (Technology & Security Constraints) — so the runtime stage installs from
#     `uv.lock`, the same pinned set CI resolves, with no `--upgrade` anywhere.
#   * "workers in Docker as non-root" (Principle V). Spec 001 ships no worker,
#     but the API gets the same treatment: an unprivileged user, no build
#     toolchain in the final layer, and a filesystem it cannot write to.
#   * "Migrations run before application rollout" (Workflow gate 6) — so this
#     image does **not** migrate on start. See the note above CMD.

# ── Build stage ───────────────────────────────────────────────────────────────

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies resolve from the lockfile in their own layer, so a source-only
# change does not re-resolve or re-download anything. `--no-install-project`
# keeps the application itself out of this step; it is installed below.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY pyproject.toml uv.lock alembic.ini ./
COPY src/ ./src/
COPY migrations/ ./migrations/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# ── Runtime stage ─────────────────────────────────────────────────────────────

FROM python:3.12-slim-bookworm AS runtime

# `tini` reaps zombies and forwards SIGTERM, so a rolling restart drains
# in-flight requests instead of having the orchestrator SIGKILL them.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends tini; \
    rm -rf /var/lib/apt/lists/*; \
    groupadd --system --gid 10001 recon; \
    useradd --system --uid 10001 --gid recon --no-create-home --shell /usr/sbin/nologin recon

WORKDIR /app

COPY --from=builder --chown=root:root /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Owned by root, run as recon: the process can read its own code and cannot
# rewrite it. This is what makes `--read-only` viable at run time —
#
#     docker run --read-only --tmpfs /tmp --cap-drop ALL ...
#
# — which Principle V mandates for the worker image Spec 004 will add, and
# which costs nothing to satisfy here.
USER recon:recon

EXPOSE 8000

# Liveness only. `/ready` is deliberately not used here: a readiness failure
# means a dependency is down, and restarting the container does not fix a
# database outage — it converts degradation into an outage (see T039).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

ENTRYPOINT ["/usr/bin/tini", "--"]

# No `alembic upgrade head` here, and that is deliberate (FR-033, research R9).
# Migrations are a separate, ordered deployment step; running them from the
# application entrypoint means N replicas racing the same DDL on rollout, and
# it removes the operator's chance to stop between "schema changed" and "new
# code serving". The schema-revision guard in `src/main.py` makes the omission
# safe: a container started against an unmigrated database reports not-ready
# and refuses to serve rather than operating on a schema it does not expect.
#
# TLS terminates at the ingress or load balancer in front of this container,
# which is why no certificate is baked in and uvicorn listens on plain HTTP
# inside the pod network. The constitution's "TLS everywhere" is satisfied by
# that hop being the only unencrypted one and it never leaving the node. Two
# settings depend on it and will misbehave if the proxy is missing:
# `--proxy-headers` below trusts `X-Forwarded-*` (so `ip_address` on audit
# entries and the per-source throttle see the real client, not the proxy), and
# the refresh cookie is issued `Secure`, so a browser will silently drop it
# over plain HTTP. Deploying this without TLS in front does not fail loudly —
# it fails as "sign-in does not persist".
#
# `--forwarded-allow-ips` is the peer list uvicorn will believe `X-Forwarded-For`
# from, and it defaults to loopback here rather than `*` on purpose. Trusting any
# peer means anyone who can reach this port sets their own apparent address: the
# per-source throttle in `rate_limit.py` never trips (every attempt looks like a
# new client) and `ip_address` on every audit entry becomes attacker-controlled.
# Those are the two controls that detect credential stuffing, so the wildcard
# quietly disables exactly the defence CR-Audit item 6 exists to provide.
#
# Set it at deploy time to the ingress that actually fronts this container:
#
#     docker run -e FORWARDED_ALLOW_IPS=10.0.0.0/8 ...
#
# The failure mode of getting this wrong is now visible — client IPs collapse to
# the proxy's address, which shows up in the audit trail — rather than silent
# acceptance of forged headers.
ENV FORWARDED_ALLOW_IPS=127.0.0.1

CMD ["sh", "-c", "exec uvicorn src.main:app \
     --host 0.0.0.0 \
     --port 8000 \
     --proxy-headers \
     --forwarded-allow-ips \"$FORWARDED_ALLOW_IPS\" \
     --no-server-header \
     --workers 4"]
