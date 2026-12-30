# Run from an x64 Visual Studio developer shell. All outputs are disposable.
param([Parameter(Mandatory)][string]$Mo2)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot/../../../..").Path
$src = "$repo/development/src/main/native"
$mods = (Resolve-Path "$Mo2/mo2 se test/mods").Path
$work = New-Item -ItemType Directory -Path "$repo/target/tri-$([guid]::NewGuid())"
$oldTemp, $oldTmp = $env:TEMP, $env:TMP
Push-Location $work.FullName
try {
    $env:TEMP = $env:TMP = $work.FullName
    cl.exe /nologo /std:c++20 /EHsc /utf-8 /W4 /WX /O2 /fp:precise "/I$src" "$src/trip.cpp" "$src/deform.cpp" "$src/analysis.cpp" "$src/tri_patch.cpp" "$PSScriptRoot/trip_dump.cpp" "$PSScriptRoot/tri_patch_test.cpp" /c
    if ($LASTEXITCODE) {throw "Compile failed"}
    link.exe /nologo trip.obj trip_dump.obj analysis.obj deform.obj /out:trip_dump.exe
    if ($LASTEXITCODE) {throw "Adapter link failed"}
    link.exe /nologo trip.obj tri_patch.obj analysis.obj deform.obj tri_patch_test.obj /out:patch.exe
    if ($LASTEXITCODE) {throw "Patch test link failed"}
    $base = "$mods/BodySlide Output - NeverNude/meshes/actors/character/character assets"
    $three = "$mods/BodySlide Output - CLAW NeverNude HIMBO and 3BA/meshes/actors/character/character assets"
    $face = "$mods/../../mo2 vr/ModOrganizer/Skyrim VR/mods/Authentic Sinding Follower - Fluffy Pack FIXED/meshes/ImmersiveSindingFollower/werewolfhead.tri"
    & ./patch.exe "$base/malebody.tri" "$base/femalebody.tri" "$three/femalebody.tri" $face
    if ($LASTEXITCODE) {throw "TRI patch tests failed"}
    python -B "$PSScriptRoot/trip_boundary.py" ./trip_dump.exe
    if ($LASTEXITCODE) {throw "Reader tests failed"}
    python -B "$PSScriptRoot/deform_parity.py" ./trip_dump.exe "$mods/../.."
    if ($LASTEXITCODE) {throw "Deformation comparison failed"}
} finally {
    Pop-Location
    $env:TEMP, $env:TMP = $oldTemp, $oldTmp
    if ($work.Parent.FullName -eq "$repo\target" -and $work.Name -match '^tri-[0-9a-f-]{36}$') {
        Remove-Item -LiteralPath $work.FullName -Recurse -Force
    }
}
