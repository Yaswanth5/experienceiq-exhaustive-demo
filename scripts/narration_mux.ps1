<#
.SYNOPSIS
  Combines a silent screen recording with a narration WAV into an MP4 (H.264 video, AAC audio) using
  Windows' built-in media composition (Windows.Media.Editing). Local; nothing is installed.
  -Check reads an MP4 back: duration, video size, audio tracks, and writes its audio to a WAV.
  -Frame writes a still frame (PNG) at the given second.
#>
param(
  [string]$Video, [string]$Audio, [string]$Out,
  [string]$Check, [string]$AudioOut,
  [string]$FrameOf, [double]$At = 0, [string]$FrameOut,
  [uint32]$VideoBitrate = 4000000
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Editing.MediaComposition, Windows.Media.Editing, ContentType = WindowsRuntime]
$null = [Windows.Media.Transcoding.MediaTranscoder, Windows.Media.Transcoding, ContentType = WindowsRuntime]
$null = [Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media.MediaProperties, ContentType = WindowsRuntime]
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods()
$opTask = $methods | Where-Object { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$progressTask = $methods | Where-Object { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperationWithProgress`2' } | Select-Object -First 1
$actionProgressTask = $methods | Where-Object { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1' } | Select-Object -First 1
function Wait-Op($Op, [Type]$T) { $task = $opTask.MakeGenericMethod($T).Invoke($null, @($Op)); $task.Wait(-1) | Out-Null; $task.Result }
function Wait-Progress($Op, [Type]$T, [Type]$P) { $task = $progressTask.MakeGenericMethod($T, $P).Invoke($null, @($Op)); $task.Wait(-1) | Out-Null; $task.Result }
function Add-Item($Collection, $Item, [Type]$ItemType) {
  [System.Collections.Generic.ICollection``1].MakeGenericType($ItemType).GetMethod("Add").Invoke($Collection, @($Item)) | Out-Null
}
function Get-File([string]$Path) { Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $Path).Path)) ([Windows.Storage.StorageFile]) }
function New-File([string]$Path) {
  $folder = Wait-Op ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync((Split-Path -Parent ([IO.Path]::GetFullPath($Path))))) ([Windows.Storage.StorageFolder])
  Wait-Op ($folder.CreateFileAsync((Split-Path -Leaf $Path), [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])
}

if ($Video) {
  $composition = New-Object Windows.Media.Editing.MediaComposition
  $clip = Wait-Op ([Windows.Media.Editing.MediaClip]::CreateFromFileAsync((Get-File $Video))) ([Windows.Media.Editing.MediaClip])
  Add-Item $composition.Clips $clip ([Windows.Media.Editing.MediaClip])
  $track = Wait-Op ([Windows.Media.Editing.BackgroundAudioTrack]::CreateFromFileAsync((Get-File $Audio))) ([Windows.Media.Editing.BackgroundAudioTrack])
  Add-Item $composition.BackgroundAudioTracks $track ([Windows.Media.Editing.BackgroundAudioTrack])
  $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateMp4([Windows.Media.MediaProperties.VideoEncodingQuality]::HD720p)
  $profile.Video.Bitrate = $VideoBitrate
  $profile.Audio = [Windows.Media.MediaProperties.AudioEncodingProperties]::CreateAac(48000, 2, 192000)
  $target = New-File $Out
  $result = Wait-Progress ($composition.RenderToFileAsync($target, [Windows.Media.Editing.MediaTrimmingPreference]::Precise, $profile)) ([Windows.Media.Transcoding.TranscodeFailureReason]) ([double])
  "render: $result; video clip {0:N1} s; audio {1:N1} s" -f $clip.OriginalDuration.TotalSeconds, $track.OriginalDuration.TotalSeconds
}
if ($Check) {
  $clip = Wait-Op ([Windows.Media.Editing.MediaClip]::CreateFromFileAsync((Get-File $Check))) ([Windows.Media.Editing.MediaClip])
  $v = $clip.GetVideoEncodingProperties()
  "duration {0:N2} s; video {1}x{2} {3}; audio tracks {4}" -f $clip.OriginalDuration.TotalSeconds, $v.Width, $v.Height, $v.Subtype, $clip.EmbeddedAudioTracks.Count
  foreach ($a in $clip.EmbeddedAudioTracks) { $p = $a.GetAudioEncodingProperties(); "audio track: {0} {1} Hz {2} ch" -f $p.Subtype, $p.SampleRate, $p.ChannelCount }
  if ($AudioOut) {
    $source = Get-File $Check
    $target = New-File $AudioOut
    $wav = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateWav([Windows.Media.MediaProperties.AudioEncodingQuality]::Medium)
    $wav.Video = $null
    $transcoder = New-Object Windows.Media.Transcoding.MediaTranscoder
    $prepared = Wait-Op ($transcoder.PrepareFileTranscodeAsync($source, $target, $wav)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
    if (-not $prepared.CanTranscode) { throw "cannot extract audio: $($prepared.FailureReason)" }
    $t = $actionProgressTask.MakeGenericMethod([double]).Invoke($null, @($prepared.TranscodeAsync())); $t.Wait(-1) | Out-Null
    "audio extracted to $AudioOut"
  }
}
if ($FrameOf) {
  $composition = New-Object Windows.Media.Editing.MediaComposition
  $clip = Wait-Op ([Windows.Media.Editing.MediaClip]::CreateFromFileAsync((Get-File $FrameOf))) ([Windows.Media.Editing.MediaClip])
  Add-Item $composition.Clips $clip ([Windows.Media.Editing.MediaClip])
  $null = [Windows.Graphics.Imaging.BitmapEncoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
  $stream = Wait-Op ($composition.GetThumbnailAsync([TimeSpan]::FromSeconds($At), 1280, 720, [Windows.Media.Editing.VideoFramePrecision]::NearestFrame)) ([Windows.Graphics.Imaging.ImageStream])
  $null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
  $size = [uint32]$stream.Size
  $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
  $null = Wait-Op ($reader.LoadAsync($size)) ([uint32])
  $bytes = New-Object byte[] $size
  $reader.ReadBytes($bytes)
  [System.IO.File]::WriteAllBytes([IO.Path]::GetFullPath($FrameOut), $bytes)
  $reader.Dispose(); $stream.Dispose()
  "frame at $At s written to $FrameOut"
}
