param([Parameter(Mandatory=$true)][string]$ImagePath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($operation, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait()
    return $task.Result
}
$stream = $null
$bitmap = $null
try {
    $profile = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    $engines = @()
    if ($null -ne $profile) { $engines += $profile }
    $installed = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    $chinese = @($installed | Where-Object { $_.LanguageTag -match '^zh(?:-|$)' } |
        Sort-Object @{Expression={ if ($_.LanguageTag -match 'Hant|TW|HK|MO') { 0 } else { 1 } }})
    # Try installed Chinese readers as well as the profile reader, without changing Windows settings.
    foreach ($lang in $chinese) {
        if ($engines.Count -ge 3) { break }
        try {
            $extra = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
            if ($null -ne $extra -and $extra.RecognizerLanguage.LanguageTag -notin @($engines | ForEach-Object { $_.RecognizerLanguage.LanguageTag })) {
                $engines += $extra
            }
        } catch { continue }
    }
    if ($engines.Count -eq 0) { throw 'No OCR language installed' }
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $candidates = @()
    foreach ($engine in $engines) {
        try {
            $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $text = ($result.Lines | ForEach-Object { $_.Text }) -join "`n"
            if ($text) { $candidates += $text }
        } catch { continue }
    }
    [Console]::WriteLine((ConvertTo-Json -InputObject @($candidates) -Compress))
} finally {
    if ($bitmap) { $bitmap.Dispose() }
    if ($stream) { $stream.Dispose() }
}
