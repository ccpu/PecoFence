# No real GitHub CLI requests: the gh function captures and answers every call.
$ErrorActionPreference = 'Stop'
$global:privacyMockCalls = [System.Collections.Generic.List[object]]::new()
$global:privacyMockMissing = $false
$global:privacyMockProtected = $false
function global:gh {
  $arguments = @($args)
  $method = $arguments[2]
  $path = $arguments[3]
  $body = @($input) -join "`n"
  $global:LASTEXITCODE = 0
  $global:privacyMockCalls.Add([pscustomobject]@{ Method = $method; Path = $path; Body = $body })
  if ($method -eq 'GET') {
    if ($path -eq 'repos/ccpu/PecoFence/branches/main/protection') {
      if ($global:privacyMockProtected) { return '{}' }
      $global:LASTEXITCODE = 1
      return 'HTTP/2.0 404 Not Found'
    }
    if ($global:privacyMockMissing) { return '{"total_count":0,"workflows":[]}' }
    return '{"total_count":3,"workflows":[{"id":10,"path":".github/workflows/fork-build.yml","state":"disabled_manually"},{"id":11,"path":".github/workflows/release.yml","state":"active"},{"id":12,"path":".github/workflows/website.yml","state":"active"}]}'
  }
}

& "$PSScriptRoot/protect-github.ps1"
if ($global:privacyMockCalls.Count -ne 9) { throw "Unexpected API calls: $($global:privacyMockCalls.Count)" }
foreach ($id in @(11, 12)) {
  if (-not ($global:privacyMockCalls | Where-Object Path -eq "repos/ccpu/PecoFence/actions/workflows/$id/disable")) { throw "Did not disable workflow $id" }
}
$protection = ($global:privacyMockCalls | Where-Object Path -eq 'repos/ccpu/PecoFence/branches/main/protection' | Where-Object Method -eq 'PUT').Body | ConvertFrom-Json
if (-not $protection.enforce_admins -or -not $protection.required_status_checks.strict) { throw 'Incomplete branch protection' }
if (($protection.required_status_checks.contexts -join ',') -ne 'Fork privacy policy,Windows portable build') { throw 'Wrong required checks' }
if ($protection.required_pull_request_reviews.required_approving_review_count -ne 0) { throw 'Single maintainer would be locked out' }
$actions = ($global:privacyMockCalls | Where-Object Path -eq 'repos/ccpu/PecoFence/actions/permissions/selected-actions').Body | ConvertFrom-Json
if ($actions.github_owned_allowed -or $actions.verified_allowed -or $actions.patterns_allowed.Count -ne 3) { throw 'Wrong action allowlist' }
if (@($actions.patterns_allowed | Where-Object { $_ -notmatch '@[0-9a-f]{40}$' }).Count) { throw 'Action is not pinned' }

$global:privacyMockCalls.Clear()
& "$PSScriptRoot/protect-github.ps1" -RequireCodeOwnerReview
$protection = ($global:privacyMockCalls | Where-Object Path -eq 'repos/ccpu/PecoFence/branches/main/protection' | Where-Object Method -eq 'PUT').Body | ConvertFrom-Json
if (-not $protection.required_pull_request_reviews.require_code_owner_reviews -or $protection.required_pull_request_reviews.required_approving_review_count -ne 1) { throw 'Incomplete code-owner mode' }

foreach ($reason in @('missing build', 'existing protection')) {
  $global:privacyMockCalls.Clear()
  $global:privacyMockMissing = $reason -eq 'missing build'
  $global:privacyMockProtected = $reason -eq 'existing protection'
  $failed = $false
  try { & "$PSScriptRoot/protect-github.ps1" } catch { $failed = $true }
  if (-not $failed -or @($global:privacyMockCalls | Where-Object Method -ne 'GET').Count) { throw "$reason must fail before any write" }
}
Write-Output 'Mocked GitHub protection checks: PASS (no real API requests)'
