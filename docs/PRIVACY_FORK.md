# Offline privacy fork

This fork blocks application networking and does not start WebView2, plugins or
background scripts. Native desktop fences, folder fences, sorting, Peek, notes,
clocks and the local CLI remain available. Settings and the smart-fence graphical
editor are unavailable; use `pecofence-cli` or edit the configuration while the app
is closed. See the [CLI reference](CLI.md).

## Enforcement

The fixed policy is in [`privacy.rs`](../crates/core/src/privacy.rs). There is no
environment variable, Cargo feature, command-line flag or saved preference that
turns these restrictions off.

| Boundary | Restriction |
|---|---|
| Usage statistics | Recording is refused, even when an old config enables it. The normal disabled-statistics path deletes the local usage queue and installation ID. Already-uploaded reports are not deleted remotely. |
| HTTP | All WinHTTP entry points fail before name resolution, proxy discovery or a connection, including requests to localhost and the LAN. |
| Updates and plugin store | Background checks and catalogue fetching are disabled. The transport gate also blocks direct download requests. |
| WebView2 | Environment creation is refused before creating its profile or starting browser processes. This also disables web plugins and browser-based feedback uploads. |
| Plugins and scripts | Lightweight plugins and script fences cannot start. External script/program spawning is refused separately. Existing native notes and clocks are not migrated into downloaded plugins. |
| Configuration | Loading, importing and applying settings forces `usageStats`, `autoCheckUpdates` and `tools.allowSystem` off. |

Upstream implementation code is retained behind the gates to reduce merge
conflicts. Most changed upstream functions have only an early policy check.
New policy, maintenance scripts and this document are fork-owned files.

The app still integrates with Windows Explorer, opens files/programs you request,
and can browse folders you select. Windows, shell extensions, network shares and
programs you open have their own network behavior. This is an application-level
policy, not an OS firewall or proof that the whole computer is offline. Use a VM
with networking disabled when you need that stronger boundary. No runtime packet
capture is claimed by the source checks.

## CI artifacts

[`fork-build.yml`](../.github/workflows/fork-build.yml) is the only permitted
workflow. It runs on main pushes, pull requests and manual dispatch. It checks
fork policy, formatting, Clippy, workspace tests and translations, then builds
the Windows app, watchdog and CLI and uploads a portable ZIP plus SHA-256 checksum.
The artifact name includes `offline` and the source commit; retention is 14 days.
It does not publish releases, deploy a website or update winget.

The workflow has a read-only token, does not persist checkout credentials, and
pins its three actions by commit. Building needs internet access to retrieve
public dependencies; this does not enable networking in the resulting app.
The ZIP includes this document as `PRIVACY_FORK.md`.

## Repository protections

File changes alone cannot protect GitHub repository settings. A check in one
workflow cannot stop another workflow starting on the same push. In particular,
review an upstream merge before pushing even its temporary branch.

After the fork workflow is present on main, the repository owner can run
[`protect-github.ps1`](../scripts/privacy/protect-github.ps1) using GitHub CLI
signed into the fork owner's account. Review this script before running it. It:

- Disables every existing workflow except `fork-build.yml` at GitHub's server.
- Allows only the three pinned actions used by the fork build.
- Sets default workflow tokens to read-only and denies Actions PR approval.
- Requires pull requests and both `Fork privacy policy` and `Windows portable build`
  checks on main, including for administrators; disallows force pushes/deletion.

It makes immediate repository configuration changes, not a PR. The default permits
zero approving reviews so a single maintainer can merge their own checked PR.
`-RequireCodeOwnerReview` requires one code-owner approval and needs a second
maintainer: authors cannot approve their own PRs. [`CODEOWNERS`](../.github/CODEOWNERS)
alone does not enforce review. The script refuses to replace existing classic
branch protection; add the two fork checks to that protection manually instead.
If a request fails, the script stops and earlier changes remain applied.

Direct settings links: [Actions](https://github.com/ccpu/PecoFence/settings/actions),
[branch protection](https://github.com/ccpu/PecoFence/settings/branches),
[workflows and artifacts](https://github.com/ccpu/PecoFence/actions).

GitHub documents [workflow disabling](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)
and [required checks and reviews](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
Disabling known workflows and restricting actions are additional barriers; a new
workflow with inline commands still needs review. Neither CODEOWNERS nor a policy
checker prevents an administrator deliberately changing or bypassing the policy.

## Upstream updates

Use a local sync branch and an ordinary merge from `upstream/main`. Keep the
merge uncommitted until conflicts and privacy checks have been reviewed. Do not
use GitHub's direct Sync fork merge into main or automatically merge upstream.

The fork owns all of `.github/`, `scripts/privacy/` and `crates/core/src/privacy.rs`.
After merging locally, restore those paths from the pre-merge fork commit. For a
merge started from a clean fork main, `HEAD` still names that pre-merge commit:

```powershell
git fetch upstream
git switch -c sync/upstream-review
git merge --no-commit --no-ff upstream/main
git restore --source=HEAD --staged --worktree -- .github scripts/privacy crates/core/src/privacy.rs
```

Resolve any remaining source conflicts and inspect upstream changes. Preserve
policy calls in the small set of changed upstream functions. Run the following
before committing or pushing the branch, then open a PR into the fork's main:

```powershell
python scripts/privacy/check.py
python -m unittest discover -s scripts/privacy -p 'test_*.py'
cargo fmt --all -- --check
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo test --locked --workspace
```

The Python checker rejects extra workflows, changes to the reviewed workflow,
missing policy calls, enabled defaults and new Rust networking/browser entry
points outside reviewed files. Its tests simulate unsafe upstream merges in
temporary directories. `scripts/privacy/test-protect-github.ps1` tests the GitHub
helper with a fake CLI; it makes no API requests. These are regression tripwires, not a full Rust parser or
a security proof. Review newly added code, native dependencies and subprocesses.

For an intentional fork workflow change, review its triggers, permissions and
commands, update `scripts/privacy/workflow.sha256` with the SHA-256 of its UTF-8
text using LF line endings, and update the action allowlist in the protection
script when necessary. Never refresh the hash just to silence an upstream merge.

Three retained upstream HTTP transport tests are ignored because they expect
successful network requests; the fork adds an active regression test verifying
that every public HTTP entry point refuses without connecting.
