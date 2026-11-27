# Downloads the llama.cpp Windows engine (CPU build) into .\llama
# Usage: pwsh tools/get_llama.ps1 [-Tag b1234]
param([string]$Tag = $env:LLAMA_TAG)
$ErrorActionPreference = "Stop"
$headers = @{ "User-Agent" = "daftar-build" }
if ($env:GH_TOKEN) { $headers["Authorization"] = "Bearer $env:GH_TOKEN" }
$api = if ($Tag) { "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$Tag" }
       else { "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest" }
$rel = Invoke-RestMethod -Headers $headers $api
$asset = $rel.assets | Where-Object { $_.name -match 'bin-win-cpu-x64\.zip$' } | Select-Object -First 1
if (-not $asset) { throw "No Windows CPU build found in llama.cpp release $($rel.tag_name)" }
Write-Output "llama.cpp release: $($rel.tag_name) ($($asset.name))"
Invoke-WebRequest $asset.browser_download_url -OutFile llama.zip -Headers @{ "User-Agent" = "daftar-build" }
if (Test-Path llama) { Remove-Item -Recurse -Force llama }
Expand-Archive llama.zip -DestinationPath llama-unzip
$server = Get-ChildItem -Recurse llama-unzip -Filter llama-server.exe | Select-Object -First 1
if (-not $server) { throw "llama-server.exe not found in $($asset.name)" }
New-Item -ItemType Directory llama | Out-Null
# Keep only what the server needs: the exe and its DLLs.
Copy-Item (Join-Path $server.DirectoryName "llama-server.exe") llama\
Get-ChildItem $server.DirectoryName -Filter *.dll | Copy-Item -Destination llama\
"$($rel.tag_name)" | Out-File llama\VERSION.txt
Remove-Item -Recurse -Force llama-unzip, llama.zip
Get-ChildItem llama | Format-Table Name, Length
"LLAMA_TAG=$($rel.tag_name)" | Out-File -Append $env:GITHUB_ENV -ErrorAction SilentlyContinue
