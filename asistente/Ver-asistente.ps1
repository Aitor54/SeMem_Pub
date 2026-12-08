param([string]$CaptureDirectory, [switch]$Install)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms

[xml]$layout = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Asistente.xaml'))
$reader = New-Object System.Xml.XmlNodeReader $layout
try { $window = [Windows.Markup.XamlReader]::Load($reader) }
finally { $reader.Close() }

$controls = @{}
foreach ($name in @(
    'Surface', 'Page0', 'Page1', 'Page2', 'Page3', 'Step0', 'Step1', 'Step2', 'Step3',
    'DefaultFolder', 'DefaultPath', 'CustomFolder', 'CustomPath', 'Browse', 'Manual', 'Xiaomi',
    'Mobile', 'Sample', 'Language', 'SummaryPath', 'SummarySource', 'SummarySample', 'SummaryLanguage',
    'Edition', 'ReviewHint', 'InstallStatus',
    'Cancel', 'Back', 'Next'
)) {
    $controls[$name] = $window.FindName($name)
    if ($null -eq $controls[$name]) { throw "Missing control: $name" }
}

$controls.DefaultPath.Text = '%LOCALAPPDATA%\SeMem_Pub\Datos'
$wizard = @{ Step = 0; Installed = $false }
$brush = New-Object Windows.Media.BrushConverter
$highlight = $brush.ConvertFromString('#2A5D50')
$selected = $brush.ConvertFromString('#FFFFFF')
$unselected = $brush.ConvertFromString('#D0E0D9')

function Update-NextButton {
    $controls.Next.IsEnabled = $wizard.Step -ne 0 -or $controls.DefaultFolder.IsChecked -or
        $controls.CustomPath.Text.Trim() -match '^(?:[a-zA-Z]:[\\/]|\\\\[^\\]+\\[^\\]+)'
}

function Show-Step([int]$index) {
    $wizard.Step = $index
    for ($i = 0; $i -lt 4; $i++) {
        $page = $controls["Page$i"]
        $step = $controls["Step$i"]
        if ($i -eq $index) {
            $page.Visibility = 'Visible'
            $step.Background = $highlight
            $step.Child.Foreground = $selected
            $step.Child.FontWeight = 'SemiBold'
        } else {
            $page.Visibility = 'Collapsed'
            $step.Background = [Windows.Media.Brushes]::Transparent
            $step.Child.Foreground = $unselected
            $step.Child.FontWeight = 'Normal'
        }
    }
    $controls.Back.Visibility = if ($index -eq 0) { 'Collapsed' } else { 'Visible' }
    $controls.Next.Content = if ($index -ne 3) { 'Continuar' } elseif ($Install) { 'Instalar' } else { 'Terminar vista previa' }
    if ($index -eq 3) {
        $controls.SummaryPath.Text = if ($controls.DefaultFolder.IsChecked) {
            $controls.DefaultPath.Text
        } else { $controls.CustomPath.Text.Trim() }
        $controls.SummarySource.Text = if ($controls.Xiaomi.IsChecked) { $controls.Xiaomi.Tag } else { 'Archivos del PC' }
        $controls.SummarySample.Text = if ($controls.Sample.IsChecked) { 'Ofrecer el ejemplo' } else { 'Omitir el ejemplo' }
        $controls.SummaryLanguage.Text = 'IA local / ' + $controls.Language.SelectedItem.Content
        if ($controls.Mobile.IsChecked) { $controls.SummaryLanguage.Text += ' · Tailscale' }
    }
    Update-NextButton
}

function Install-Selection {
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = Join-Path $PSScriptRoot 'payload\runtime\python.exe'
    $start.Arguments = '"' + (Join-Path $PSScriptRoot 'instalar.py') + '" --quiet --no-launch --from-wizard'
    $start.WorkingDirectory = $PSScriptRoot
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.EnvironmentVariables['SEMEM_INSTALL_DATA_DIR'] = if ($controls.CustomFolder.IsChecked) {
        $controls.CustomPath.Text.Trim()
    } else { Join-Path $env:LOCALAPPDATA 'SeMem_Pub\Datos' }
    $start.EnvironmentVariables['SEMEM_INSTALL_MOBILE'] = if ($controls.Mobile.IsChecked) { '1' } else { '0' }
    $start.EnvironmentVariables['SEMEM_INSTALL_LANGUAGE'] = if ($controls.Language.SelectedIndex -eq 1) { 'es' } else { 'auto' }
    $start.EnvironmentVariables['SEMEM_INSTALL_SOURCE'] = if ($controls.Xiaomi.IsChecked) { 'xiaomi' } else { 'manual' }
    $start.EnvironmentVariables['SEMEM_INSTALL_OFFER_SAMPLE'] = if ($controls.Sample.IsChecked) { '1' } else { '0' }

    $controls.InstallStatus.Text = 'Instalando en tu perfil de Windows...'
    $controls.Next.IsEnabled = $false
    $controls.Back.IsEnabled = $false
    if (-not $CaptureDirectory) {
        $window.Dispatcher.Invoke([Windows.Threading.DispatcherPriority]::Render, [Action]{})
    }
    $process = [System.Diagnostics.Process]::Start($start)
    try {
        $standardOutput = $process.StandardOutput.ReadToEndAsync()
        $standardError = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        [void]$standardOutput.Result
        if ($process.ExitCode -ne 0) { throw $standardError.Result.Trim() }
    } finally { $process.Dispose() }

    $wizard.Installed = $true
    $controls.InstallStatus.Text = $controls.InstallStatus.Tag
    $controls.Back.Visibility = 'Collapsed'
    $controls.Cancel.Visibility = 'Collapsed'
    $controls.Next.Content = 'Cerrar'
    $controls.Next.IsEnabled = $true
}

$controls.DefaultFolder.Add_Checked({
    $controls.CustomPath.IsEnabled = $false
    $controls.Browse.IsEnabled = $false
    Update-NextButton
})
$controls.CustomFolder.Add_Checked({
    $controls.CustomPath.IsEnabled = $true
    $controls.Browse.IsEnabled = $true
    Update-NextButton
})
$controls.CustomPath.Add_TextChanged({ Update-NextButton })
$controls.Browse.Add_Click({
    $picker = New-Object System.Windows.Forms.FolderBrowserDialog
    try {
        $picker.Description = 'Carpeta donde se guardaran las grabaciones'
        $picker.ShowNewFolderButton = $true
        if ($picker.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            $controls.CustomPath.Text = $picker.SelectedPath
        }
    } finally { $picker.Dispose() }
})
$controls.Back.Add_Click({ if ($wizard.Step -gt 0) { Show-Step ($wizard.Step - 1) } })
$controls.Next.Add_Click({
    if ($wizard.Step -lt 3) { Show-Step ($wizard.Step + 1) }
    elseif ($Install -and -not $wizard.Installed) {
        try { Install-Selection }
        catch {
            if ($CaptureDirectory) { throw }
            $controls.InstallStatus.Text = $_.Exception.Message
            $controls.Next.IsEnabled = $true
            $controls.Back.IsEnabled = $true
        }
    }
    else { $window.Close() }
})
$controls.Cancel.Add_Click({ $window.Close() })

if ($Install) {
    $controls.Edition.Text = 'Instalador 0.10.0'
    $controls.ReviewHint.Text = $controls.ReviewHint.Tag
    $recommended = Join-Path $env:LOCALAPPDATA 'SeMem_Pub\Datos'
    $controls.DefaultPath.Text = $recommended
    $currentConfig = Join-Path $env:LOCALAPPDATA 'SeMem_Pub\config.json'
    if (Test-Path -LiteralPath $currentConfig) {
        $settings = [System.IO.File]::ReadAllText($currentConfig) | ConvertFrom-Json
        if ($settings.data_dir -and $settings.data_dir -ne $recommended) {
            $controls.CustomPath.Text = $settings.data_dir
            $controls.CustomFolder.IsChecked = $true
        }
        $controls.Mobile.IsChecked = $settings.mobile -eq $true
        $controls.Xiaomi.IsChecked = $settings.source -eq 'xiaomi'
        $controls.Manual.IsChecked = -not $controls.Xiaomi.IsChecked
        $controls.Sample.IsChecked = $settings.offer_sample -eq $true
        $controls.Language.SelectedIndex = if ($settings.language -eq 'es') { 1 } else { 0 }
    }
}

function Invoke-Click($button) {
    if (-not $button.IsEnabled) { throw 'Expected an enabled button.' }
    $button.RaiseEvent((New-Object Windows.RoutedEventArgs ([Windows.Controls.Button]::ClickEvent)))
}

function Save-Screen([string]$fileName) {
    $surface = $controls.Surface
    $surface.Measure((New-Object Windows.Size 940, 590))
    $surface.Arrange((New-Object Windows.Rect 0, 0, 940, 590))
    $surface.UpdateLayout()
    $image = New-Object Windows.Media.Imaging.RenderTargetBitmap 940, 590, 96, 96, ([Windows.Media.PixelFormats]::Pbgra32)
    $image.Render($surface)
    $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($image))
    $stream = [System.IO.File]::Open((Join-Path $CaptureDirectory $fileName), 'Create')
    try { $encoder.Save($stream) }
    finally { $stream.Dispose() }
}

Show-Step 0
if ($CaptureDirectory) {
    $CaptureDirectory = [System.IO.Path]::GetFullPath($CaptureDirectory)
    [void][System.IO.Directory]::CreateDirectory($CaptureDirectory)
    $controls.CustomFolder.IsChecked = $true
    if ($controls.Next.IsEnabled -or -not $controls.Browse.IsEnabled) { throw 'Unexpected folder validation.' }
    $controls.CustomPath.Text = 'C:\Grabaciones de prueba'
    if (-not $controls.Next.IsEnabled) { throw 'The wizard rejected an absolute path.' }
    $controls.DefaultFolder.IsChecked = $true
    $controls.CustomPath.Clear()
    Save-Screen '01-carpeta.png'
    Invoke-Click $controls.Next
    Save-Screen '02-grabaciones.png'
    $controls.Xiaomi.IsChecked = $true
    $controls.Sample.IsChecked = $true
    Invoke-Click $controls.Next
    $controls.Language.SelectedIndex = 1
    Save-Screen '03-transcripcion.png'
    Invoke-Click $controls.Next
    if ($controls.SummaryPath.Text -ne $controls.DefaultPath.Text -or
        $controls.SummarySource.Text -notmatch 'Xiaomi' -or
        $controls.SummarySample.Text -ne 'Ofrecer el ejemplo' -or
        $controls.SummaryLanguage.Text -ne ('IA local / ' + $controls.Language.SelectedItem.Content)) {
        throw 'Selections were not carried into the summary.'
    }
    Save-Screen '04-revision.png'
    Invoke-Click $controls.Back
    if ($controls.Language.SelectedIndex -ne 1 -or $wizard.Step -ne 2) { throw 'Back lost the language selection.' }
    if ($Install) {
        Invoke-Click $controls.Next
        Invoke-Click $controls.Next
        if (-not $wizard.Installed) { throw 'The packaged wizard did not install the application.' }
    }
    Write-Output 'Wizard navigation, data-path validation and review verified.'
} else {
    [void]$window.ShowDialog()
}
