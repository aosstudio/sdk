if (-not $env:ANDROID_HOME) {
    throw 'Set ANDROID_HOME before running env.ps1.'
}
$gradleHome = Join-Path $HOME '.gradle-aosstudio'
$initDir = Join-Path $gradleHome 'init.d'
New-Item -ItemType Directory -Path $initDir -Force -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath (Join-Path $env:ANDROID_HOME 'aosstudio/agp.init.gradle') -Destination $initDir -Force -ErrorAction Stop
$env:GRADLE_USER_HOME = $gradleHome
