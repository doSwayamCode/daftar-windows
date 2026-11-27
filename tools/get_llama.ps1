# Downloads the llama.cpp Windows engine (CPU build) into .\llama
# Usage: pwsh tools/get_llama.ps1 [-Tag b1234]
param([string]$Tag = $env:LLAMA_TAG)
$ErrorActionPreference = "Stop"
$headers = @{ "User-Agent" = "daftar-build" }
if ($env:GH_TOKEN) { $headers["Authorization"] = "Bearer $env:GH_TOKEN" }
if ($Tag) {
  $releases = @(Invoke-RestMethod -Headers $headers "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$Tag")
} else {
  $releases = Invoke-RestMethod -Headers $headers "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30"
}
Write-Output "Latest release: $($releases[0].tag_name). Its files:"
$releases[0].assets | ForEach-Object { Write-Output "  $($_.name)" }
# A plain Windows x64 CPU build: no CUDA / Vulkan / HIP / SYCL / ARM.
function Pick($assets) {
  $ok = $assets | Where-Object {
    $_.name -match '(?i)win' -and $_.name -match '(?i)x64' -and $_.name -match '\.zip$' -and
    $_.name -notmatch '(?i)cuda|cudart|vulkan|hip|sycl|opencl|kompute|arm64|radeon|openvino'
  }
  $cpu = $ok | Where-Object { $_.name -match '(?i)cpu' } | Select-Object -First 1
  if ($cpu) { return $cpu } else { return ($ok | Select-Object -First 1) }
}
$rel = $null; $asset = $null
foreach ($r in $releases) { $a = Pick $r.assets; if ($a) { $rel = $r; $asset = $a; break } }
if (-not $asset) { throw "No Windows x64 CPU build found in the last $($releases.Count) llama.cpp releases" }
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
