#requires -Version 5.1
# Apply repository-side protections after fork-build.yml has been pushed to main.
# Uses the account already signed into gh. No token is printed or stored here.
[CmdletBinding()]
param(
  [ValidatePattern('^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')]
  [string]$Repository = 'ccpu/PecoFence',
  [switch]$RequireCodeOwnerReview
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-GitHub([string]$Path, [string]$Method = 'GET', $Body = $null) {
  if ($null -ne $Body) {
    $reply = $Body | ConvertTo-Json -Depth 10 | & gh api --method $Method $Path --input -
  } else {
    $reply = & gh api --method $Method $Path
  }
  if ($LASTEXITCODE -ne 0) { throw "GitHub request failed: $Method $Path" }
  if ($reply) { return ($reply -join "`n" | ConvertFrom-Json) }
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw 'Install GitHub CLI and sign in with gh auth login first.' }
$workflows = Invoke-GitHub "repos/$Repository/actions/workflows?per_page=100"
if ($workflows.total_count -gt 100) { throw 'More than 100 workflows: review the workflow list manually.' }
$allowed = @($workflows.workflows | Where-Object { $_.path -eq '.github/workflows/fork-build.yml' })
if ($allowed.Count -ne 1) { throw 'Push fork-build.yml to main before applying these protections.' }

# Do not replace stricter, existing protection settings with this initial setup.
$protectionReply = & gh api --method GET "repos/$Repository/branches/main/protection" --include 2>$null
if ($LASTEXITCODE -eq 0) {
  throw 'Main already has branch protection. Add the two fork checks to that protection instead of replacing it.'
}
if (($protectionReply -join "`n") -notmatch '(?m)^HTTP/\S+ 404\b') {
  throw 'Could not verify existing branch protection; no repository settings were changed.'
}

foreach ($workflow in $workflows.workflows) {
  if ($workflow.path -ne '.github/workflows/fork-build.yml' -and $workflow.state -eq 'active') {
    Invoke-GitHub "repos/$Repository/actions/workflows/$($workflow.id)/disable" 'PUT'
    Write-Output "Disabled $($workflow.path)"
  }
}

# Limit all workflows to the three reviewed, pinned actions used by the fork build.
Invoke-GitHub "repos/$Repository/actions/permissions" 'PUT' @{
  enabled = $true
  allowed_actions = 'selected'
}
Invoke-GitHub "repos/$Repository/actions/permissions/selected-actions" 'PUT' @{
  github_owned_allowed = $false
  verified_allowed = $false
  patterns_allowed = @(
    'actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683',
    'actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065',
    'actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02'
  )
}
Invoke-GitHub "repos/$Repository/actions/permissions/workflow" 'PUT' @{
  default_workflow_permissions = 'read'
  can_approve_pull_request_reviews = $false
}
Invoke-GitHub "repos/$Repository/actions/workflows/$($allowed[0].id)/enable" 'PUT'

# A single maintainer can use PRs plus required checks without approving their own PR.
# Opt into code-owner approval only when another maintainer can review those PRs.
$approvals = 0
if ($RequireCodeOwnerReview) { $approvals = 1 }
Invoke-GitHub "repos/$Repository/branches/main/protection" 'PUT' @{
  required_status_checks = @{
    strict = $true
    contexts = @('Fork privacy policy', 'Windows portable build')
  }
  enforce_admins = $true
  required_pull_request_reviews = @{
    dismiss_stale_reviews = $true
    require_code_owner_reviews = [bool]$RequireCodeOwnerReview
    required_approving_review_count = $approvals
  }
  restrictions = $null
  allow_force_pushes = $false
  allow_deletions = $false
}
Write-Output "Protected main in $Repository; only the fork build is enabled."
Write-Output 'Review upstream merges locally before pushing: new workflow files can run on branch pushes too.'
