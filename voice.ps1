param([string]$TextFile,[string]$OutputFile)
$ErrorActionPreference='Stop'
$voice=New-Object -ComObject SAPI.SpVoice
$token=$voice.GetVoices() | Where-Object {$_.GetDescription() -like '*Huihui*'} | Select-Object -First 1
if (!$token) { throw 'Microsoft Huihui is not installed.' }
$voice.Voice=$token
$voice.Rate=0
$stream=New-Object -ComObject SAPI.SpFileStream
$stream.Open($OutputFile,3,$false)
try {
    $voice.AudioOutputStream=$stream
    [void]$voice.Speak([IO.File]::ReadAllText($TextFile,[Text.Encoding]::UTF8),16)
} finally {
    $stream.Close()
}
