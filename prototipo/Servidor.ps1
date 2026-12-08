param(
  [Parameter(Mandatory=$true)][ValidateSet('iniciar','activar-arranque','copiar','restaurar')][string]$Accion,
  [Parameter(Mandatory=$true)][string]$DestinoCopias,
  [string]$Copia
)
$ErrorActionPreference='Stop'
$config = Join-Path $env:LOCALAPPDATA 'SeMem_Pub/config.json'
$programs = Join-Path $env:APPDATA 'Microsoft/Windows/Start Menu/Programs'
$link = Join-Path $programs 'Segunda Memoria (prototipo).lnk'
if (!(Test-Path -LiteralPath $link) -or !(Test-Path -LiteralPath $config)) {throw 'Instala SeMem con la cuenta del servidor.'}
$installed = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$runtime = $installed.TargetPath
$dir = $installed.WorkingDirectory
$dest = [IO.Path]::GetFullPath($DestinoCopias)
if ($Accion -eq 'activar-arranque') {
    # The task resolves the current release via the shortcut after every upgrade.
    $taskName = 'SeMem_Publica_Servidor'
    $stableScript = Join-Path $env:LOCALAPPDATA 'SeMem_Pub/Servidor.ps1'
    if ($PSCommandPath -ne $stableScript) { Copy-Item -LiteralPath $PSCommandPath -Destination $stableScript -Force }
    $arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -Accion iniciar -DestinoCopias "{1}"' -f $stableScript,$dest
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 2)
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name
    $cred=Get-Credential -UserName $identity -Message 'Cuenta dedicada que instaló SeMem. Windows usará esta cuenta al arrancar.'
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -User $identity -Password $cred.GetNetworkCredential().Password -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
} elseif ($Accion -eq 'iniciar') {
    & $runtime (Join-Path $dir 'app.py') --config $config --no-browser --servidor --copias $dest
    exit $LASTEXITCODE
} elseif ($Accion -eq 'copiar') {
    & $runtime (Join-Path $dir 'servidor.py') copiar --config $config --destino $dest
    exit $LASTEXITCODE
} else {
    if (!$Copia) {throw 'Indica la carpeta de la copia en -Copia.'}
    & $runtime (Join-Path $dir 'servidor.py') restaurar --config $config --destino $dest --copia $Copia
    exit $LASTEXITCODE
}
