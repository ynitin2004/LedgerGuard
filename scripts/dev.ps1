<#
.SYNOPSIS
  LedgerGuard AI task runner for Windows (mirrors the Makefile targets).
.EXAMPLE
  ./scripts/dev.ps1 up
  ./scripts/dev.ps1 test
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet('help', 'env', 'install', 'up', 'down', 'down-volumes', 'ps', 'logs', 'db-role',
                 'migrate', 'api', 'worker-janitor', 'api-client', 'train', 'train-v2', 'evaluate-models', 'train-challenger', 'register-model', 'seed', 'demo-setup', 'demo-merchant', 'simulate-outcomes', 'model-metrics',
                 'verify-decisions', 'ingest-corpus', 'eval-retrieval', 'eval-rag', 'eval-rag-matrix', 'rag-up', 'rag-bench', 'rag-cold-start', 'image', 'bench-up', 'workers-up', 'reconcile', 'replay-dlq', 'webhook-redeliver', 'activate-model', 'rollback-model', 'load', 'chaos', 'bench-check',
                 'test', 'test-linux', 'test-unit', 'lint', 'fmt',
                 'typecheck', 'check')]
    [string]$Target = 'help',
    # Used by api-client and seed: ./scripts/dev.ps1 seed -Name demo
    [string]$Name = 'demo',
    # Used by load: ./scripts/dev.ps1 load -ApiKey <key printed by seed>
    [string]$ApiKey = '',
    # Used by replay-dlq: ./scripts/dev.ps1 replay-dlq -EventId <id> (or all)
    [string]$EventId = '',
    # Used by webhook-redeliver: ./scripts/dev.ps1 webhook-redeliver -DeliveryId <id> (or all)
    [string]$DeliveryId = '',
    # Used by webhook-redeliver, activate-model, rollback-model: audit log actor operator:<name>
    [string]$Operator = 'cli',
    # Used by activate-model: ./scripts/dev.ps1 activate-model -Version v2 -Operator <name>
    [string]$Version = '',
    # Used by model-metrics: ./scripts/dev.ps1 model-metrics -ClientId <uuid printed by simulate-outcomes>
    [string]$ClientId = '',
    # Used by load: hot (200 RPS, 60 s), mixed (reads + writes), soak (100 RPS, 10 min)
    [ValidateSet('hot', 'mixed', 'soak')]
    [string]$Scenario = 'hot',
    # Used by bench-check: ./scripts/dev.ps1 bench-check -Runs load/benchmarks/<dir>/r1.txt,r2.txt,r3.txt
    [string[]]$Runs = @(),
    # Used by bench-check: baseline runs of the same session (ADR-054); omit for the M15 fixed file
    [string[]]$Base = @()
)

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Step {
    # Run a native command and stop on a non-zero exit code. The exit code is the only
    # failure signal: Windows PowerShell 5.1 would otherwise turn ordinary stderr output
    # (docker progress, alembic INFO logs) into terminating errors when output is redirected.
    param([string]$Exe, [string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "'$Exe $($Arguments -join ' ')' failed with exit code $LASTEXITCODE" }
}

function Initialize-Env {
    if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host 'Created .env from .env.example' }
}

switch ($Target) {
    'help' {
        Write-Host 'Targets: env install up down down-volumes ps logs db-role migrate api worker-janitor api-client train train-v2 evaluate-models train-challenger register-model seed simulate-outcomes model-metrics verify-decisions ingest-corpus eval-retrieval eval-rag eval-rag-matrix rag-up rag-bench rag-cold-start image bench-up workers-up reconcile replay-dlq webhook-redeliver activate-model rollback-model load chaos bench-check test test-linux test-unit lint fmt typecheck check'
    }
    'env' { Initialize-Env }
    'install' { Invoke-Step uv @('sync', '--frozen', '--directory', 'backend') }
    'up' { Initialize-Env; Invoke-Step docker @('compose', 'up', '-d', '--wait', '--wait-timeout', '180') }
    'down' { Invoke-Step docker @('compose', '--profile', 'bench', 'down') }
    'down-volumes' { Invoke-Step docker @('compose', '--profile', 'bench', 'down', '-v') }
    'ps' { Invoke-Step docker @('compose', 'ps') }
    'logs' { Invoke-Step docker @('compose', 'logs', '-f', '--tail', '100') }
    'db-role' { Initialize-Env; Invoke-Step docker @('compose', 'exec', '-T', 'postgres', 'sh', '/docker-entrypoint-initdb.d/10-app-role.sh') }
    'migrate' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'alembic', '-c', 'migrations/alembic.ini', 'upgrade', 'head') }
    'api' {
        Initialize-Env
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'uvicorn', '--factory', 'apps.api.main:create_app', '--reload', '--host', '127.0.0.1', '--port', '8000')
    }
    'worker-janitor' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'apps.worker', 'janitor') }
    'api-client' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/create_api_client.py', '--name', $Name) }
    'train' {
        # Train in the pinned Linux container (ADR-021); numpy was blocked on this PC until 2026-12-09.
        Invoke-Step docker @('build', '-q', '-t', 'ledgerguard-ml:local', 'infra/ml')
        Invoke-Step docker @('run', '--rm', '-v', "${PWD}:/repo", '-v', 'ledgerguard-uv-cache:/root/.cache/uv',
            '-w', '/repo/backend', 'ledgerguard-ml:local', 'uv', 'run', '--frozen', '--no-dev', '--group', 'ml', 'python', 'scripts/train_model.py')
    }
    'train-v2' {
        # M11: lr-v2 with the device features and the with/without comparison (ADR-047).
        Invoke-Step docker @('build', '-q', '-t', 'ledgerguard-ml:local', 'infra/ml')
        Invoke-Step docker @('run', '--rm', '-v', "${PWD}:/repo", '-v', 'ledgerguard-uv-cache:/root/.cache/uv',
            '-w', '/repo/backend', 'ledgerguard-ml:local', 'uv', 'run', '--frozen', '--no-dev', '--group', 'ml', 'python', 'scripts/train_model.py',
            '--model-version', 'v2', '--rules-version', '1.1')
    }
    'evaluate-models' {
        # M12: challengers, calibration, cohorts and the threshold search (ADR-048).
        Invoke-Step docker @('build', '-q', '-t', 'ledgerguard-ml:local', 'infra/ml')
        Invoke-Step docker @('run', '--rm', '-v', "${PWD}:/repo", '-v', 'ledgerguard-uv-cache:/root/.cache/uv',
            '-w', '/repo/backend', 'ledgerguard-ml:local', 'uv', 'run', '--frozen', '--no-dev', '--group', 'ml', 'python', 'scripts/evaluate_models.py')
    }
    'train-challenger' {
        # M12: LightGBM challenger exported as pure-Python trees for shadow scoring (ADR-048).
        Invoke-Step docker @('build', '-q', '-t', 'ledgerguard-ml:local', 'infra/ml')
        Invoke-Step docker @('run', '--rm', '-v', "${PWD}:/repo", '-v', 'ledgerguard-uv-cache:/root/.cache/uv',
            '-w', '/repo/backend', 'ledgerguard-ml:local', 'uv', 'run', '--frozen', '--no-dev', '--group', 'ml', 'python', 'scripts/train_challenger.py')
    }
    'register-model' {
        # lr-v1 stays registered so decisions made with it replay; lr-v2 is the active model (M11);
        # lgbm-v3 is the shadow challenger (M12): scored after each decision, never deciding.
        Initialize-Env
        Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/register_model.py', 'models/lr-v1.json')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/register_model.py', 'models/lr-v2.json', '--activate')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/register_model.py', 'models/lgbm-v3.json', '--shadow')
    }
    'seed' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/seed_history.py', '--name', $Name) }
    'demo-setup' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/demo_merchant.py', 'setup') }
    'demo-merchant' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/demo_merchant.py', 'run') }
    'simulate-outcomes' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/simulate_outcomes.py', 'history', '--name', $Name, '--truth', "evals/results/$Name-history-labels.jsonl") }
    'model-metrics' {
        if (-not $ClientId) { throw 'Pass -ClientId <uuid printed by ./scripts/dev.ps1 simulate-outcomes>' }
        Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/model_metrics.py', '--client-id', $ClientId)
    }
    'verify-decisions' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/verify_decisions.py') }
    'ingest-corpus' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/ingest_corpus.py') }
    'eval-retrieval' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/eval_retrieval.py') }
    'eval-rag' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/eval_rag.py', '--config', 'recursive/hybrid_rerank', '--repeat', '1', '--gate', 'evals/baseline.json') }
    'eval-rag-matrix' { Initialize-Env; Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/eval_rag.py', '--out', 'evals/results/m8-matrix.json') }
    'rag-up' { Initialize-Env; Invoke-Step docker @('compose', '--profile', 'rag', 'build', 'rag-bench'); Invoke-Step docker @('compose', '--profile', 'rag', 'up', '-d', '--wait', 'rag') }
    'rag-bench' { Initialize-Env; Invoke-Step docker @('compose', '--profile', 'rag', 'run', '--rm', 'rag-bench', '/opt/venv/bin/python', 'scripts/bench_rag_service.py', '--url', 'http://rag:8000', '--repeat', '10', '--out', 'evals/results/m81-service-v1-linux.json') }
    'rag-cold-start' { Initialize-Env; Invoke-Step bash @('scripts/rag_cold_start.sh', '3') }
    'image' { Invoke-Step docker @('build', '-f', 'infra/api/Dockerfile', '-t', 'ledgerguard-app:local', '.') }
    'bench-up' {
        Initialize-Env
        Invoke-Step docker @('build', '-f', 'infra/api/Dockerfile', '-t', 'ledgerguard-app:local', '.')
        Invoke-Step docker @('compose', '--profile', 'bench', 'up', '-d', '--no-build', '--wait', 'api', 'outbox-publisher', 'feature-updater', 'shadow-scorer')
    }
    'workers-up' {
        Initialize-Env
        Invoke-Step docker @('build', '-f', 'infra/api/Dockerfile', '-t', 'ledgerguard-app:local', '.')
        Invoke-Step docker @('compose', '--profile', 'workers', 'up', '-d', '--no-build', 'outbox-publisher', 'feature-updater', 'shadow-scorer')
    }
    'reconcile' {
        Invoke-Step docker @('compose', '--profile', 'workers', 'run', '--rm', '--no-deps', 'feature-updater',
            '/opt/venv/bin/python', '-m', 'apps.worker', 'reconcile', '--strict')
    }
    'replay-dlq' {
        if (-not $EventId) { throw 'Pass -EventId <id> or -EventId all' }
        $dlqTarget = if ($EventId -eq 'all') { @('--all') } else { @('--event-id', $EventId) }
        Invoke-Step docker (@('compose', '--profile', 'workers', 'run', '--rm', '--no-deps', 'feature-updater',
            '/opt/venv/bin/python', '-m', 'apps.worker', 'replay-dlq') + $dlqTarget)
    }
    'webhook-redeliver' {
        Initialize-Env
        if (-not $DeliveryId) { throw 'Pass -DeliveryId <id> or -DeliveryId all' }
        $hookTarget = if ($DeliveryId -eq 'all') { @('--all') } else { @('--delivery-id', $DeliveryId) }
        Invoke-Step uv (@('run', '--directory', 'backend', 'python', '-m', 'apps.worker', 'webhook-redeliver', '--operator', $Operator) + $hookTarget)
    }
    'activate-model' {
        # M12: every API process switches within LG_MODEL_REFRESH_S (default 5 s); audited.
        Initialize-Env
        if (-not $Version) { throw 'Pass -Version <vN>' }
        Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/activate_model.py', '--version', $Version, '--operator', $Operator)
    }
    'rollback-model' {
        # M12: reactivate the previously active model version; audited.
        Initialize-Env
        Invoke-Step uv @('run', '--directory', 'backend', 'python', 'scripts/activate_model.py', '--rollback', '--operator', $Operator)
    }
    'load' {
        if (-not $ApiKey) { throw 'Pass -ApiKey <key printed by ./scripts/dev.ps1 seed>' }
        $env:LOAD_API_KEY = $ApiKey
        $script = '/load/transactions.js'
        if ($Scenario -eq 'soak') {
            if (-not $env:LOAD_RATE) { $env:LOAD_RATE = '100' }
            if (-not $env:LOAD_DURATION) { $env:LOAD_DURATION = '10m' }
        }
        if ($Scenario -eq 'mixed') {
            $script = '/load/mixed.js'
            $env:LOAD_ANALYST_TOKEN = (& uv run --directory backend python scripts/mint_dev_jwt.py --role analyst --api-key $ApiKey | Select-Object -Last 1).Trim()
        }
        Invoke-Step docker @('compose', '--profile', 'bench', 'run', '--rm', '--no-deps', 'k6', 'run',
            '--summary-export', "/load/results/$Scenario-latest.json", $script)
    }
    'chaos' {
        # FAILURE_MATRIX drill under load (M6): needs bench-up first. Exit 0 only if reconciled.
        if (-not $ApiKey) { throw 'Pass -ApiKey <key printed by ./scripts/dev.ps1 seed>' }
        Invoke-Step python @('scripts/chaos.py', '--api-key', $ApiKey)
    }
    'bench-check' {
        # ADR-054: -Base and -Runs are >= 3 k6 runs each from the SAME session, interleaved.
        # Without -Base: the M15 fixed file (a record only). Exit 0 = PASS, 1 = regression.
        if ($Runs.Count -lt 3) { throw 'Pass -Runs <three or more k6 summaries>' }
        if ($Base.Count -gt 0) {
            Invoke-Step python (@('scripts/bench_regression.py', 'compare', '--baseline') + $Base + @('--candidate') + $Runs)
        } else {
            Invoke-Step python (@('scripts/bench_regression.py', 'check') + $Runs)
        }
    }
    'test' { Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'pytest') }
    'test-linux' {
        # The whole suite in the pinned Linux image (ADR-033); Kafka and numpy were blocked on this PC until 2026-12-09.
        Invoke-Step docker @('build', '-q', '-t', 'ledgerguard-ml:local', 'infra/ml')
        Invoke-Step docker @('run', '--rm', '-v', "${PWD}:/repo", '-v', 'ledgerguard-uv-cache:/root/.cache/uv',
            '-v', '/var/run/docker.sock:/var/run/docker.sock', '-e', 'TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal',
            '-e', 'TESTCONTAINERS_RYUK_DISABLED=true', '-w', '/repo/backend', 'ledgerguard-ml:local', 'uv', 'run', '--frozen', 'python', '-m', 'pytest', '-p', 'no:cacheprovider')
    }
    'test-unit' { Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'pytest', '-m', 'not integration') }
    'lint' {
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'check', '.')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'format', '--check', '.')
    }
    'fmt' {
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'check', '--fix', '.')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'format', '.')
    }
    'typecheck' { Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'mypy') }
    'check' {
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'check', '.')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'ruff', 'format', '--check', '.')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'mypy')
        Invoke-Step uv @('run', '--directory', 'backend', 'python', '-m', 'pytest')
    }
}
