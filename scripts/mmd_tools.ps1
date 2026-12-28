<#
.SYNOPSIS
Zero-dependency Windows PowerShell (.NET) Binary VMD & PMX Toolkit for MMD Production.
Works natively on any Windows machine without Python or external packages installed.

.EXAMPLE
powershell -File scripts/mmd_tools.ps1 -Action generate-camera -OutputPath out/camera.vmd -Bpm 128 -Duration 30
powershell -File scripts/mmd_tools.ps1 -Action lipsync-wav -InputPath test.wav -OutputPath out/lips.vmd
powershell -File scripts/mmd_tools.ps1 -Action inspect-vmd -InputPath out/camera.vmd
powershell -File scripts/mmd_tools.ps1 -Action inspect-pmx -InputPath model.pmx
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("inspect-vmd", "generate-camera", "lipsync-wav", "inspect-pmx")]
    [string]$Action,

    [string]$InputPath = "",
    [string]$OutputPath = "",
    [double]$Bpm = 128.0,
    [double]$Duration = 30.0,
    [int]$Fps = 30,
    [double]$HeadY = 15.8,
    [double]$MaxWeight = 0.72,
    [switch]$Json,
    [double]$BeatOffset = 0.0,
    [int]$Channel = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Sjis = [System.Text.Encoding]::GetEncoding(932)

function ConvertTo-FixedSjis([string]$Text, [int]$ByteLen) {
    $buf = New-Object byte[] $ByteLen
    $raw = $Sjis.GetBytes($Text)
    if ($raw.Length -gt $ByteLen -or $Text.Contains([char]0) -or $Sjis.GetString($raw) -cne $Text) {
        throw 'Cannot preserve a CP932 name within the VMD field'
    }
    $copyLen = $raw.Length
    if ($copyLen -gt 0) {
        [Array]::Copy($raw, 0, $buf, 0, $copyLen)
    }
    return ,$buf
}

function ConvertFrom-FixedSjis([byte[]]$Bytes) {
    $nulIdx = [Array]::IndexOf($Bytes, [byte]0)
    if ($nulIdx -lt 0) { $nulIdx = $Bytes.Length }
    if ($nulIdx -eq 0) { return "" }
    return $Sjis.GetString($Bytes, 0, $nulIdx)
}

function New-CameraInterp([int]$x1, [int]$y1, [int]$x2, [int]$y2) {
    $buf = New-Object byte[] 24
    for ($ch = 0; $ch -lt 6; $ch++) {
        $base = $ch * 4
        $buf[$base + 0] = [byte]$x1
        $buf[$base + 1] = [byte]$x2
        $buf[$base + 2] = [byte]$y1
        $buf[$base + 3] = [byte]$y2
    }
    return ,$buf
}

function Write-NewVmdFile([string]$Path, [byte[]]$Bytes) {
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    try { $stream.Write($Bytes, 0, $Bytes.Length) } finally { $stream.Dispose() }
}

if ($Action -in @('generate-camera','lipsync-wav')) {
    if ([System.IO.Path]::GetExtension($OutputPath) -ne '.vmd') { throw 'Specify a new .vmd output' }
    foreach ($value in @($Bpm,$Duration,$BeatOffset,$MaxWeight,$HeadY)) {
        if ([double]::IsNaN($value) -or [double]::IsInfinity($value)) { throw 'Use finite numeric arguments' }
    }
    if ($Bpm -le 0 -or $Duration -le 0) { throw 'Bpm and Duration must be positive' }
}
switch ($Action) {
    "inspect-vmd" {
        if (-not (Test-Path -LiteralPath $InputPath)) { throw "File not found: $InputPath" }
        $fs = [System.IO.File]::OpenRead((Resolve-Path -LiteralPath $InputPath).Path)
        $br = New-Object System.IO.BinaryReader($fs)
        try {
            $sigBytes = $br.ReadBytes(30)
            $sig = [System.Text.Encoding]::ASCII.GetString($sigBytes).TrimEnd([char]0)
            if ($sig -cnotin @("Vocaloid Motion Data 0002", "Vocaloid Motion Data file")) {
                throw "Invalid VMD header"
            }
            function Read-VmdSectionCount([int]$Stride, [bool]$Optional) {
                if ($Optional -and $fs.Position -eq $fs.Length) { return 0 }
                $count = $br.ReadUInt32()
                if (([long]$count * $Stride) -gt ($fs.Length - $fs.Position)) {
                    throw "Invalid VMD section size at $($fs.Position)"
                }
                return $count
            }
            $modelLen = if ($sig.StartsWith("Vocaloid Motion Data file")) { 10 } else { 20 }
            $modelName = ConvertFrom-FixedSjis ($br.ReadBytes($modelLen))

            $maxFrame = 0
            $boneNames = New-Object 'System.Collections.Generic.HashSet[string]'
            $morphNames = New-Object 'System.Collections.Generic.HashSet[string]'

            $boneCount = Read-VmdSectionCount 111 $false
            for ($i = 0; $i -lt $boneCount; $i++) {
                $bName = ConvertFrom-FixedSjis ($br.ReadBytes(15))
                [void]$boneNames.Add($bName)
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                [void]$br.ReadBytes(92) # 7 floats (28) + 64 interp
            }

            $morphCount = Read-VmdSectionCount 23 $false
            for ($i = 0; $i -lt $morphCount; $i++) {
                $mName = ConvertFrom-FixedSjis ($br.ReadBytes(15))
                [void]$morphNames.Add($mName)
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                [void]$br.ReadSingle()
            }

            $camCount = Read-VmdSectionCount 61 $true
            for ($i = 0; $i -lt $camCount; $i++) {
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                [void]$br.ReadBytes(57) # 7 floats (28) + 24 interp + 4 fov + 1 ortho
            }

            $lightCount = Read-VmdSectionCount 28 $true
            for ($i = 0; $i -lt $lightCount; $i++) {
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                $fs.Position += 24
            }
            $shadowCount = Read-VmdSectionCount 9 $true
            for ($i = 0; $i -lt $shadowCount; $i++) {
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                $fs.Position += 5
            }
            $displayCount = Read-VmdSectionCount 9 $true
            for ($i = 0; $i -lt $displayCount; $i++) {
                $f = $br.ReadUInt32()
                if ($f -gt $maxFrame) { $maxFrame = $f }
                [void]$br.ReadByte()
                $switches = Read-VmdSectionCount 21 $false
                $fs.Position += [long]$switches * 21
            }
            if ($fs.Position -ne $fs.Length) { throw "Unexpected trailing VMD bytes" }
            $hasKeys = ($boneCount -or $morphCount -or $camCount -or $lightCount -or $shadowCount -or $displayCount)
            $report = [ordered]@{
                last_key = if ($hasKeys) { $maxFrame } else { $null }
                last_key_seconds = if ($hasKeys) { $maxFrame / 30.0 } else { $null }
                light_keyframes = $lightCount
                shadow_keyframes = $shadowCount
                display_ik_keyframes = $displayCount
                file               = $InputPath
                header             = $sig
                model_name         = $modelName
                max_frame          = $maxFrame
                duration_30fps_sec = [Math]::Round($maxFrame / 30.0, 2)
                bone_keyframes     = [int]$boneCount
                unique_bones       = @($boneNames)
                morph_keyframes    = [int]$morphCount
                unique_morphs      = @($morphNames)
                camera_keyframes   = [int]$camCount
            }
            if ($Json) {
                $report | ConvertTo-Json -Depth 4
            } else {
                Write-Output "=== VMD Inspection: $InputPath ==="
                Write-Output "Model Name   : $modelName ($sig)"
                Write-Output "Last key     : $($report.last_key) at 30 Hz (not clip duration)"
                Write-Output "Keyframes    : Bones=$boneCount ($($boneNames.Count) unique) | Morphs=$morphCount ($($morphNames.Count) unique) | Camera=$camCount | Light=$lightCount | Shadow=$shadowCount | Display/IK=$displayCount"
            }
        } finally {
            $br.Close(); $fs.Close()
        }
    }

    "generate-camera" {
        if (-not $OutputPath) { throw "-OutputPath is required for generate-camera" }
        if ($Fps -ne 30) { throw "VMD integer-frame timeline is 30fps; generate-camera only accepts -Fps 30." }
        $outDir = Split-Path -Parent $OutputPath
        if ($outDir -and -not (Test-Path -LiteralPath $outDir)) {
            [void](New-Item -ItemType Directory -Path $outDir -Force)
        }

        $totalFrames = [int][Math]::Round($Duration * $Fps)
        if ($totalFrames -lt 1 -or $BeatOffset -lt 0 -or $BeatOffset -ge $Duration -or $Bpm -gt 3600) {
            throw 'Check duration, BPM and first downbeat time in seconds'
        }
        $shotLen = 60.0 * $Fps * 4 / $Bpm
        $chestY = $HeadY * 0.80
        $centerY = $HeadY * 0.62

        $linearInterp = New-CameraInterp 20 20 107 107
        $fastOutSlowIn = New-CameraInterp 10 85 45 127
        $punchyS = New-CameraInterp 75 0 52 127

        $shots = @(
            @{ sD = -34.0; sX = 0.0;  sY = $chestY;       sRx = -0.05; sRy =  0.00; sRz =  0.00; sFov = 24;
               eD = -26.5; eX = 0.0;  eY = $chestY + 0.5; eRx = -0.03; eRy =  0.12; eRz =  0.02; eFov = 22; c = $fastOutSlowIn },
            @{ sD = -24.0; sX = -0.3; sY = $HeadY - 0.3;  sRx =  0.04; sRy = -0.26; sRz = -0.04; sFov = 16;
               eD = -22.0; eX =  0.2; eY = $HeadY - 0.1;  eRx =  0.02; eRy = -0.10; eRz = -0.01; eFov = 16; c = $punchyS },
            @{ sD = -42.0; sX = 0.0;  sY = $centerY;      sRx =  0.15; sRy =  0.40; sRz =  0.03; sFov = 40;
               eD = -36.0; eX = 0.0;  eY = $centerY + 1.0;eRx =  0.08; eRy = -0.22; eRz = -0.02; eFov = 38; c = $punchyS },
            @{ sD = -25.0; sX =  0.3; sY = $HeadY - 0.6;  sRx = -0.05; sRy =  0.32; sRz =  0.04; sFov = 18;
               eD = -22.5; eX =  0.0; eY = $HeadY - 0.3;  eRx = -0.02; eRy =  0.14; eRz =  0.01; eFov = 17; c = $fastOutSlowIn }
        )

        $camFrames = New-Object 'System.Collections.Generic.List[object]'
        $cur = 0
        $idx = 0
        while ($cur -lt $totalFrames) {
            # Zero-based inclusive frames: totalFrames=150 means frames 0..149.
            $cut = [Math]::Round($BeatOffset * $Fps + ($idx + 1) * $shotLen)
            $end = [int][Math]::Min([double]$totalFrames, [double]$cut) - 1
            $tpl = $shots[$idx % $shots.Count]
            $camFrames.Add(@{ f = $cur; d = $tpl.sD; x = $tpl.sX; y = $tpl.sY; z = 0.0; rx = $tpl.sRx; ry = $tpl.sRy; rz = $tpl.sRz; interp = $linearInterp; fov = $tpl.sFov })
            if ($end -gt $cur) {
                $camFrames.Add(@{ f = $end; d = $tpl.eD; x = $tpl.eX; y = $tpl.eY; z = 0.0; rx = $tpl.eRx; ry = $tpl.eRy; rz = $tpl.eRz; interp = $tpl.c; fov = $tpl.eFov })
            }
            $cur = $end + 1
            $idx++
        }

        $ms = New-Object System.IO.MemoryStream
        $bw = New-Object System.IO.BinaryWriter($ms)
        $hdr = New-Object byte[] 30
        $hdrAscii = [System.Text.Encoding]::ASCII.GetBytes("Vocaloid Motion Data 0002")
        [Array]::Copy($hdrAscii, 0, $hdr, 0, $hdrAscii.Length)
        $bw.Write($hdr)
        # "カメラ・照明" in CP932 bytes: 0x83,0x4A,0x83,0x81,0x83,0x89,0x81,0x45,0x8F,0xC6,0x96,0xBE
        $camModelBytes = New-Object byte[] 20
        $rawCamName = [byte[]](0x83, 0x4A, 0x83, 0x81, 0x83, 0x89, 0x81, 0x45, 0x8F, 0xC6, 0x96, 0xBE)
        [Array]::Copy($rawCamName, 0, $camModelBytes, 0, $rawCamName.Length)
        $bw.Write($camModelBytes)

        $bw.Write([uint32]0) # 0 bones
        $bw.Write([uint32]0) # 0 morphs
        $bw.Write([uint32]$camFrames.Count)
        foreach ($cf in $camFrames) {
            $bw.Write([uint32]$cf.f)
            $bw.Write([single]$cf.d)
            $bw.Write([single]$cf.x)
            $bw.Write([single]$cf.y)
            $bw.Write([single]$cf.z)
            $bw.Write([single]$cf.rx)
            $bw.Write([single]$cf.ry)
            $bw.Write([single]$cf.rz)
            $bw.Write([byte[]]$cf.interp)
            $bw.Write([uint32]$cf.fov)
            $bw.Write([byte]0)
        }
        $bw.Write([uint32]0); $bw.Write([uint32]0); $bw.Write([uint32]0)
        $bw.Flush()
        Write-NewVmdFile -Path $OutputPath -Bytes ($ms.ToArray())
        $bw.Close(); $ms.Close()
        Write-Output "Generated studio camera VMD: $OutputPath ($($camFrames.Count) keyframes, $idx shots @ $Bpm BPM)"
    }

    "lipsync-wav" {
        if (-not (Test-Path -LiteralPath $InputPath)) { throw "WAV file not found: $InputPath" }
        if (-not $OutputPath) { throw "-OutputPath is required for lipsync-wav" }
        if ($Fps -ne 30) { throw "VMD integer-frame timeline is 30fps; lipsync-wav only accepts -Fps 30." }

        $wavBytes = [System.IO.File]::ReadAllBytes((Resolve-Path -LiteralPath $InputPath).Path)
        if ($wavBytes.Length -lt 44 -or [Text.Encoding]::ASCII.GetString($wavBytes,0,4) -cne 'RIFF' -or
            [Text.Encoding]::ASCII.GetString($wavBytes,8,4) -cne 'WAVE') { throw 'Expected RIFF/WAVE' }
        [long]$endOfRiff = 8L + [BitConverter]::ToUInt32($wavBytes,4)
        if ($endOfRiff -gt $wavBytes.Length) { throw 'Truncated RIFF/WAVE' }
        [long]$pos = 12
        $dataOffset = $dataSize = $channels = $sampleRate = 0
        while ($pos + 8 -le $endOfRiff) {
            $chunkId = [System.Text.Encoding]::ASCII.GetString($wavBytes, $pos, 4)
            [long]$chunkSize = [BitConverter]::ToUInt32($wavBytes, $pos + 4)
            if ($pos + 8 + $chunkSize -gt $endOfRiff) { throw 'Truncated WAVE chunk' }
            if ($chunkId -ceq 'fmt ') {
                if ($chunkSize -lt 16 -or [BitConverter]::ToUInt16($wavBytes,$pos + 8) -ne 1 -or
                    [BitConverter]::ToUInt16($wavBytes,$pos + 22) -ne 16) { throw 'Expected 16-bit PCM WAV' }
                $channels = [BitConverter]::ToUInt16($wavBytes, $pos + 10)
                $sampleRate = [BitConverter]::ToUInt32($wavBytes, $pos + 12)
            } elseif ($chunkId -ceq "data") {
                $dataOffset = $pos + 8
                $dataSize = $chunkSize
                break
            }
            $pos += 8 + $chunkSize + ($chunkSize % 2)
        }

        $bytesPerFrameSample = 2 * $channels
        if ($channels -lt 1 -or $sampleRate -lt 30 -or $dataSize -le 0 -or ($dataSize % $bytesPerFrameSample) -ne 0) {
            throw 'Invalid or empty PCM WAV'
        }
        if ($Channel -lt 0 -or $Channel -gt $channels -or $MaxWeight -lt 0 -or $MaxWeight -gt 1) {
            throw 'Check Channel (0 = auto, otherwise 1-based) and MaxWeight (0..1)'
        }
        $firstChannel = if ($Channel -eq 0) { 0 } else { $Channel - 1 }
        $lastChannel = if ($Channel -eq 0) { $channels - 1 } else { $Channel - 1 }
        $totalAudioFrames = [int]($dataSize / $bytesPerFrameSample)
        $totalVmdFrames = [Math]::Max(1, [int][Math]::Ceiling(($totalAudioFrames / [double]$sampleRate) * $Fps))

        $rmsArr = New-Object double[] $totalVmdFrames
        $zcrArr = New-Object double[] $totalVmdFrames
        $peakRms = 1e-6

        for ($vf = 0; $vf -lt $totalVmdFrames; $vf++) {
            $s0 = [int][Math]::Floor([double]$vf * $sampleRate / $Fps)
            $s1 = [Math]::Min($totalAudioFrames, [int][Math]::Floor(($vf + 1.0) * $sampleRate / $Fps))
            $cnt = $s1 - $s0
            if ($cnt -le 0) { continue }
            for ($ch = $firstChannel; $ch -le $lastChannel; $ch++) {
                $sumSq = 0.0
                $zc = 0
                $prevSign = $false
                for ($s = $s0; $s -lt $s1; $s++) {
                    $val = [BitConverter]::ToInt16($wavBytes, $dataOffset + $s * $bytesPerFrameSample + 2 * $ch) / 32768.0
                    $sumSq += $val * $val
                    $sign = ($val -ge 0.0)
                    if ($s -gt $s0 -and ($sign -ne $prevSign)) { $zc++ }
                    $prevSign = $sign
                }
                $rms = [Math]::Sqrt($sumSq / $cnt)
                if ($rms -gt $rmsArr[$vf]) {
                    $rmsArr[$vf] = $rms
                    $zcrArr[$vf] = $zc / [double]$cnt
                }
                if ($rms -gt $peakRms) { $peakRms = $rms }
            }
        }

        # Vowel names in CP932: あ(82 A0), い(82 A2), う(82 A4), お(82 A8), まばたき(82 DC 82 CE 82 BD 82 AB)
        $nameA = New-Object byte[] 15; $nameA[0] = 0x82; $nameA[1] = 0xA0
        $nameI = New-Object byte[] 15; $nameI[0] = 0x82; $nameI[1] = 0xA2
        $nameU = New-Object byte[] 15; $nameU[0] = 0x82; $nameU[1] = 0xA4
        $nameO = New-Object byte[] 15; $nameO[0] = 0x82; $nameO[1] = 0xA8
        $nameBlink = New-Object byte[] 15
        [Array]::Copy([byte[]](0x82, 0xDC, 0x82, 0xCE, 0x82, 0xBD, 0x82, 0xAB), 0, $nameBlink, 0, 8)

        $morphEntries = New-Object 'System.Collections.Generic.List[object]'
        for ($vf = 0; $vf -lt $totalVmdFrames; $vf += 2) {
            $amp = [Math]::Min(1.0, $rmsArr[$vf] / ($peakRms * 0.85))
            if ($amp -lt 0.08) {
                $wA = 0.0; $wI = 0.0; $wU = 0.0; $wO = 0.0
            } else {
                $inten = [Math]::Min($MaxWeight, (($amp - 0.08) / 0.92) * $MaxWeight)
                if ($zcrArr[$vf] -gt 0.14) {
                    $wA = $inten * 0.30; $wI = $inten * 0.65; $wU = 0.0; $wO = 0.0
                } elseif ($zcrArr[$vf] -lt 0.05) {
                    $wA = $inten * 0.25; $wI = 0.0; $wU = $inten * 0.35; $wO = $inten * 0.45
                } else {
                    $wA = $inten * 0.78; $wI = $inten * 0.18; $wU = 0.0; $wO = $inten * 0.12
                }
            }
            $morphEntries.Add(@{ n = $nameA; f = $vf; w = $wA })
            $morphEntries.Add(@{ n = $nameI; f = $vf; w = $wI })
            $morphEntries.Add(@{ n = $nameU; f = $vf; w = $wU })
            $morphEntries.Add(@{ n = $nameO; f = $vf; w = $wO })
        }

        $bf = [int](1.5 * $Fps)
        $bStep = [int](3.8 * $Fps)
        while ($bf + 7 -lt $totalVmdFrames) {
            $morphEntries.Add(@{ n = $nameBlink; f = $bf;     w = 0.0 })
            $morphEntries.Add(@{ n = $nameBlink; f = $bf + 2; w = 1.0 })
            $morphEntries.Add(@{ n = $nameBlink; f = $bf + 3; w = 1.0 })
            $morphEntries.Add(@{ n = $nameBlink; f = $bf + 7; w = 0.0 })
            $bf += $bStep
        }

        $ms = New-Object System.IO.MemoryStream
        $bw = New-Object System.IO.BinaryWriter($ms)
        $hdr = New-Object byte[] 30
        $hdrAscii = [System.Text.Encoding]::ASCII.GetBytes("Vocaloid Motion Data 0002")
        [Array]::Copy($hdrAscii, 0, $hdr, 0, $hdrAscii.Length)
        $bw.Write($hdr)
        # "初音ミク" in CP932: 8F 89 89 -> 0x8F,0x89,0x89,0xB9,0x83,0x7E,0x83,0x4E
        $mikuBytes = New-Object byte[] 20
        [Array]::Copy([byte[]](0x8F, 0x89, 0x89, 0xB9, 0x83, 0x7E, 0x83, 0x4E), 0, $mikuBytes, 0, 8)
        $bw.Write($mikuBytes)
        $bw.Write([uint32]0)
        $bw.Write([uint32]$morphEntries.Count)
        foreach ($me in $morphEntries) {
            $bw.Write([byte[]]$me.n)
            $bw.Write([uint32]$me.f)
            $bw.Write([single]$me.w)
        }
        $bw.Write([uint32]0); $bw.Write([uint32]0); $bw.Write([uint32]0); $bw.Write([uint32]0)
        $bw.Flush()
        Write-NewVmdFile -Path $OutputPath -Bytes ($ms.ToArray())
        $bw.Close(); $ms.Close()
        Write-Output "Generated lip-sync VMD: $OutputPath ($($morphEntries.Count) morph frames across $totalVmdFrames frames)"
    }

    "inspect-pmx" {
        if (-not (Test-Path -LiteralPath $InputPath)) { throw "File not found: $InputPath" }
        $resolved = (Resolve-Path -LiteralPath $InputPath).Path
        $baseDir = Split-Path -Parent $resolved
        $fs = [System.IO.File]::OpenRead($resolved)
        $br = New-Object System.IO.BinaryReader($fs)
        try {
            $magic = [System.Text.Encoding]::ASCII.GetString($br.ReadBytes(4))
            if ($magic -ne "PMX ") { throw "Not a PMX 2.x file (magic='$magic')" }
            $ver = [Math]::Round($br.ReadSingle(), 2)
            $gCnt = [int]$br.ReadByte()
            $g = $br.ReadBytes($gCnt)
            $enc = if ($g[0] -eq 0) { [System.Text.Encoding]::Unicode } else { [System.Text.Encoding]::UTF8 }
            $addUv = [int]$g[1]
            $vSz = [int]$g[2]; $tSz = [int]$g[3]; $matSz = [int]$g[4]; $bSz = [int]$g[5]; $moSz = [int]$g[6]; $rbSz = [int]$g[7]

            $readTxt = {
                $len = $br.ReadInt32()
                if ($len -le 0) { return "" }
                return $enc.GetString($br.ReadBytes($len))
            }
            $readIdx = {
                param([int]$sz, [bool]$isUnsigned)
                if ($sz -eq 1) { if ($isUnsigned) { return [int]$br.ReadByte() } else { return [int]$br.ReadSByte() } }
                if ($sz -eq 2) { if ($isUnsigned) { return [int]$br.ReadUInt16() } else { return [int]$br.ReadInt16() } }
                return $br.ReadInt32()
            }

            $nameJp = & $readTxt; $nameEn = & $readTxt; $commentJp = & $readTxt; $commentEn = & $readTxt
            $vtxCount = $br.ReadInt32()
            $sdefCount = 0
            for ($i = 0; $i -lt $vtxCount; $i++) {
                [void]$br.ReadBytes(32 + ($addUv * 16))
                $dt = [int]$br.ReadByte()
                if ($dt -eq 0) { [void]$br.ReadBytes($bSz) }
                elseif ($dt -eq 1) { [void]$br.ReadBytes($bSz * 2 + 4) }
                elseif ($dt -eq 2 -or $dt -eq 4) { [void]$br.ReadBytes($bSz * 4 + 16) }
                elseif ($dt -eq 3) { $sdefCount++; [void]$br.ReadBytes($bSz * 2 + 40) }
                [void]$br.ReadBytes(4)
            }
            $surfIdxCount = $br.ReadInt32()
            [void]$br.ReadBytes($surfIdxCount * $vSz)

            $texCount = $br.ReadInt32()
            $missingTex = @()
            $outsideTex = @()
            for ($i = 0; $i -lt $texCount; $i++) {
                $rel = & $readTxt
                if ([string]::IsNullOrEmpty($rel)) { continue }
                # This fallback only inspects files directly inside this model's tree.
                $parts = $rel -split '[\\/]'
                if ($rel -match '^[\\/]|:' -or $parts -contains '..' -or $rel.Contains([char]0)) {
                    $outsideTex += $rel
                    continue
                }
                $cand = $baseDir
                $outside = $false
                $missing = $false
                foreach ($part in $parts) {
                    if ($part -eq '.' -or $part -eq '') { continue }
                    if ($part -match '[. ]$|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
                        $outside = $true
                        break
                    }
                    $cand = [System.IO.Path]::Combine($cand, $part)
                    try {
                        $attrs = [System.IO.File]::GetAttributes($cand)
                        if ($attrs -band [System.IO.FileAttributes]::ReparsePoint) {
                            $outside = $true
                            break
                        }
                    } catch {
                        $missing = $true
                        break
                    }
                }
                if ($outside) { $outsideTex += $rel }
                elseif ($missing -or -not [System.IO.File]::Exists($cand)) { $missingTex += $rel }
            }

            $matCount = $br.ReadInt32()
            for ($i = 0; $i -lt $matCount; $i++) {
                [void](& $readTxt); [void](& $readTxt)
                [void]$br.ReadBytes(65)
                [void](& $readIdx $tSz $false); [void](& $readIdx $tSz $false)
                [void]$br.ReadByte()
                $toonRef = $br.ReadByte()
                if ($toonRef -eq 0) { [void](& $readIdx $tSz $false) } else { [void]$br.ReadByte() }
                [void](& $readTxt); [void]$br.ReadInt32()
            }

            $boneCount = $br.ReadInt32()
            $bones = New-Object 'System.Collections.Generic.List[string]'
            for ($i = 0; $i -lt $boneCount; $i++) {
                $bJp = & $readTxt; [void](& $readTxt)
                $bones.Add($bJp)
                [void]$br.ReadBytes(12); [void](& $readIdx $bSz $false); [void]$br.ReadInt32()
                $flags = $br.ReadUInt16()
                if ($flags -band 0x0001) { [void](& $readIdx $bSz $false) } else { [void]$br.ReadBytes(12) }
                if ($flags -band 0x0300) { [void](& $readIdx $bSz $false); [void]$br.ReadBytes(4) }
                if ($flags -band 0x0400) { [void]$br.ReadBytes(12) }
                if ($flags -band 0x0800) { [void]$br.ReadBytes(24) }
                if ($flags -band 0x2000) { [void]$br.ReadBytes(4) }
                if ($flags -band 0x0020) {
                    [void](& $readIdx $bSz $false); [void]$br.ReadBytes(8)
                    $links = $br.ReadInt32()
                    for ($l = 0; $l -lt $links; $l++) {
                        [void](& $readIdx $bSz $false)
                        if ($br.ReadByte() -ne 0) { [void]$br.ReadBytes(24) }
                    }
                }
            }

            if ($Json) {
                [ordered]@{
                    file = $InputPath
                    model_name_jp = $nameJp
                    model_name_en = $nameEn
                    pmx_version = $ver
                    vertices = $vtxCount
                    sdef_vertices = $sdefCount
                    triangles = [int]($surfIdxCount / 3)
                    materials = $matCount
                    textures = $texCount
                    missing_textures = @($missingTex)
                    outside_or_invalid = @($outsideTex)
                    bones = $boneCount
                } | ConvertTo-Json -Depth 4
            } else {
                Write-Output "=== PMX Audit: $nameJp / $nameEn (v$ver) ==="
                Write-Output "Geometry  : $vtxCount verts ($sdefCount SDEF), $([int]($surfIdxCount / 3)) tris"
                Write-Output "Materials : $matCount materials, $texCount textures ($($missingTex.Count) missing, $($outsideTex.Count) outside or invalid)"
                Write-Output "Skeleton  : $boneCount bones"
                if ($commentJp) {
                    $preview = $commentJp.Substring(0, [Math]::Min(200, $commentJp.Length))
                    Write-Output "ReadMe    : $preview"
                }
            }
        } finally {
            $br.Close(); $fs.Close()
        }
    }
}
