#!/usr/bin/env bash
# One persistent GitHub Actions self-hosted runner on an Ubuntu/Debian VPS, run by systemd
# as the unprivileged service account `actions`, able to run Docker jobs.
#
# For trusted PRIVATE repositories only. The runner's account is in the `docker` group,
# and the Docker socket is root-equivalent on this host: never point it at a public
# repository, a fork's pull request, or a job that holds production secrets.
#
# Run it as a sudo-capable admin, one phase at a time, in this order:
#
#   ./setup-ci-runner.sh inspect   # read-only: OS, arch, disk, memory, Docker, SSH, earlier setup
#   ./setup-ci-runner.sh docker    # Docker Engine + Compose plugin if absent, log rotation, test
#   ./setup-ci-runner.sh user      # the `actions` service account, home /opt/actions-runner
#   ./setup-ci-runner.sh chrome    # optional: Google Chrome, which ci.yml's live-DOM sweep needs
#   ./setup-ci-runner.sh runner    # download, register (asks for URL, token, name), systemd
#   ./setup-ci-runner.sh verify    # read-only: the checks the setup promises
#
# A second runner beside an existing one (same `actions` account, its own directory and
# systemd service, the existing runner untouched):
#   RUNNER_DIR=/opt/actions-runner-recon ./setup-ci-runner.sh runner
#   RUNNER_DIR=/opt/actions-runner-recon ./setup-ci-runner.sh verify
#
# Every phase that changes something prints what it will change and asks before doing it.
# Nothing here touches SSH, the firewall, passwords, existing users' groups or sudo rules,
# reboots, prunes, or deletes an existing file, volume or directory.
#
# The registration token is read from the terminal with echo off and handed to the runner
# through its environment (ACTIONS_RUNNER_INPUT_TOKEN), so it never appears in argv, `ps`,
# shell history, this script's output, or a file.
set -euo pipefail

RUNNER_USER=actions
# The account's home. A runner can live there or, for a second runner on the same host,
# in its own directory: RUNNER_DIR=/opt/actions-runner-recon ./setup-ci-runner.sh runner
RUNNER_HOME=/opt/actions-runner
RUNNER_DIR="${RUNNER_DIR:-$RUNNER_HOME}"
RUNNER_LABEL=ci-private
DAEMON_JSON=/etc/docker/daemon.json

# ── helpers ──────────────────────────────────────────────────────────────────────────
say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

confirm() {
  # Explain first, then ask. ASSUME_YES=1 skips the question for an unattended run.
  [[ "${ASSUME_YES:-0}" == 1 ]] && return 0
  local answer
  read -r -p "    Proceed? [y/N] " answer </dev/tty
  [[ "$answer" =~ ^[Yy]$ ]] || die "stopped; nothing further was changed"
}

need_sudo() {
  sudo -v || die "this phase needs sudo"
}

runner_units() {
  { systemctl list-unit-files --no-legend 'actions.runner.*' 2>/dev/null || true; } | awk '{print $1}'
}

os_id() { . /etc/os-release; echo "$ID"; }
os_codename() { . /etc/os-release; echo "${VERSION_CODENAME:-}"; }

runner_arch() {
  case "$(uname -m)" in
    x86_64) echo x64 ;;
    aarch64) echo arm64 ;;
    *) die "unsupported architecture $(uname -m)" ;;
  esac
}

# ── 1. inspect (read-only) ────────────────────────────────────────────────────────────
phase_inspect() {
  say "System"
  . /etc/os-release
  info "OS:            ${PRETTY_NAME}"
  info "Kernel / arch: $(uname -r) / $(uname -m)"
  info "CPUs:          $(nproc)"
  free -h | sed 's/^/    /'
  df -h / /opt 2>/dev/null | sed 's/^/    /' | awk '!seen[$0]++'

  say "Current user and sudo"
  info "user: $(id -un)  groups: $(id -Gn)"
  if sudo -n true 2>/dev/null; then
    info "sudo: yes, without a password prompt"
  elif sudo -l -n >/dev/null 2>&1 || id -Gn | grep -qwE 'sudo|wheel'; then
    info "sudo: yes (will prompt for the password)"
  else
    warn "this account does not appear to have sudo"
  fi

  say "SSH"
  for unit in ssh sshd; do
    if systemctl list-unit-files --no-legend "${unit}.service" 2>/dev/null | grep -q .; then
      info "${unit}.service: $(systemctl is-active "${unit}" 2>/dev/null || true) / $(systemctl is-enabled "${unit}" 2>/dev/null || true)"
    fi
  done
  if systemctl list-unit-files --no-legend ssh.socket 2>/dev/null | grep -q .; then
    info "ssh.socket:    $(systemctl is-active ssh.socket 2>/dev/null || true)"
  fi

  say "Docker"
  if command -v docker >/dev/null; then
    info "engine:  $(docker --version)"
    info "compose: $(docker compose version 2>/dev/null || echo 'plugin not installed')"
    info "service: $(systemctl is-active docker 2>/dev/null || true) / $(systemctl is-enabled docker 2>/dev/null || true)"
    local running
    if running="$(sudo -n docker ps -q 2>/dev/null)"; then
      info "running containers: $(grep -c . <<<"$running" || true)"
    else
      info "running containers: unknown (sudo asks for a password; rerun after sudo -v)"
    fi
    info "docker group members: $(getent group docker | cut -d: -f4)"
  else
    info "not installed"
  fi
  if [[ -f "$DAEMON_JSON" ]]; then
    info "$DAEMON_JSON exists:"
    sed 's/^/      /' "$DAEMON_JSON"
  else
    info "$DAEMON_JSON: none"
  fi

  say "Earlier runner setup"
  local units; units="$(runner_units)"
  [[ -n "$units" ]] && info "runner services: ${units//$'\n'/ }" || info "runner services: none"
  if [[ -e "$RUNNER_DIR" ]]; then
    info "$RUNNER_DIR exists (owner $(stat -c %U "$RUNNER_DIR"))"
    [[ -f "$RUNNER_DIR/.runner" ]] && info "  and holds a configured runner"
  else
    info "$RUNNER_DIR: none"
  fi
  if id "$RUNNER_USER" >/dev/null 2>&1; then
    info "user $RUNNER_USER exists: $(getent passwd "$RUNNER_USER")"
  else
    info "user $RUNNER_USER: none"
  fi
  local others
  others="$(find / -xdev -maxdepth 4 -name .runner -path '*runner*' 2>/dev/null | grep -v "^$RUNNER_DIR/" || true)"
  [[ -n "$others" ]] && warn "other runner configurations found: ${others//$'\n'/ }"

  say "Ports ci.yml binds on the host (postgres, redis, API, UI)"
  for port in 5432 6379 8000 5173; do
    if ss -ltnH "sport = :${port}" 2>/dev/null | grep -q .; then
      warn "port ${port} is in use; the CI job that needs it will fail"
    else
      info "${port}: free"
    fi
  done
}

# ── 2. docker ──────────────────────────────────────────────────────────────────────────
merge_log_rotation() {
  # Adds json-file rotation to daemon.json without replacing anything already there.
  # A log driver someone already chose is kept; only missing keys are added.
  sudo python3 - "$DAEMON_JSON" <<'PY'
import json, os, sys
path = sys.argv[1]
cfg = {}
if os.path.exists(path):
    with open(path) as f:
        text = f.read().strip()
    cfg = json.loads(text) if text else {}
driver = cfg.setdefault("log-driver", "json-file")
if driver in ("json-file", "local"):
    opts = cfg.setdefault("log-opts", {})
    opts.setdefault("max-size", "10m")
    opts.setdefault("max-file", "3")
else:
    print(f"    log-driver is {driver!r}; left as it is, no rotation options added", file=sys.stderr)
tmp = path + ".new"
with open(tmp, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(tmp, path)
PY
}

phase_docker() {
  need_sudo
  local id codename; id="$(os_id)"; codename="$(os_codename)"
  [[ "$id" == ubuntu || "$id" == debian ]] || die "Docker's apt repository covers Ubuntu and Debian; this is $id"

  if command -v docker >/dev/null; then
    say "Docker is already installed ($(docker --version)); not reinstalling"
    if ! docker compose version >/dev/null 2>&1; then
      say "The Compose plugin is missing"
      info "Will install: docker-compose-plugin (from the apt sources already configured)"
      confirm
      sudo apt-get update -q
      sudo apt-get install -y -q docker-compose-plugin \
        || warn "docker-compose-plugin is not in the configured apt sources; install it by hand"
    fi
  else
    say "Install Docker Engine and the Compose plugin from Docker's official apt repository"
    info "Adds: /etc/apt/keyrings/docker.asc, /etc/apt/sources.list.d/docker.list"
    info "Installs: docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin"
    confirm
    sudo apt-get update -q
    sudo apt-get install -y -q ca-certificates curl
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL "https://download.docker.com/linux/${id}/gpg" -o /etc/apt/keyrings/docker.asc
    sudo chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${id} ${codename} stable" \
      | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update -q
    sudo apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  fi

  say "Start Docker on boot"
  sudo systemctl enable --now docker.service containerd.service

  say "Log rotation in $DAEMON_JSON"
  local before=""
  [[ -f "$DAEMON_JSON" ]] && before="$(sudo cat "$DAEMON_JSON")"
  if [[ -n "$before" ]] && echo "$before" | python3 -c 'import json,sys; c=json.load(sys.stdin); o=c.get("log-opts",{}); sys.exit(0 if "max-size" in o and "max-file" in o else 1)' 2>/dev/null; then
    info "already set; unchanged"
  else
    info "Will merge into the existing file (other keys kept): log-driver json-file, log-opts max-size 10m, max-file 3"
    [[ -n "$before" ]] && info "A copy of the current file is kept as ${DAEMON_JSON}.bak-<timestamp>"
    info "Docker must restart to read it. Running containers stop and start again unless"
    info "they have no restart policy, in which case they stay stopped."
    info "Running now: $(sudo docker ps --format '{{.Names}}' | tr '\n' ' ')"
    confirm
    sudo install -d -m 0755 /etc/docker
    [[ -n "$before" ]] && sudo cp -p "$DAEMON_JSON" "${DAEMON_JSON}.bak-$(date +%Y%m%d%H%M%S)"
    merge_log_rotation
    if sudo dockerd --validate --config-file "$DAEMON_JSON" >/dev/null 2>&1; then
      info "dockerd accepts the merged file"
    else
      warn "dockerd --validate rejected the file or is unavailable; check before restarting"
      confirm
    fi
    sudo systemctl restart docker
    info "applies to containers created from now on; existing ones keep their log settings"
  fi

  say "Test"
  sudo docker run --rm hello-world | grep -m1 'Hello from Docker' | sed 's/^/    /'
  sudo docker compose version | sed 's/^/    /'
}

# ── 3. user ────────────────────────────────────────────────────────────────────────────
phase_user() {
  need_sudo
  getent group docker >/dev/null || die "the docker group does not exist yet; run the docker phase first"

  if id "$RUNNER_USER" >/dev/null 2>&1; then
    say "User $RUNNER_USER already exists: $(getent passwd "$RUNNER_USER")"
    info "Not modifying it. Check that its home is $RUNNER_HOME and its shell is nologin."
  else
    [[ -e "$RUNNER_HOME" ]] && die "$RUNNER_HOME already exists and no $RUNNER_USER user does; not taking it over"
    say "Create the service account $RUNNER_USER"
    info "system account, own group, home $RUNNER_HOME (mode 750, owned by $RUNNER_USER)"
    info "shell /usr/sbin/nologin and a locked password: no interactive or SSH login"
    info "no sudo rule; added to the docker group only"
    confirm
    sudo useradd --system --user-group --home-dir "$RUNNER_HOME" --create-home \
      --shell /usr/sbin/nologin --comment "GitHub Actions runner" "$RUNNER_USER"
    sudo passwd -l "$RUNNER_USER" >/dev/null
    sudo chmod 750 "$RUNNER_HOME"
  fi

  if ! id -nG "$RUNNER_USER" | grep -qw docker; then
    say "Add $RUNNER_USER (and only $RUNNER_USER) to the docker group"
    confirm
    sudo usermod -aG docker "$RUNNER_USER"
  fi

  say "Check"
  info "$(id "$RUNNER_USER")"
  sudo -u "$RUNNER_USER" docker run --rm hello-world | grep -m1 'Hello from Docker' | sed 's/^/    /'
}

# ── 3b. chrome (optional) ──────────────────────────────────────────────────────────────
phase_chrome() {
  need_sudo
  if command -v google-chrome >/dev/null; then
    say "Google Chrome already installed: $(google-chrome --version)"; return
  fi
  [[ "$(uname -m)" == x86_64 ]] || die "Google Chrome has no Linux arm64 build"
  say "Install Google Chrome from Google's apt repository"
  info "Only ci.yml's live-DOM sweep needs it (playwright-core, channel 'chrome')."
  info "Adds: /etc/apt/keyrings/google-chrome.asc, /etc/apt/sources.list.d/google-chrome.list"
  confirm
  sudo install -d -m 0755 /etc/apt/keyrings
  # Kept ASCII-armored as .asc, which apt reads directly: no gpg needed (minimal
  # Debian has none), the same way Docker's key is installed above.
  sudo curl -fsSL https://dl.google.com/linux/linux_signing_key.pub -o /etc/apt/keyrings/google-chrome.asc
  sudo chmod a+r /etc/apt/keyrings/google-chrome.asc
  echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.asc] https://dl.google.com/linux/chrome/deb/ stable main" \
    | sudo tee /etc/apt/sources.list.d/google-chrome.list >/dev/null
  sudo apt-get update -q
  sudo apt-get install -y -q google-chrome-stable
  info "$(google-chrome --version)"
}

# ── 4. runner ──────────────────────────────────────────────────────────────────────────
phase_runner() {
  need_sudo
  id "$RUNNER_USER" >/dev/null 2>&1 || die "run the user phase first"
  sudo test -f "$RUNNER_DIR/.runner" && die "$RUNNER_DIR already holds a configured runner; pick another RUNNER_DIR"
  local units; units="$(runner_units)"
  if [[ -n "$units" ]]; then
    say "Runner services already on this host (left untouched): ${units//$'\n'/ }"
    info "This adds another one in $RUNNER_DIR. Runners take jobs independently, so two"
    info "jobs can run at once; on a small host they share its CPU, memory and ports."
    confirm
  fi
  if ! sudo test -d "$RUNNER_DIR"; then
    say "Create $RUNNER_DIR (owner $RUNNER_USER, mode 750)"
    confirm
    sudo install -d -o "$RUNNER_USER" -g "$RUNNER_USER" -m 750 "$RUNNER_DIR"
  fi
  command -v jq >/dev/null || { sudo apt-get update -q && sudo apt-get install -y -q jq; }

  local arch version tarball expected tmp
  arch="$(runner_arch)"
  version="${RUNNER_VERSION:-$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name)}"
  version="${version#v}"
  tarball="actions-runner-linux-${arch}-${version}.tar.gz"
  # The release notes publish each tarball's SHA-256 between these markers.
  expected="$(curl -fsSL "https://api.github.com/repos/actions/runner/releases/tags/v${version}" \
    | jq -r .body | grep -oP "(?<=<!-- BEGIN SHA linux-${arch} -->)[0-9a-f]{64}(?=<!-- END SHA linux-${arch} -->)" || true)"
  [[ -n "$expected" ]] || die "could not read the published SHA-256 for $tarball"

  say "Download the official runner $version ($arch) into $RUNNER_DIR"
  info "SHA-256 checked against the release notes before unpacking"
  info "then installdependencies.sh (apt packages the runner needs, as root)"
  confirm
  tmp="$(mktemp)"
  curl -fsSL -o "$tmp" "https://github.com/actions/runner/releases/download/v${version}/${tarball}"
  echo "${expected}  ${tmp}" | sha256sum -c --quiet - || { rm -f "$tmp"; die "SHA-256 mismatch for $tarball"; }
  sudo tar -xzf "$tmp" -C "$RUNNER_DIR"
  rm -f "$tmp"
  sudo chown -R "$RUNNER_USER:$RUNNER_USER" "$RUNNER_DIR"
  # The tarball carries a ./ entry at 755, which root's tar applies to the directory.
  sudo chmod 750 "$RUNNER_DIR"
  sudo "$RUNNER_DIR/bin/installdependencies.sh" >/dev/null

  say "Register"
  local url name token
  read -r -p "    Repository or organization URL (https://github.com/OWNER/REPO): " url </dev/tty
  [[ "$url" =~ ^https://github\.com/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?/?$ ]] || die "not a github.com repository or organization URL"
  read -r -p "    Runner name [ci-vps-01]: " name </dev/tty
  name="${name:-ci-vps-01}"
  [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || die "runner names are letters, digits, dot, dash and underscore"
  read -r -s -p "    Registration token (not echoed): " token </dev/tty; echo
  [[ -n "$token" ]] || die "no token given"

  info "Registering as $name with label $RUNNER_LABEL, run as $RUNNER_USER"
  # The token goes in on stdin from a shell builtin (no argv anywhere, so not in `ps`),
  # becomes ACTIONS_RUNNER_INPUT_TOKEN inside $RUNNER_USER's shell, which the runner reads
  # in place of --token, and is unset here as soon as it is sent.
  printf '%s\n' "$token" | sudo -u "$RUNNER_USER" bash -c '
    IFS= read -r ACTIONS_RUNNER_INPUT_TOKEN; export ACTIONS_RUNNER_INPUT_TOKEN
    cd "$1" && exec ./config.sh --unattended --url "$2" --name "$3" --labels "$4" --work _work
  ' _ "$RUNNER_DIR" "$url" "$name" "$RUNNER_LABEL" 2>&1 | grep -v -i token | sed 's/^/    /' || true
  unset token
  sudo test -f "$RUNNER_DIR/.runner" || die "registration failed; see the output above (an expired token is the usual cause)"

  say "Install and start the systemd service, running as $RUNNER_USER"
  # $RUNNER_DIR is mode 750 and owned by $RUNNER_USER, so the cd happens under sudo too.
  sudo bash -c 'cd "$1" && ./svc.sh install "$2" && ./svc.sh start' _ "$RUNNER_DIR" "$RUNNER_USER" | sed 's/^/    /'
  # svc.sh records the unit it created in .service; that names this runner's service
  # even when others exist.
  local unit; unit="$(sudo cat "$RUNNER_DIR/.service")"
  sudo systemctl enable "$unit" >/dev/null 2>&1 || true
  sleep 5
  if sudo journalctl -u "$unit" --since "-2 min" --no-pager | grep -q 'Listening for Jobs'; then
    info "$unit: Listening for Jobs"
  else
    warn "$unit has not reported 'Listening for Jobs' yet; check: journalctl -u $unit -f"
  fi
}

# ── 5. verify (read-only) ─────────────────────────────────────────────────────────────
phase_verify() {
  local ok=1 unit units
  check() { if eval "$2"; then info "ok    $1"; else info "FAIL  $1"; ok=0; fi; }
  units="$(runner_units)"
  unit="$(sudo cat "$RUNNER_DIR/.service" 2>/dev/null || true)"
  [[ -n "$unit" ]] || die "no runner service recorded in $RUNNER_DIR/.service"

  say "Checks"
  check "$RUNNER_USER has no sudo" \
    "sudo -l -U $RUNNER_USER 2>/dev/null | grep -q 'not allowed'"
  check "$RUNNER_USER cannot log in (shell is nologin, password locked)" \
    "[[ \$(getent passwd $RUNNER_USER | cut -d: -f7) == */nologin ]] && sudo passwd -S $RUNNER_USER | awk '{print \$2}' | grep -q '^L'"
  check "$RUNNER_USER owns $RUNNER_DIR" "[[ \$(stat -c %U $RUNNER_DIR) == $RUNNER_USER ]]"
  check "$RUNNER_DIR is not readable by other users" "[[ \$(stat -c %a $RUNNER_DIR) == 750 || \$(stat -c %a $RUNNER_DIR) == 700 ]]"
  check "docker group holds only $RUNNER_USER" \
    "[[ \$(getent group docker | cut -d: -f4) == $RUNNER_USER ]]"
  check "Docker is active and enabled" \
    "systemctl is-active --quiet docker && systemctl is-enabled --quiet docker"
  check "$RUNNER_USER can run a container" \
    "sudo -u $RUNNER_USER docker run --rm hello-world >/dev/null 2>&1"
  info "runner services on this host: ${units//$'\n'/ }"
  check "runner service is active and enabled" \
    "systemctl is-active --quiet '$unit' && systemctl is-enabled --quiet '$unit'"
  check "runner service runs as $RUNNER_USER" \
    "[[ \$(systemctl show -p User --value '$unit') == $RUNNER_USER ]]"
  check "no runner process runs as root" \
    "! pgrep -u root -f 'Runner.Listener' >/dev/null"
  check "runner is listening for jobs" \
    "sudo journalctl -u '$unit' --no-pager -n 200 | grep -q 'Listening for Jobs'"
  check "Docker log rotation configured" \
    "python3 -c 'import json; o=json.load(open(\"$DAEMON_JSON\")).get(\"log-opts\",{}); exit(0 if \"max-size\" in o else 1)'"

  say "Watching it"
  info "systemctl status '$unit'"
  info "journalctl -u '$unit' -f"
  info "docker system df"
  info "df -h / /opt"
  [[ $ok == 1 ]] || exit 1
}

case "${1:-}" in
  inspect) phase_inspect ;;
  docker)  phase_docker ;;
  user)    phase_user ;;
  chrome)  phase_chrome ;;
  runner)  phase_runner ;;
  verify)  phase_verify ;;
  *) sed -n '2,24p' "$0"; exit 2 ;;
esac
