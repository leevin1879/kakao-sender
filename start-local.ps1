param([string]$Server = 'http://127.0.0.1:13005')

# All authenticated API calls must use the same server and token profile.
$taskBase = $Server.TrimEnd('/')
$taskVariables = @{
    KAKAO_SENDER_SERVER_URL = $taskBase
    KAKAO_SENDER_HEARTBEAT_URL = "$taskBase/api/kakao-sender/heartbeat"
    KAKAO_SENDER_MIC_URL = "$taskBase/api/kakao-sender/mic"
}
$taskPrevious = @{}
$taskLogs = Join-Path $env:TEMP ('kakao-mic-local-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $taskLogs | Out-Null
try {
    foreach ($taskKey in $taskVariables.Keys) {
        $taskPrevious[$taskKey] = [Environment]::GetEnvironmentVariable($taskKey, 'Process')
        [Environment]::SetEnvironmentVariable($taskKey, $taskVariables[$taskKey], 'Process')
    }
    $taskProcess = Start-Process -FilePath (Join-Path $PSScriptRoot '.venv313\Scripts\python.exe') `
        -ArgumentList '-u', 'kakao_sender.py' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $taskLogs 'stdout.log') `
        -RedirectStandardError (Join-Path $taskLogs 'stderr.log') -PassThru
    Write-Output "Kakao Sender local PID: $($taskProcess.Id)"
    Write-Output "Login/API server: $taskBase (separate local login profile)"
    Write-Output "Logs: $taskLogs"
} finally {
    foreach ($taskKey in $taskVariables.Keys) {
        [Environment]::SetEnvironmentVariable($taskKey, $taskPrevious[$taskKey], 'Process')
    }
}
