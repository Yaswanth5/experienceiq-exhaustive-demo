<#
.SYNOPSIS
  Speaks each narration line to a WAV file with a voice built into Windows (local, no service, no cost).
  Input: a JSON file [{ "id": "...", "ssml": "<speak ...>...</speak>" }, ...]; output: <OutDir>\<id>.wav
#>
param(
  [Parameter(Mandatory = $true)][string]$InputJson,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [string]$Voice = "Microsoft Mark"
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-Op($Operation, [Type]$ResultType) {
  $task = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
  $task.Wait(-1) | Out-Null
  return $task.Result
}
$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$chosen = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -eq $Voice } | Select-Object -First 1
if (-not $chosen) { throw "Voice not installed: $Voice" }
$synth.Voice = $chosen
New-Item -ItemType Directory -Force $OutDir | Out-Null
$lines = Get-Content -Raw -Encoding UTF8 $InputJson | ConvertFrom-Json
foreach ($line in $lines) {
  $stream = Wait-Op ($synth.SynthesizeSsmlToStreamAsync($line.ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
  $target = Join-Path $OutDir ($line.id + ".wav")
  $out = [System.IO.File]::Create($target)
  $in = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
  $in.CopyTo($out)
  $out.Close(); $in.Close(); $stream.Dispose()
  "wrote $target"
}
$synth.Dispose()
