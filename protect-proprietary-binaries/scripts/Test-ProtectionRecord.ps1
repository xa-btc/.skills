[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string] $ProjectRoot,

    [switch] $AllowDraft
)

$ErrorActionPreference = 'Stop'

# Validate manually instead of using Mandatory so a non-interactive host fails fast
# with a clear error rather than blocking on a parameter prompt.
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    throw 'ProjectRoot is required. Usage: Test-ProtectionRecord.ps1 -ProjectRoot <path> [-AllowDraft]'
}

$resolvedRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$recordPath = Join-Path (Join-Path $resolvedRoot 'docs') 'encryption.md'
if (-not (Test-Path -LiteralPath $recordPath -PathType Leaf)) {
    throw "Protection record not found: $recordPath"
}

$content = Get-Content -Raw -LiteralPath $recordPath
if ($null -eq $content) { $content = '' }
# Force an array: a single-line file otherwise unrolls to a String whose indexer returns chars.
$lines = @(Get-Content -LiteralPath $recordPath)
$failures = [System.Collections.Generic.List[string]]::new()

$requiredHeadings = @(
    '# Protection and Encryption Record',
    '## Scope and threat model',
    '## Release profile',
    '## Cryptography design',
    '## Key and secret references',
    '## Rotation ledger',
    '## Compatibility exclusions',
    '## Build and release procedure',
    '## Verification evidence',
    '## Recovery and incident response',
    '## Known limits'
)

foreach ($heading in $requiredHeadings) {
    if (-not $content.Contains($heading)) {
        $failures.Add("Missing required heading: $heading")
    }
}

if (-not $AllowDraft) {
    if ($content -match '(?i)\[fill before release[^\]]*\]') {
        $failures.Add('Draft markers remain: [fill before release...]')
    }
    if ($content -match '(?m)^\| Status \| Draft \|\s*$') {
        $failures.Add('Record status is still Draft')
    }
}

$sensitiveRules = @(
    @{ Name = 'private-key material'; Pattern = '-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----' },
    @{ Name = 'Discord webhook URL'; Pattern = 'https://(?:canary\.|ptb\.)?(?:discord(?:app)?\.com)/api/webhooks/[0-9]+/[A-Za-z0-9._-]+' },
    @{ Name = 'GitHub token'; Pattern = '\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b' },
    @{ Name = 'AWS access-key identifier'; Pattern = '\b(?:AKIA|ASIA)[A-Z0-9]{16}\b' },
    @{ Name = 'JWT-like bearer value'; Pattern = '\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b' },
    @{ Name = 'secret-like assignment'; Pattern = '(?i)^\s*(?:[-*]\s*)?(?:password|passphrase|secret|token|api[ _-]?key|private[ _-]?key|webhook(?:[ _-]?url)?)\s*[:=]\s*(?!<[^>]+>\s*$|\[redacted\]\s*$|none\s*$|n/?a\s*$|not stored\b|vault\b|dpapi\b|credential manager\b|environment variable\b).{8,}$' }
)

for ($index = 0; $index -lt $lines.Count; $index++) {
    foreach ($rule in $sensitiveRules) {
        if ($lines[$index] -match $rule.Pattern) {
            $failures.Add("Possible $($rule.Name) at line $($index + 1); value suppressed")
        }
    }

    if ($lines[$index] -match '^\s*\|') {
        $cells = $lines[$index].Split('|')
        if ($cells.Count -ge 4) {
            $label = $cells[1].Trim().Trim('`')
            $value = $cells[2].Trim().Trim('`')
            $sensitiveLabelPattern = '(?i)^(?:password|passphrase|secret(?: value)?|token|api[ _-]?key|private[ _-]?key|webhook(?:[ _-]?url)?|(?:signing(?:[ _-]+pfx)?|pfx)[ _-]+password|raw[ _-]+(?:dek|kek)|master[ _-]+key|recovery[ _-]+key)$'
            $safeValuePattern = '(?i)^(?:|<[^>]+>|\[redacted\]|\[fill before release[^\]]*\]|none|n/?a|not stored(?:\b.*)?|not configured(?:\b.*)?|not created(?:\b.*)?)$'

            if ($label -match $sensitiveLabelPattern -and $value -notmatch $safeValuePattern) {
                $failures.Add("Possible secret-bearing table cell at line $($index + 1); value suppressed")
            }
        }
    }
}

if ($content -match '\{\{[A-Z0-9_]+\}\}') {
    $failures.Add('Unresolved template token remains')
}

if ($failures.Count -gt 0) {
    # -ErrorAction Continue keeps Write-Error non-terminating under $ErrorActionPreference = 'Stop'
    # so the full failure list is emitted and the documented exit code is returned deterministically.
    Write-Error ("Protection record validation failed:`n- " + ($failures -join "`n- ")) -ErrorAction Continue
    exit 1
}

Write-Output "Protection record validation passed: $recordPath"
if ($AllowDraft) {
    Write-Warning 'Draft markers were allowed; this is not a release-readiness result.'
}
