$ErrorActionPreference = 'Stop'
$privateDirectory = Join-Path $PSScriptRoot 'private'
New-Item -ItemType Directory -Path $privateDirectory -Force | Out-Null
$cloudflaredExecutable = (Get-Command cloudflared.exe -ErrorAction Stop).Source
$tunnelArguments = @('tunnel', '--protocol', 'http2', '--url', 'http://127.0.0.1:8876', '--no-autoupdate')
if ($env:IALP_CLOUDFLARE_TUNNEL_TOKEN) {
    # Token is read by cloudflared from its environment, never from process arguments.
    $env:TUNNEL_TOKEN = $env:IALP_CLOUDFLARE_TUNNEL_TOKEN
    $tunnelArguments = @('tunnel', '--protocol', 'http2', '--no-autoupdate', 'run')
}
$tunnelProcess = Start-Process -FilePath $cloudflaredExecutable -ArgumentList $tunnelArguments -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $privateDirectory 'tunnel.out.log') -RedirectStandardError (Join-Path $privateDirectory 'tunnel.err.log')
$tunnelProcess.Id | ConvertTo-Json | Out-File (Join-Path $privateDirectory 'tunnel.pid.json') -Encoding utf8
Write-Host ('HTTPS tunnel started. PID: ' + $tunnelProcess.Id)
Write-Host 'For a temporary tunnel, find the trycloudflare.com URL in deployment/private/tunnel.err.log.'
