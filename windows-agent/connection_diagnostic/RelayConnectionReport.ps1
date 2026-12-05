# Connection diagnostics for the desktop. The public install helper remains unchanged.

function Invoke-FiDiagnosticRead($Installation, [string]$Path) {
    if ($Path -cnotin @('/health', '/v1/stats')) { throw 'DIAGNOSTIC_ROUTE_NOT_ALLOWED' }
    $args = @{
        Method='GET'
        Uri=('http://127.0.0.1:' + $Installation.Config.port + $Path)
        TimeoutSec=3
        MaximumRedirection=0
        NoProxy=$true
    }
    if ($Path -ceq '/v1/stats') {
        $args.Headers = @{'X-Relay-Token'=(Get-FiToken $Installation.Root)}
    }
    return Invoke-RestMethod @args
}

function Get-FiHeartbeatTime($Executor) {
    if ($null -eq $Executor -or -not $Executor.PSObject.Properties['lastSeenAt'] -or $null -eq $Executor.lastSeenAt) {
        return $null
    }
    try { return [DateTimeOffset]$Executor.lastSeenAt } catch { return $null }
}

function Get-FiFreshExecutors($Stats, [DateTimeOffset]$RelayStartedAt) {
    $now = [DateTimeOffset]::UtcNow
    $Stats.executors | Where-Object {
        $seen = Get-FiHeartbeatTime $_
        $null -ne $seen -and
            $seen -ge $RelayStartedAt -and $seen -ge $now.AddSeconds(-120) -and $seen -le $now.AddSeconds(2)
    }
}

function Get-FiRelayDiagnostic($Installation) {
    $version = Read-FiJson (Join-Path $Installation.Root 'VERSION.json')
    # This package's Bridge validates this port before making any HTTP request.
    $bridgePort = 18731
    $result = [ordered]@{
        schema='ones.connection-diagnostic/v1'
        sourceHead=$Installation.Manifest.sourceHead
        packageVersion=$version.packageVersion
        bridgeVersionExpected=$version.bridgeVersion
        bridgeVersionObserved=$null
        extensionEnabled='UNKNOWN'
        siteAuthorization='UNKNOWN'
        readOnlyPairing='NOT_SUPPORTED_BY_BUNDLE'
        readOnlyPairingBlocker='BLOCKED_NO_TRUSTED_ISSUER'
        bridgePort=$bridgePort
        relayAddress=('http://127.0.0.1:' + $Installation.Config.port)
        relayConfiguredPort=[int]$Installation.Config.port
        relayVersionExpected=$version.relayVersion
        relayVersionObserved=$null
        relayPortAgreement=if ($bridgePort -eq $Installation.Config.port) { 'MATCH' } else { 'RELAY_PORT_MISMATCH' }
        relayStatus='NOT_RUNNING'
        executorStatus='NOT_OBSERVED'
        freshExecutorCount=$null
        previousProcessHeartbeatCount=$null
        writerAvailability=$version.operatorRelease
    }
    try { $owned = Get-FiOwnedProcess $Installation } catch {
        $result.relayStatus = 'PROCESS_OWNERSHIP_NOT_VERIFIED'
        return [pscustomobject]$result
    }
    if (-not $owned) { return [pscustomobject]$result }
    try { $health = Invoke-FiDiagnosticRead $Installation '/health' } catch {
        $result.relayStatus = 'HEALTH_UNAVAILABLE'
        return [pscustomobject]$result
    }
    if ($null -ne $health -and $health.PSObject.Properties['version'] -and $health.version -is [string] -and
        $health.version -cmatch '^\d{1,4}\.\d{1,4}\.\d{1,4}$') { $result.relayVersionObserved = $health.version }
    $required = @('ok','service','bind','pid')
    if ($null -eq $health -or @($required | Where-Object { -not $health.PSObject.Properties[$_] }).Count -gt 0 -or
        $health.ok -cne $true -or $health.service -cne 'ones-local-relay' -or
        $health.bind -cne ('127.0.0.1:' + $Installation.Config.port) -or $health.pid -ne $owned.Id) {
        $result.relayStatus = 'RELAY_IDENTITY_MISMATCH'
        return [pscustomobject]$result
    }
    if ($result.relayVersionObserved -cne $version.relayVersion) {
        $result.relayStatus = 'RELAY_VERSION_MISMATCH'
        return [pscustomobject]$result
    }
    try { $stats = Invoke-FiDiagnosticRead $Installation '/v1/stats' } catch {
        $result.relayStatus = 'AUTHENTICATED_STATUS_UNAVAILABLE'
        return [pscustomobject]$result
    }
    if ($null -eq $stats -or @(@('ok','version','executors') | Where-Object { -not $stats.PSObject.Properties[$_] }).Count -gt 0 -or
        $stats.ok -cne $true -or $stats.version -cne $version.relayVersion) {
        $result.relayStatus = 'AUTHENTICATED_STATUS_INVALID'
        return [pscustomobject]$result
    }
    $result.relayStatus = 'HEALTHY'
    $relayStartedAt = [DateTimeOffset]$owned.StartTime.ToUniversalTime()
    $fresh = @(Get-FiFreshExecutors $stats $relayStartedAt)
    $result.previousProcessHeartbeatCount = @($stats.executors | Where-Object {
        $seen = Get-FiHeartbeatTime $_
        $null -ne $seen -and $seen -lt $relayStartedAt
    }).Count
    $result.freshExecutorCount = $fresh.Count
    $result.executorStatus = if ($fresh.Count -eq 0) { 'NO_CURRENT_HEARTBEAT' } else { 'FRESH_EXECUTOR_NOT_UNIQUE' }
    if ($fresh.Count -eq 1) {
        $executor = $fresh[0]
        if ($executor.extensionVersion -is [string] -and $executor.extensionVersion -cmatch '^\d{1,4}\.\d{1,4}\.\d{1,4}$') {
            $result.bridgeVersionObserved = $executor.extensionVersion
        }
        try {
            [void](Assert-FiReadOnlyExecutor ([pscustomobject]@{executors=$fresh}))
            # Only the matching current executor, not a Chrome UI toggle, was observed.
            $result.executorStatus = 'CURRENT_READ_ONLY_HEARTBEAT'
        } catch { $result.executorStatus = 'CURRENT_EXECUTOR_INCOMPATIBLE' }
    }
    return [pscustomobject]$result
}
