#!/usr/bin/env bash
# Install a GitHub Actions self-hosted runner for this repository on an Ubuntu/Debian
# server, set up to run .github/workflows/ci.yml exactly as GitHub's ubuntu-latest does.
#
# Why: GitHub-hosted runners stop when the account's Actions billing is blocked
# (scheduled runs on master failed from 2026-10-28 with "recent account payments have
# failed"). Self-hosted runners use no hosted minutes.
#
# What ci.yml needs from the machine, and what this installs for it:
#   * Docker            - every `services:` block (postgres, redis) is a container, and
#                         service containers only work on Linux runners with Docker.
#   * Google Chrome     - the live-DOM sweep launches playwright-core with channel 'chrome'.
#   * git, curl, jq, unzip, build tools - what ubuntu-latest has and the steps assume.
#   uv and Node are installed per job by setup-uv / setup-node, as on GitHub.
#
# Usage (as root, on the server):
#   RUNNER_TOKEN=<token> ./setup-ci-runner.sh
#
# The token comes from GitHub: repository Settings -> Actions -> Runners ->
# New self-hosted runner (it is the value after --token). It is single-use and
# expires after one hour. It is read from the environment, never from argv, so it does
# not show up in `ps` or shell history.
#
# Optional environment:
#   RUNNER_REPO     owner/repo           (default Mazen-109/ai-recon-engine)
#   RUNNER_NAME     runner name          (default: this host's name)
#   RUNNER_LABELS   extra labels         (default recon-ci; ci.yml targets this label)
#   RUNNER_VERSION  e.g. 2.329.0         (default: latest release)
#   RUNNER_USER     unix account         (default github-runner)
set -euo pipefail

RUNNER_REPO="${RUNNER_REPO:-Mazen-109/ai-recon-engine}"
RUNNER_NAME="${RUNNER_NAME:-$(hostname)}"
RUNNER_LABELS="${RUNNER_LABELS:-recon-ci}"
RUNNER_USER="${RUNNER_USER:-github-runner}"
RUNNER_HOME="/home/${RUNNER_USER}"
RUNNER_DIR="${RUNNER_HOME}/actions-runner"

die() { echo "error: $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root (sudo -E $0), so packages and the service can be installed"
[[ -n "${RUNNER_TOKEN:-}" ]] || die "RUNNER_TOKEN is not set; see the header of this script"
command -v apt-get >/dev/null || die "this script supports Ubuntu/Debian (apt) only"
[[ "$(uname -m)" == "x86_64" ]] || die "x86_64 only: Google Chrome has no Linux arm64 build"

echo "==> Base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl git jq unzip tar gnupg build-essential

echo "==> Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

echo "==> Google Chrome (the sweep's browser)"
if ! command -v google-chrome >/dev/null; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
    | gpg --dearmor --yes -o /etc/apt/keyrings/google-chrome.gpg
  echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
    > /etc/apt/sources.list.d/google-chrome.list
  apt-get update -q
  apt-get install -y -q google-chrome-stable
fi

echo "==> Ports the jobs bind"
# The backend and sweep jobs publish postgres on 5432 and redis on 6379 and start the
# API on 8000 and the UI on 5173. Something already listening there fails the job.
for port in 5432 6379 8000 5173; do
  if ss -ltn "sport = :${port}" | grep -q LISTEN; then
    echo "warning: port ${port} is already in use on this host; CI jobs that need it will fail" >&2
  fi
done

echo "==> Runner account ${RUNNER_USER}"
if ! id "${RUNNER_USER}" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash "${RUNNER_USER}"
fi
# Docker access is root-equivalent on this host. That is the price of service
# containers; it is why this runner should serve this private repository only.
usermod -aG docker "${RUNNER_USER}"

echo "==> Runner ${RUNNER_VERSION:-latest}"
if [[ -z "${RUNNER_VERSION:-}" ]]; then
  RUNNER_VERSION="$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest \
    | jq -r .tag_name | sed 's/^v//')"
fi
tarball="actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
url="https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/${tarball}"
# The release notes publish each tarball's SHA-256; check it before unpacking.
expected="$(curl -fsSL "https://api.github.com/repos/actions/runner/releases/tags/v${RUNNER_VERSION}" \
  | jq -r .body \
  | grep -oP "(?<=<!-- BEGIN SHA linux-x64 -->)[0-9a-f]{64}(?=<!-- END SHA linux-x64 -->)" || true)"
[[ -n "${expected}" ]] || die "could not read the published SHA-256 for ${tarball}"

install -d -o "${RUNNER_USER}" -g "${RUNNER_USER}" "${RUNNER_DIR}"
tmp="$(mktemp)"
curl -fsSL -o "${tmp}" "${url}"
echo "${expected}  ${tmp}" | sha256sum -c - >/dev/null || die "SHA-256 mismatch for ${tarball}"
tar -xzf "${tmp}" -C "${RUNNER_DIR}"
rm -f "${tmp}"
chown -R "${RUNNER_USER}:${RUNNER_USER}" "${RUNNER_DIR}"
"${RUNNER_DIR}/bin/installdependencies.sh"

echo "==> Registering with ${RUNNER_REPO} as ${RUNNER_NAME} [${RUNNER_LABELS}]"
cd "${RUNNER_DIR}"
sudo -u "${RUNNER_USER}" RUNNER_TOKEN="${RUNNER_TOKEN}" bash -c '
  ./config.sh --unattended --replace \
    --url "https://github.com/'"${RUNNER_REPO}"'" \
    --token "$RUNNER_TOKEN" \
    --name "'"${RUNNER_NAME}"'" \
    --labels "'"${RUNNER_LABELS}"'" \
    --work _work
'

echo "==> Service"
./svc.sh install "${RUNNER_USER}"
./svc.sh start
./svc.sh status --no-pager || true

echo
echo "Done. The runner should show as Idle under Settings -> Actions -> Runners."
