# Local demo launcher (Windows). Asks for the API key with hidden input,
# keeps it only in this window's memory, starts the server and opens Chrome.
Set-Location $PSScriptRoot

if (-not $env:LLM_API_KEY) {
    Write-Host ""
    Write-Host "Paste your Groq API key and press Enter (it stays hidden)."
    Write-Host "Press Enter with nothing to only look at the screens." -ForegroundColor DarkGray
    $secure = Read-Host "Key" -AsSecureString
    $env:LLM_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
}

$env:SEED_DEMO_PATIENTS = "1"

# Open the browser as soon as the server answers.
Start-Job -ScriptBlock {
    for ($i = 0; $i -lt 60; $i++) {
        try { Invoke-WebRequest "http://127.0.0.1:8200/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
    $chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
    if (Test-Path $chrome) { Start-Process $chrome "http://localhost:8200" }
    else { Start-Process "http://localhost:8200" }
} | Out-Null

Write-Host ""
Write-Host "Server: http://localhost:8200   (close this window to stop it)" -ForegroundColor Green
& "$PSScriptRoot\.venv\Scripts\python.exe" -m uvicorn app.main:app --port 8200
