param([string]$Jdk=$env:JAVA_HOME,[string]$AndroidSdk=$env:ANDROID_SDK_ROOT,[Parameter(Mandatory=$true)][string]$Salida)
$ErrorActionPreference='Stop'
function Run([string]$bin,[string[]]$argv){ & $bin @argv; if($LASTEXITCODE){throw "Error en $bin"} }
$work=Join-Path $env:TEMP ('semem-instrument-'+[guid]::NewGuid())
New-Item -ItemType Directory -Path "$work/main","$work/test","$work/dex" | Out-Null
$build=Join-Path $AndroidSdk 'build-tools/34.0.0'
$api=Join-Path $AndroidSdk 'platforms/android-34/android.jar'
$sources=@(Get-ChildItem "$PSScriptRoot/../src" -Filter '*.java' | ForEach-Object FullName)
Run "$Jdk/bin/javac.exe" (@('--release','8','-encoding','UTF-8','-classpath',$api,'-d',"$work/main")+$sources)
Run "$Jdk/bin/javac.exe" @('--release','8','-encoding','UTF-8','-classpath',"$api;$work/main",'-d',"$work/test","$PSScriptRoot/EnsayoAvisos.java")
Run "$Jdk/bin/jar.exe" @('cf',"$work/test.jar",'-C',"$work/test",'.')
Run "$Jdk/bin/java.exe" @('-cp',"$build/lib/d8.jar",'com.android.tools.r8.D8','--min-api','29','--lib',$api,'--output',"$work/dex","$work/test.jar")
Run "$build/aapt.exe" @('package','-f','-M',"$PSScriptRoot/AndroidManifest.xml",'-I',$api,'-F',"$work/test.apk")
Run "$Jdk/bin/jar.exe" @('uf',"$work/test.apk",'-C',"$work/dex",'classes.dex')
Run "$build/zipalign.exe" @('-f','4',"$work/test.apk","$work/aligned.apk")
$keys=Join-Path $env:LOCALAPPDATA 'SeMem_Pub-Android-dev'
$env:SEMEM_DEV_KEY_PASS=[Net.NetworkCredential]::new('',(Get-Content "$keys/signing.dpapi"|ConvertTo-SecureString)).Password
try{ Run "$Jdk/bin/java.exe" @('-jar',"$build/lib/apksigner.jar",'sign','--ks',"$keys/signing.p12",'--ks-pass','env:SEMEM_DEV_KEY_PASS','--out',$Salida,"$work/aligned.apk") }finally{Remove-Item Env:SEMEM_DEV_KEY_PASS}
