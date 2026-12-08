param([string]$Jdk = $env:JAVA_HOME, [string]$AndroidSdk = $env:ANDROID_SDK_ROOT)
$ErrorActionPreference = 'Stop'
function Invoke-Build([string]$Program,[string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Error de compilación en $Program" }
}
if (!$Jdk -or !$AndroidSdk) {throw 'Indica -Jdk y -AndroidSdk o configura JAVA_HOME y ANDROID_SDK_ROOT.'}
$sdk = Join-Path $AndroidSdk 'build-tools/34.0.0'
$platform = Join-Path $AndroidSdk 'platforms/android-34/android.jar'
$build = Join-Path $env:TEMP ('subidas-' + [guid]::NewGuid())
$keys = Join-Path $env:LOCALAPPDATA 'SeMem_Pub-Android-dev'
New-Item -ItemType Directory -Force -Path "$build/classes","$build/dex",$keys | Out-Null
if (!(Test-Path "$keys/signing.p12")) {
    $password = [guid]::NewGuid().ToString('N')
    $password | ConvertTo-SecureString -AsPlainText -Force | ConvertFrom-SecureString | Set-Content "$keys/signing.dpapi"
    $env:SEMEM_DEV_KEY_PASS = $password
    try { Invoke-Build "$jdk/bin/keytool.exe" @('-genkeypair','-keystore',"$keys/signing.p12",'-storetype','PKCS12','-storepass:env','SEMEM_DEV_KEY_PASS','-alias','subidas','-keyalg','RSA','-keysize','3072','-validity','7300','-dname','CN=Segunda Memoria Publica Desarrollo') } finally { Remove-Item Env:SEMEM_DEV_KEY_PASS }
}
$password = [Net.NetworkCredential]::new('',(Get-Content "$keys/signing.dpapi" | ConvertTo-SecureString)).Password
$sources = @(Get-ChildItem "$PSScriptRoot/src" -Filter '*.java' | ForEach-Object FullName)
Invoke-Build "$jdk/bin/javac.exe" (@('--release','8','-encoding','UTF-8','-classpath',$platform,'-d',"$build/classes") + $sources)
Invoke-Build "$jdk/bin/jar.exe" @('cf',"$build/classes.jar",'-C',"$build/classes",'.')
Invoke-Build "$jdk/bin/java.exe" @('-cp',"$sdk/lib/d8.jar",'com.android.tools.r8.D8','--min-api','29','--lib',$platform,'--output',"$build/dex","$build/classes.jar")
Invoke-Build "$sdk/aapt.exe" @('package','-f','-M',"$PSScriptRoot/AndroidManifest.xml",'-S',"$PSScriptRoot/res",'-I',$platform,'-F',"$build/app.apk")
Invoke-Build "$jdk/bin/jar.exe" @('uf',"$build/app.apk",'-C',"$build/dex",'classes.dex')
Invoke-Build "$sdk/zipalign.exe" @('-f','4',"$build/app.apk","$build/aligned.apk")
$apk = Join-Path $PSScriptRoot '../dist/SeMem-Publica-Android.apk'
[IO.Directory]::CreateDirectory((Split-Path $apk)) | Out-Null
if (Test-Path $apk) {
    $backup = "$apk.$(Get-Date -Format yyyyMMdd-HHmmss-ffff).bak"
    Copy-Item -LiteralPath $apk -Destination $backup
    if ((Get-FileHash $backup).Hash -ne (Get-FileHash $apk).Hash) {throw 'Copia no verificada'}
}
$env:SEMEM_DEV_KEY_PASS = $password
try {Invoke-Build "$jdk/bin/java.exe" @('-jar',"$sdk/lib/apksigner.jar",'sign','--ks',"$keys/signing.p12",'--ks-pass','env:SEMEM_DEV_KEY_PASS','--out',$apk,"$build/aligned.apk")} finally {Remove-Item Env:SEMEM_DEV_KEY_PASS}
Invoke-Build "$jdk/bin/java.exe" @('-jar',"$sdk/lib/apksigner.jar",'verify','--verbose',$apk)
Write-Output $apk
