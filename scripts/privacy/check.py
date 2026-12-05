"""Fail an upstream-sync check when fork policy gates or the workflow allowlist drift.

These are review tripwires, not a substitute for reviewing changed native code.
Uses only Python's standard library; never runs the application.
"""
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ".github/workflows/fork-build.yml"
POLICY = "crates/core/src/privacy.rs"

# path, function, required expression, expression it must precede (when applicable)
GATES = (
    ("crates/platform/src/http.rs", "request", "pecofence_core::privacy::require_network()?;", "split_url("),
    ("crates/app/src/settings_host.rs", "create", "!pecofence_core::privacy::webview_allowed()", "user_data_folder("),
    ("crates/app/src/app/settings.rs", "open_settings_beside", "!pecofence_core::privacy::webview_allowed()", "self.query_store_startup("),
    ("crates/app/src/app/settings.rs", "ensure_web_env", "!pecofence_core::privacy::webview_allowed()", "WebEnvironment::create("),
    ("crates/app/src/app/settings.rs", "apply_settings", "pecofence_core::privacy::constrain_settings(&mut new);", "let old"),
    ("crates/core/src/config_store.rs", "into_config", "crate::privacy::constrain_settings(&mut config.settings);", None),
    ("crates/app/src/app/usage.rs", "sync_usage", "pecofence_core::privacy::usage_allowed()", "recorder::start("),
    ("crates/app/src/app/plugins.rs", "plugin_may_run", "pecofence_core::privacy::background_code_allowed()", None),
    ("crates/app/src/app/plugins.rs", "fetch_plugins", "!pecofence_core::privacy::network_allowed()", "self.run_plugin_job("),
    ("crates/app/src/app/updates.rs", "update_edition", "!pecofence_core::privacy::network_allowed()", "pecofence_platform::process::is_packaged("),
    ("crates/app/src/app/migrate.rs", "migrate_tools", "!pecofence_core::privacy::background_code_allowed()", None),
    ("crates/app/src/app/tools.rs", "start_script_with", "!pecofence_core::privacy::background_code_allowed()", "self.state.config.scripts.get("),
    ("crates/app/src/app/light.rs", "start_light", "!pecofence_core::privacy::background_code_allowed()", None),
    ("crates/app/src/app/light_host.rs", "own_names", "!pecofence_core::privacy::network_allowed()", ".to_socket_addrs("),
    ("crates/app/src/app/light_host.rs", "share_of_this_computer", "!pecofence_core::privacy::network_allowed()", ".to_socket_addrs("),
    ("crates/app/src/scripts.rs", "spawn", "!pecofence_core::privacy::background_code_allowed()", "path.is_file("),
    ("crates/app/src/scripts.rs", "run_program", "!pecofence_core::privacy::background_code_allowed()", "PathBuf::from("),
)


def compact(source):
    return re.sub(r"\s+", "", source)


def function(source, name):
    match = re.search(r"\bfn\s+" + re.escape(name) + r"\s*\(", source)
    if not match:
        return ""
    start = source.find("{", match.end())
    depth = 0
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start + 1:index]
    return ""


def check(root=ROOT):
    problems = []

    def read(path):
        try:
            return (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            problems.append(f"{path}: cannot read: {error}")
            return ""

    workflows = root / ".github/workflows"
    active = {p.relative_to(root).as_posix() for p in workflows.iterdir()
              if p.suffix.lower() in (".yml", ".yaml")} if workflows.is_dir() else set()
    if active != {WORKFLOW}:
        problems.append(f"Only {WORKFLOW} may be active; found {sorted(active)}")
    # An upstream merge must not silently change the triggers, permissions or build steps.
    expected = read("scripts/privacy/workflow.sha256").strip()
    actual = hashlib.sha256(read(WORKFLOW).replace("\r\n", "\n").encode()).hexdigest()
    if actual != expected:
        problems.append("Fork workflow changed: review it before updating workflow.sha256")

    policy = read(POLICY).split("#[cfg(test)]", 1)[0]
    for name in ("network_allowed", "usage_allowed", "webview_allowed", "background_code_allowed"):
        if compact(function(policy, name)) != "false":
            problems.append(f"{POLICY}: {name} must always return false")
    expected_network = "if network_allowed() { Ok(()) } else { Err(MESSAGE.into()) }"
    if compact(function(policy, "require_network")) != compact(expected_network):
        problems.append(f"{POLICY}: require_network must enforce the fixed network policy")
    settings = compact(function(policy, "constrain_settings"))
    for field in ("usage_stats", "auto_check_updates", "tools.allow_system"):
        if f"settings.{field}=false;" not in settings:
            problems.append(f"{POLICY}: {field} must be forced off")
    if "pub mod privacy;" not in read("crates/core/src/lib.rs"):
        problems.append("Core privacy policy module is disconnected")

    for path, name, required, before in GATES:
        body = compact(function(read(path), name))
        position = body.find(compact(required))
        if position < 0:
            problems.append(f"{path}: {name} lost its fork policy gate")
        elif before:
            boundary = body.find(compact(before))
            if boundary < 0 or position >= boundary:
                problems.append(f"{path}: {name} must check policy before {before}")

    model = read("crates/core/src/model.rs")
    for field in ("usage_stats", "auto_check_updates"):
        if not re.search(r"#\[serde\(default\)\]\s+pub " + field + r": bool", model):
            problems.append(f"Settings: missing {field} must default to false")
        if not re.search(r"\b" + field + r": false,", model):
            problems.append(f"Settings: {field} must default to false")

    # New transport primitives and browser startup paths need a fresh security review.
    transport = re.compile(r"\b(?:WinHttp\w+|WinInet\w*|InternetOpen\w*|URLDownloadToFile\w*|TcpStream|TcpListener|UdpSocket|ToSocketAddrs|reqwest|ureq)\b")
    browser = re.compile(r"\bEnvironment::(?:new|with_options)\s*\(|CreateCoreWebView2Environment")
    for path in (root / "crates").rglob("*.rs"):
        if path.name.endswith("bindings.rs"):
            continue
        source = path.read_text(encoding="utf-8").split("#[cfg(test)]", 1)[0]
        relative = path.relative_to(root).as_posix()
        if transport.search(source) and relative not in {
            "crates/platform/src/http.rs", "crates/app/src/app/light_host.rs",
        }:
            problems.append(f"Review new networking code: {relative}")
        if browser.search(source) and relative != "crates/app/src/settings_host.rs":
            problems.append(f"Review new browser startup: {relative}")
    return problems


if __name__ == "__main__":
    failures = check()
    for failure in failures:
        print(f"ERROR: {failure}")
    print(f"Fork privacy policy: {len(failures)} problem(s)")
    sys.exit(bool(failures))
