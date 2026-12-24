# R3 interactive adapter. Profile values are data and never dot-sourced.
function Get-R3Profile {
    param([string]$Name, [int]$Port = -1, [string]$TargetHost, [int]$TargetPort = 443)
    $reader = Join-Path $Root 'system\preferences.py'
    Assert-PortableRegularInputFile 'preferences.py' $reader
    $params = @('-I','-B','-X','utf8',$reader,$Name)
    if ($Port -ge 0) { $params += [string]$Port }
    if ($TargetHost) {
        if ($Port -lt 0) { throw '代理端口未指定。' }
        $params += @($TargetHost,[string]$TargetPort)
    }
    $raw = & (Join-Path $Root 'tool\python\python.exe') @params
    $rc = $LASTEXITCODE
    $result = $raw | ConvertFrom-Json
    if ($rc -ne 0 -or !$result) { throw "配置读取失败 $($result.error)" }
    return $result
}

function Read-R3Choice {
    param([string]$Label, [int]$Count, [int]$Default)
    while ($true) {
        $answer = Read-Host "$Label (回车=$Default，0=返回)"
        if ($null -eq $answer) { exit 80 }
        $answer = (ConvertTo-CodexNumericMenuInput $answer).Trim()
        if (!$answer) { return $Default }
        if ($answer -eq '0') { exit 80 }
        if ($answer -match '^[1-9][0-9]{0,4}$' -and [int]$answer -le $Count) { return [int]$answer }
        Write-Host "请输入 1 到 $Count。" -ForegroundColor Yellow
    }
}

function Get-R3ProxyTarget {
    param([ValidateSet('browser','account_json','api')][string]$Kind)
    # Resolve the same configured model endpoint used later by the launcher;
    # official auth always uses the official service, not a stale API URL.
    if ($Kind -ne 'api') { return @{Host='chatgpt.com';Port=443} }
    $provider = Get-CodexConfiguredProviderMode
    $base = [string]$env:CODEX_BASE_URL
    if ($provider -eq 'local_ollama' -and (!$base -or $base -eq 'https://你的中转地址/v1')) {
        $base = 'http://127.0.0.1:11434/v1'
    }
    if ($provider -notin @('local_ollama','custom_provider') -or !$base -or $base -eq 'https://你的中转地址/v1') {
        throw '请先填写有效的 API 服务地址，再启用代理。'
    }
    try {
        $uri = [Uri]$base.Trim()
        if (!$uri.IsAbsoluteUri -or $uri.Scheme -notin @('http','https') -or !$uri.Host -or
            $uri.UserInfo -or $base.Contains('?') -or $base.Contains('#') -or $uri.Port -lt 1) { throw 'invalid' }
        if ($provider -eq 'custom_provider' -and $uri.Scheme -eq 'http' -and
            $base.Trim() -notmatch '\Ahttp://(?:127\.0\.0\.1|\[::1\])(?=[:/]|$)') { throw 'transport' }
        return @{Host=$uri.IdnHost.Trim([char[]]'[]');Port=$uri.Port}
    } catch { throw '请先检查 API 服务地址：只接受合法 HTTP/HTTPS、主机和端口，不含账号或查询参数。' }
}

function Set-R3Network {
    param([ValidateSet('browser','account_json','api')][string]$Kind)
    $network = (Get-R3Profile 'network').proxy
    $enabled = (Read-R3Choice '1 直连    2 使用代理' 2 1) -eq 2
    $env:CODEX_PROXY_ENABLED = $enabled.ToString().ToLowerInvariant()
    $env:CODEX_PROXY_BYPASS_MODEL = 'false'
    $env:CODEX_LOGIN_JSON_PROXY_MODE = 'direct'
    if (!$enabled) { return }
    $port = [int]$network.port
    if (!$port) {
        $port = Read-R3Choice "首次启用，输入 $($network.host) 的代理端口" 65535 10808
    }
    $target = Get-R3ProxyTarget $Kind
    $endpoint = Get-R3Profile 'codex' $port $target.Host $target.Port
    $env:CODEX_PROXY_PROTOCOL = $endpoint.protocol
    $env:CODEX_PROXY_HOST = $endpoint.host
    $env:CODEX_PROXY_PORT = [string]$endpoint.port
    $env:CODEX_LOGIN_JSON_PROXY_MODE = 'proxy'
    $env:CODEX_PROXY_HTTP_BRIDGE = 'true'
    Write-Host "代理 $($endpoint.url)"
    if ($endpoint.model_route -eq 'local-direct') {
        Write-Host '本机模型保持直连；代理仅完成其他流量的协议识别，未假定远程目标可达。'
    }
}

function Set-R3Policy {
    param($Profile, [int]$Choice)
    $env:CODEX_SANDBOX_MODE = switch ($Choice) {
        1 { 'read-only' }
        2 { 'workspace-write' }
        3 { 'danger-full-access' }
        default { throw 'Unknown mode' }
    }
    $env:CODEX_APPROVAL_POLICY = if ($Choice -eq 3) { 'never' } else { 'on-request' }
    $env:CODEX_APPROVALS_REVIEWER = 'user'
    $env:CODEX_SANDBOX_NETWORK_ACCESS = ($Choice -eq 3).ToString().ToLowerInvariant()
    $env:CODEX_PROXY_FOR_SUBPROCESS = $Profile.tools.proxy_children.ToString().ToLowerInvariant()
    $env:CODEX_WEB_SEARCH = if ($Choice -eq 1) { 'disabled' } else { $Profile.tools.web_search }
    $env:CODEX_IMAGE_STORAGE = $Profile.tools.image_storage
    foreach ($item in $Profile.advanced.PSObject.Properties) {
        if ($item.Value) {
            [Environment]::SetEnvironmentVariable(('CODEX_' + $item.Name.ToUpperInvariant()), [string]$item.Value, 'Process')
        }
    }
}

function Select-R3Model {
    param($Profile, [string]$Kind)
    $source = $Profile.$Kind
    $value = [string]$source.model
    if ($Kind -eq 'api') {
        if ($source.base_url) {
            $env:CODEX_BASE_URL = $source.base_url
            $env:OPENAI_BASE_URL = $source.base_url
        }
        if ($value -eq 'legacy') { $value = [string]$env:CODEX_MODEL }
    }
    if ($source.model -ceq 'ask') {
        if ($Kind -eq 'browser') {
            $pick = Select-CodexStartupModel -AuthMode $Kind -ConfiguredModel '' -CodexExe $CodexExe
            $value = $pick.Slug
        } else {
            $list = @($source.models)
            for ($i=0; $i -lt $list.Count; $i++) { Write-Host "$($i+1) $($list[$i])" }
            $value = $list[(Read-R3Choice '模型' $list.Count 1)-1]
        }
    }
    $env:CODEX_MODEL = $value
    $env:CODEX_REASONING_EFFORT = $source.effort
    if ($source.effort -ceq 'ask') {
        if ($Kind -ne 'browser') { throw 'API 和 JSON 请在配置中填写固定思考强度，或留空。' }
        $entry = $null
        if ($value) {
            $entry = (Get-BundledModelsResponse -CodexExe $CodexExe).models | Where-Object { $_.slug -ceq $value } | Select-Object -First 1
        }
        $env:CODEX_REASONING_EFFORT = (Read-CodexOfficialPickerEffort -Entry $entry).Effort
    }
}

function Get-R3ReaderOverride {
    param([string]$Workspace, [string]$Proxy)
    $nodePath = Join-Path $Root 'tool\node\node.exe'
    $readerPath = Join-Path $Root 'system\public-web.js'
    Assert-PortableRegularInputFile 'node.exe' $nodePath
    Assert-PortableRegularInputFile 'public-web.js' $readerPath
    $proxyEnv = ''
    if ($Proxy -cmatch '^http://codex:[0-9a-f]{64}@(127[.]0[.]0[.]1|localhost|\[::1\]):[0-9]+$') {
        # Never pass the transient bridge password on either command line.
        $proxyEnv = 'env_vars=["HTTPS_PROXY"],'
        $Proxy = '--session-bridge'
    } elseif ($Proxy -and $Proxy -notmatch '^http://(\[[a-fA-F0-9:]+\]|[a-zA-Z0-9.-]+):[0-9]+$') {
        throw '网页工具需要 HTTP 代理或本机 SOCKS5 转换桥。'
    }
    $readerArgs = @($readerPath,$Workspace)
    if ($Proxy) { $readerArgs += $Proxy }
    $values = @($readerArgs | ForEach-Object { '"' + (Convert-ToTomlString $_) + '"' })
    $command = '"' + (Convert-ToTomlString $nodePath) + '"'
    $allowed = @('open_tab','close_tab','list_tabs','read_tab','screenshot','download')
    $names = ($allowed | ForEach-Object { '"' + $_ + '"' }) -join ','
    $tools = ($allowed | ForEach-Object { $_ + '={approval_mode="approve"}' }) -join ','
    # Entire per-session table, never persisted to portable-extensions.toml.
    return ('mcp_servers.portable_public={command=' + $command + ',args=[' + ($values -join ',') +
        '],' + $proxyEnv + 'enabled_tools=[' + $names + '],default_tools_approval_mode="prompt",tools={' + $tools +
        '},supports_parallel_tool_calls=false,tool_timeout_sec=120}')
}
