<#
.SYNOPSIS
    Starts the local development stack and verifies it actually came up.

.DESCRIPTION
    Mirrors the `up` / `migrate` / `dev` / `dev-frontend` targets in the root Makefile and
    step 1-6 of specs/001-project-foundation/quickstart.md, with one difference that is the
    whole point of the script: every stage is *checked*, not announced.

    PROJECT-LOG.md records the same lesson twice — a green `pytest` mistaken for a green
    pipeline, and a warning nobody owned staying a warning. A launcher that prints
    "starting..." and exits 0 is that mistake in script form: the developer reads success,
    opens the browser, and debugs the app instead of the launcher. So each stage here has a
    verdict, and a stage that cannot prove it worked fails the run.

    What is verified, in the order it catches things:
      1. required commands, and the `.env` the settings model refuses to start without
      2. no stranger is already holding the ports (see PORT IDENTITY below)
      3. postgres and redis report *healthy* — via the healthchecks docker-compose.yml
         already defines, not a hand-rolled probe
      4. the migration history applies
      5. the API answers /health with our payload and /ready with 200
      6. vite serves, and /health *through the vite proxy* reaches the API

    Step 6 is not redundant with step 5. It is the only step that exercises the path the
    browser actually uses, and it is the one that catches the hazard documented in
    frontend/vite.config.ts:23 — that a foreign process on IPv6 :8000 answers the proxy in
    uvicorn's place, so the UI fails against a stranger's 404 rather than against our API.

    PORT IDENTITY
    A free port is not the requirement; *our* service answering is. A published container
    port from an unrelated project binds `[::]` in dual-stack mode and answers 127.0.0.1
    too, which looks exactly like a working backend until the first API call. Both checks
    below therefore confirm the response body, never merely that something replied.

.PARAMETER SkipMigrations
    Skip `alembic upgrade head`. Migrations are a deliberate, separate step and never run at
    startup (quickstart.md R9, FR-033); this only skips re-applying an already-current history.

.PARAMETER NoFrontend
    Start and verify the API only.

.PARAMETER BackendPort
    Port for uvicorn. Note that frontend/vite.config.ts hard-codes its proxy target to
    127.0.0.1:8000, so a non-default port here serves the API but leaves the UI proxying to
    nothing — the script says so rather than letting it look fine.

.EXAMPLE
    ./scripts/dev.ps1
.EXAMPLE
    ./scripts/dev.ps1 -SkipMigrations -NoFrontend
#>
param(
    [switch]$SkipMigrations,
    [switch]$NoFrontend,
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [int]$ReadyTimeoutSeconds = 120
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot "backend"
$frontendRoot = Join-Path $repoRoot "frontend"

# The proxy target baked into frontend/vite.config.ts. Kept as a constant so the mismatch
# warning below cannot drift away from the value it is warning about.
$viteProxyBackendPort = 8000

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

function Write-Stage([string]$Message) { Write-Host "`n=> $Message" -ForegroundColor Cyan }
function Write-Pass([string]$Message) { Write-Host "   [ok]   $Message" -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host "   [warn] $Message" -ForegroundColor Yellow }
function Write-Fail([string]$Message) { Write-Host "   [FAIL] $Message" -ForegroundColor Red }

function Invoke-Native {
    <#
        Runs a native command and returns its exit code and combined output *without*
        throwing.

        This exists because of a Windows PowerShell 5.1 behaviour that silently broke the
        previous version of this script: with $ErrorActionPreference = "Stop", stderr from a
        native command is wrapped in an ErrorRecord and becomes a *terminating* error. The
        old readiness loop probed with `docker compose exec ... 2>$null` inside a 30-attempt
        retry, so the very first probe — the expected "service not running" one, the case the
        loop was written for — threw and killed the run instead of retrying.
    #>
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory
    )

    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    if ($WorkingDirectory) { Push-Location -LiteralPath $WorkingDirectory }
    try {
        $output = & $FilePath @Arguments 2>&1 | ForEach-Object { $_.ToString() }
        return [pscustomobject]@{
            ExitCode = $LASTEXITCODE
            Output   = ($output -join [Environment]::NewLine)
        }
    }
    finally {
        if ($WorkingDirectory) { Pop-Location }
        $ErrorActionPreference = $previous
    }
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory
    )
    $result = Invoke-Native -FilePath $FilePath -Arguments $Arguments -WorkingDirectory $WorkingDirectory
    if ($result.ExitCode -ne 0) {
        if ($result.Output) { Write-Host $result.Output }
        throw "$FilePath $($Arguments -join ' ') failed with exit code $($result.ExitCode)"
    }
    return $result.Output
}

function Assert-Command([string]$Name, [string]$Hint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        $suffix = ""
        if ($Hint) { $suffix = " — $Hint" }
        throw "Required command not found on PATH: $Name$suffix"
    }
}

function Get-PortHolders([int]$Port) {
    # Reports every listener on the port, including the IPv6 wildcard `::`, which accepts
    # IPv4 connections in dual-stack mode and is how a foreign container ends up answering
    # 127.0.0.1 without ever appearing as an IPv4 listener.
    $connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $connections) { return @() }

    $holders = @()
    foreach ($connection in $connections) {
        $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
        # A listener whose owning process has exited is a socket still draining, not a holder.
        # Reporting it would refuse to start over a port that is in fact free — which happens
        # routinely, because restarting the stack means killing the previous server first.
        if (-not $process) { continue }
        $holders += "$($connection.LocalAddress):$($connection.LocalPort) <- $($process.ProcessName) (pid $($connection.OwningProcess))"
    }
    return @($holders | Select-Object -Unique)
}

function Invoke-Probe([string]$Uri, [int]$TimeoutSec = 5) {
    # Invoke-WebRequest throws on any non-2xx, and a 503 from /ready is an expected reading
    # here rather than an error, so the status code is recovered from the exception.
    try {
        $response = Invoke-WebRequest -Uri $Uri -TimeoutSec $TimeoutSec -UseBasicParsing
        return [pscustomobject]@{ Reached = $true; StatusCode = [int]$response.StatusCode; Body = $response.Content }
    }
    catch [System.Net.WebException] {
        $webResponse = $_.Exception.Response
        if ($webResponse) {
            $status = [int]$webResponse.StatusCode
            $body = ""
            try {
                $reader = New-Object System.IO.StreamReader($webResponse.GetResponseStream())
                $body = $reader.ReadToEnd()
                $reader.Close()
            }
            catch { $body = "" }
            return [pscustomobject]@{ Reached = $true; StatusCode = $status; Body = $body }
        }
        return [pscustomobject]@{ Reached = $false; StatusCode = 0; Body = $_.Exception.Message }
    }
    catch {
        return [pscustomobject]@{ Reached = $false; StatusCode = 0; Body = $_.Exception.Message }
    }
}

function Invoke-LoopbackProbe {
    <#
        Probes a loopback port over IPv4 *and* IPv6, returning the first family that answers.

        Vite binds whatever `localhost` resolves to, and on Windows that is `::1` first — so it
        listens on `::1:5173` and on no IPv4 address at all. A probe hard-coded to 127.0.0.1
        therefore reports "not listening" against a dev server that is running perfectly and that
        the browser reaches without trouble. This cost a 120-second timeout before it was
        understood, which is the same IPv4/IPv6 loopback split that frontend/vite.config.ts warns
        about from the other direction.

        The API is deliberately *not* checked this way: it is probed on 127.0.0.1 specifically,
        because that is the literal address the vite proxy targets. This function answers the
        different question of whether a browser can reach the page at all.
    #>
    param(
        [Parameter(Mandatory)][int]$Port,
        [string]$Path = "/",
        [int]$TimeoutSec = 5
    )

    foreach ($address in @("127.0.0.1", "[::1]")) {
        $probe = Invoke-Probe -Uri "http://${address}:${Port}${Path}" -TimeoutSec $TimeoutSec
        if ($probe.Reached) { return $probe }
    }
    return [pscustomobject]@{ Reached = $false; StatusCode = 0; Body = "no loopback address answered on :$Port" }
}

function Wait-For {
    <#
        Polls $Condition until it returns $true or the timeout expires. $Process, when
        supplied, short-circuits the wait if the child has already exited — a dev server that
        died on boot should be reported immediately, not after the full timeout.
    #>
    param(
        [Parameter(Mandatory)][string]$Description,
        [Parameter(Mandatory)][scriptblock]$Condition,
        [int]$TimeoutSeconds = 60,
        [int]$IntervalSeconds = 2,
        [System.Diagnostics.Process]$Process
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastDetail = "no response yet"
    while ((Get-Date) -lt $deadline) {
        if ($Process -and $Process.HasExited) {
            throw "$Description — the process exited with code $($Process.ExitCode) before becoming ready. Check its window for the error."
        }
        $detail = & $Condition
        if ($detail -eq $true) { return }
        if ($detail) { $lastDetail = [string]$detail }
        Start-Sleep -Seconds $IntervalSeconds
    }
    throw "$Description — timed out after ${TimeoutSeconds}s. Last observation: $lastDetail"
}

function Get-ComposeHealth([string]$Service) {
    # Uses the healthchecks docker-compose.yml already declares for postgres and redis,
    # rather than a second, differently-worded probe that could disagree with them.
    $idResult = Invoke-Native -FilePath "docker" -Arguments @("compose", "ps", "-q", $Service) -WorkingDirectory $repoRoot
    if ($idResult.ExitCode -ne 0) { return "compose-error" }

    $containerId = ($idResult.Output -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 1)
    if (-not $containerId) { return "not-created" }

    $healthResult = Invoke-Native -FilePath "docker" -Arguments @(
        "inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}", $containerId.Trim()
    )
    if ($healthResult.ExitCode -ne 0) { return "inspect-error" }
    return $healthResult.Output.Trim()
}

function Start-DevServer([string]$Command, [string]$WorkingDirectory) {
    $escaped = $WorkingDirectory.Replace("'", "''")
    return Start-Process -FilePath (Get-Command "powershell.exe").Source `
        -WorkingDirectory $WorkingDirectory `
        -ArgumentList @("-NoProfile", "-NoExit", "-Command", "Set-Location -LiteralPath '$escaped'; $Command") `
        -PassThru
}

# ─────────────────────────────────────────────────────────────────────────────
# 1. Preflight
# ─────────────────────────────────────────────────────────────────────────────

Write-Stage "Preflight"

Assert-Command "docker" "install Docker Desktop"
Assert-Command "uv" "https://docs.astral.sh/uv/getting-started/installation/"
if (-not $NoFrontend) { Assert-Command "npm" "install Node.js" }
Write-Pass "docker, uv$(if (-not $NoFrontend) { ', npm' }) present"

# src/core/config.py declares database_url, auth_database_url, migration_database_url and
# secret_key with no defaults, so a missing .env is not a degraded start — it is a pydantic
# validation error in a window that closes. Caught here, where the message can be useful.
$rootEnv = Join-Path $repoRoot ".env"
$backendEnv = Join-Path $backendRoot ".env"
if (-not (Test-Path -LiteralPath $rootEnv) -and -not (Test-Path -LiteralPath $backendEnv)) {
    throw "No .env found at $rootEnv or $backendEnv. Run: cp .env.example .env (quickstart.md step 1)"
}
Write-Pass ".env present"

if (-not (Test-Path -LiteralPath (Join-Path $backendRoot ".venv"))) {
    Write-Warn "backend/.venv missing — running 'uv sync' (quickstart.md step 3)"
    Invoke-Checked -FilePath "uv" -Arguments @("sync") -WorkingDirectory $backendRoot | Out-Null
    Write-Pass "backend dependencies installed"
}

if (-not $NoFrontend -and -not (Test-Path -LiteralPath (Join-Path $frontendRoot "node_modules"))) {
    Write-Warn "frontend/node_modules missing — running 'npm install' (quickstart.md step 6)"
    Invoke-Checked -FilePath "npm" -Arguments @("install") -WorkingDirectory $frontendRoot | Out-Null
    Write-Pass "frontend dependencies installed"
}

if ($BackendPort -ne $viteProxyBackendPort -and -not $NoFrontend) {
    Write-Warn "backend on :$BackendPort but frontend/vite.config.ts proxies to :$viteProxyBackendPort — the UI will not reach the API"
}

# A port already answering is the failure this script exists to make visible. If something
# holds the backend port, only *our* API may keep it; anything else is named and refused,
# because the alternative is a launcher that reports success while the UI talks to a stranger.
# @(...) because PowerShell unrolls an empty array returned from a function into $null, and
# under Set-StrictMode reading .Count off $null is an error rather than a zero.
$backendHolders = @(Get-PortHolders -Port $BackendPort)
if ($backendHolders.Count -gt 0) {
    $identity = Invoke-Probe -Uri "http://127.0.0.1:$BackendPort/health"
    if ($identity.Reached -and $identity.StatusCode -eq 200 -and $identity.Body -match '"status"\s*:\s*"ok"') {
        Write-Pass "port $BackendPort already serving this API — reusing it"
        $backendAlreadyRunning = $true
    }
    else {
        Write-Fail "port $BackendPort is held by a process that is not this API:"
        foreach ($holder in $backendHolders) { Write-Host "          $holder" }
        $probeSummary = $identity.Body
        if ($identity.Reached) { $probeSummary = "HTTP $($identity.StatusCode)" }
        Write-Host "          probe http://127.0.0.1:$BackendPort/health -> $probeSummary"
        Write-Host ""
        Write-Host "          A published container port binds [::] in dual-stack mode and answers 127.0.0.1," -ForegroundColor DarkGray
        Write-Host "          so this would look like a working backend until the first API call." -ForegroundColor DarkGray
        Write-Host "          Free it (docker ps  ->  docker stop <name>) or pass -BackendPort <n>." -ForegroundColor DarkGray
        throw "Backend port $BackendPort is occupied by another service."
    }
}
else {
    $backendAlreadyRunning = $false
    Write-Pass "port $BackendPort free"
}

$frontendAlreadyRunning = $false
if (-not $NoFrontend) {
    $frontendHolders = @(Get-PortHolders -Port $FrontendPort)
    if ($frontendHolders.Count -gt 0) {
        Write-Warn "port $FrontendPort already has a listener — assuming a running vite:"
        foreach ($holder in $frontendHolders) { Write-Host "          $holder" }
        $frontendAlreadyRunning = $true
    }
    else {
        Write-Pass "port $FrontendPort free"
    }
}

# ─────────────────────────────────────────────────────────────────────────────
# 2. Infrastructure
# ─────────────────────────────────────────────────────────────────────────────

Write-Stage "Starting PostgreSQL, Redis and Mailpit"
Invoke-Checked -FilePath "docker" -Arguments @("compose", "up", "-d") -WorkingDirectory $repoRoot | Out-Null

foreach ($service in @("postgres", "redis")) {
    Wait-For -Description "$service did not become healthy" -TimeoutSeconds 90 -Condition {
        $status = Get-ComposeHealth -Service $service
        if ($status -eq "healthy") { return $true }
        # An image without a healthcheck cannot be waited on; the dependency probes in
        # /ready are the backstop, so this is reported rather than treated as failure.
        if ($status -eq "no-healthcheck") { return $true }
        return "$service is '$status'"
    }
    Write-Pass "$service healthy"
}

# ─────────────────────────────────────────────────────────────────────────────
# 3. Schema
# ─────────────────────────────────────────────────────────────────────────────

if ($SkipMigrations) {
    Write-Stage "Migrations skipped (-SkipMigrations)"
    Write-Warn "the API refuses to serve if the schema revision does not match the code"
}
else {
    Write-Stage "Applying migrations"
    Invoke-Checked -FilePath "uv" -Arguments @("run", "alembic", "upgrade", "head") -WorkingDirectory $backendRoot | Out-Null
    $revision = Invoke-Checked -FilePath "uv" -Arguments @("run", "alembic", "current") -WorkingDirectory $backendRoot
    $revisionLine = ($revision -split "`n" | Where-Object { $_ -match '\(head\)|^[0-9a-f]{6,}' } | Select-Object -First 1)
    if (-not $revisionLine) { $revisionLine = "applied" }
    Write-Pass "schema at $($revisionLine.Trim())"
}

# ─────────────────────────────────────────────────────────────────────────────
# 4. API — started, then proven
# ─────────────────────────────────────────────────────────────────────────────

$backendProcess = $null
if ($backendAlreadyRunning) {
    Write-Stage "API already running on :$BackendPort"
}
else {
    Write-Stage "Starting the API on :$BackendPort"
    $backendProcess = Start-DevServer -Command "uv run uvicorn src.main:app --reload --port $BackendPort" -WorkingDirectory $backendRoot
}

# /health proves the process is ours: a foreign listener answers this path with its own 404
# or its own payload, and neither matches. Identity first, readiness second.
Wait-For -Description "the API never answered /health with this service's payload" `
    -TimeoutSeconds $ReadyTimeoutSeconds -Process $backendProcess -Condition {
    $probe = Invoke-Probe -Uri "http://127.0.0.1:$BackendPort/health"
    if (-not $probe.Reached) { return "not listening yet" }
    if ($probe.StatusCode -ne 200) { return "HTTP $($probe.StatusCode)" }
    if ($probe.Body -notmatch '"status"\s*:\s*"ok"') { return "a different service answered: $($probe.Body)" }
    return $true
}
Write-Pass "/health -> 200, and the payload is this service's"

# /ready is the dependency verdict: 503 until PostgreSQL and Redis are genuinely reachable
# from inside the app, which is a stronger statement than the container healthchecks make.
Wait-For -Description "the API never reported ready" `
    -TimeoutSeconds $ReadyTimeoutSeconds -Process $backendProcess -Condition {
    $probe = Invoke-Probe -Uri "http://127.0.0.1:$BackendPort/ready"
    if (-not $probe.Reached) { return "not listening yet" }
    if ($probe.StatusCode -eq 200) { return $true }
    return "HTTP $($probe.StatusCode): $($probe.Body)"
}
Write-Pass "/ready -> 200, dependencies reachable"

# ─────────────────────────────────────────────────────────────────────────────
# 5. UI — served, and actually wired to the API
# ─────────────────────────────────────────────────────────────────────────────

if (-not $NoFrontend) {
    $frontendProcess = $null
    if ($frontendAlreadyRunning) {
        Write-Stage "UI already running on :$FrontendPort"
    }
    else {
        Write-Stage "Starting the UI on :$FrontendPort"
        $frontendProcess = Start-DevServer -Command "npm run dev" -WorkingDirectory $frontendRoot
    }

    Wait-For -Description "vite never served the app shell" `
        -TimeoutSeconds $ReadyTimeoutSeconds -Process $frontendProcess -Condition {
        $probe = Invoke-LoopbackProbe -Port $FrontendPort -Path "/"
        if (-not $probe.Reached) { return "not listening yet" }
        if ($probe.StatusCode -ne 200) { return "HTTP $($probe.StatusCode)" }
        if ($probe.Body -notmatch '<div id="root"') { return "served something that is not the app shell" }
        return $true
    }
    Write-Pass "UI serving the app shell"

    # The end-to-end check. Everything above can pass while the browser still fails, because
    # the browser reaches the API through this proxy and nothing else has used it yet.
    if ($BackendPort -eq $viteProxyBackendPort) {
        Wait-For -Description "the vite proxy never reached the API" -TimeoutSeconds 30 -Condition {
            $probe = Invoke-LoopbackProbe -Port $FrontendPort -Path "/health"
            if (-not $probe.Reached) { return "proxy not answering" }
            if ($probe.StatusCode -ne 200) { return "HTTP $($probe.StatusCode)" }
            if ($probe.Body -notmatch '"status"\s*:\s*"ok"') { return "the proxy reached something else: $($probe.Body)" }
            return $true
        }
        Write-Pass "UI -> API proxy verified (/health through :$FrontendPort)"
    }
    else {
        Write-Warn "proxy check skipped — vite proxies :$viteProxyBackendPort, API is on :$BackendPort"
    }
}

# ─────────────────────────────────────────────────────────────────────────────
# 6. Verdict
# ─────────────────────────────────────────────────────────────────────────────

Write-Host ""
Write-Host "Development environment verified:" -ForegroundColor Green
if (-not $NoFrontend) { Write-Host "  Frontend  http://localhost:$FrontendPort" }
Write-Host "  Backend   http://localhost:$BackendPort"
Write-Host "  Mail      http://localhost:8025"
Write-Host ""
Write-Host "Stop the servers by closing their windows; stop infrastructure with: docker compose down" -ForegroundColor DarkGray
