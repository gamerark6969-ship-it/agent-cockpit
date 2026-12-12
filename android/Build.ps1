param(
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$KeyStore = "$env:LOCALAPPDATA/AgentCockpit/signing/studio.p12"
)
$ErrorActionPreference = 'Stop'
function Run([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with $LASTEXITCODE" }
}
if (-not $env:COCKPIT_SIGNING_PASSWORD) { throw 'Set COCKPIT_SIGNING_PASSWORD to the keystore password.' }
$buildTools = Join-Path $Sdk 'build-tools/34.0.0'
$platform = Join-Path $Sdk 'platforms/android-34/android.jar'
$tempBuild = Join-Path ([IO.Path]::GetTempPath()) ("cockpit-apk-" + [guid]::NewGuid())
$output = Join-Path $PSScriptRoot 'out'
New-Item -ItemType Directory -Force "$tempBuild/classes","$tempBuild/dex",$output | Out-Null
Push-Location $tempBuild
try {
    Run "$buildTools/aapt2.exe" @('compile','--dir',"$PSScriptRoot/res",'-o','resources.zip')
    Run "$buildTools/aapt2.exe" @('link','-I',$platform,'--manifest',"$PSScriptRoot/AndroidManifest.xml",'-o','unsigned.apk','resources.zip')
    $browserUrl = 'https://dl.google.com/dl/android/maven2/androidx/browser/browser/1.5.0/browser-1.5.0.aar'
    Invoke-WebRequest $browserUrl -OutFile browser.aar
    if ((Get-FileHash browser.aar).Hash -ne '94F24E272B3A269FF9A5BA21DA5E652615DC59AC3FA2BA2D7A5AE30D1C4DF748') {
        throw 'AndroidX Browser artifact checksum mismatch.'
    }
    Run 'jar' @('xf','browser.aar','classes.jar')
    Run 'jar' @('xf','classes.jar','android/support/customtabs')
    Run 'jar' @('cf','browser-protocol.jar','android/support/customtabs')
    Run 'javac' @('--release','8','-classpath',"$platform;browser-protocol.jar",'-d','classes',"$PSScriptRoot/src/StudioActivity.java")
    Run 'jar' @('cf','classes.jar','-C','classes','.')
    Run "$buildTools/d8.bat" @('--min-api','24','--lib',$platform,'--output','dex','classes.jar','browser-protocol.jar')
    Run 'jar' @('uf','unsigned.apk','-C','dex','classes.dex')
    Run "$buildTools/zipalign.exe" @('-f','4','unsigned.apk','aligned.apk')
    Run "$buildTools/apksigner.bat" @('sign','--ks',$KeyStore,'--ks-key-alias','studio','--ks-pass','env:COCKPIT_SIGNING_PASSWORD','--out','signed.apk','aligned.apk')
    Run "$buildTools/apksigner.bat" @('verify','--verbose','--print-certs','signed.apk')
    Copy-Item 'signed.apk' "$output/Agent-Cockpit.apk" -Force
    Get-FileHash "$output/Agent-Cockpit.apk"
} finally {
    Pop-Location
}
