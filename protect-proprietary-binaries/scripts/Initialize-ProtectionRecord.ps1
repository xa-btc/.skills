[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string] $ProjectRoot,

    [Parameter(Position = 1)]
    [string] $ProjectName
)

$ErrorActionPreference = 'Stop'

# Validate manually instead of using Mandatory so a non-interactive host fails fast
# with a clear error rather than blocking on a parameter prompt.
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    throw 'ProjectRoot is required. Usage: Initialize-ProtectionRecord.ps1 -ProjectRoot <path> [-ProjectName <name>]'
}

$resolvedRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
if (-not (Test-Path -LiteralPath $resolvedRoot -PathType Container)) {
    throw "ProjectRoot is not a directory: $resolvedRoot"
}

if ([string]::IsNullOrWhiteSpace($ProjectName)) {
    $ProjectName = [System.IO.Path]::GetFileName(
        $resolvedRoot.TrimEnd(
            [System.IO.Path]::DirectorySeparatorChar,
            [System.IO.Path]::AltDirectorySeparatorChar
        )
    )
}

$templatePath = (Resolve-Path -LiteralPath (
    Join-Path $PSScriptRoot '..\assets\encryption.md.template'
)).Path
$docsPath = Join-Path $resolvedRoot 'docs'
$targetPath = Join-Path $docsPath 'encryption.md'

if (Test-Path -LiteralPath $targetPath) {
    throw "Refusing to overwrite existing protection record: $targetPath"
}

if (-not (Test-Path -LiteralPath $docsPath -PathType Container)) {
    [void](New-Item -ItemType Directory -Path $docsPath)
}

$content = Get-Content -Raw -LiteralPath $templatePath
$content = $content.Replace('{{PROJECT_NAME}}', $ProjectName)
$content = $content.Replace('{{RECORD_ID}}', [guid]::NewGuid().ToString('D'))
$content = $content.Replace('{{CREATED_UTC}}', [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ'))

$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($targetPath, $content, $utf8NoBom)

Write-Output "Created non-secret protection record: $targetPath"
Write-Output 'Complete every draft marker before a protected release.'
