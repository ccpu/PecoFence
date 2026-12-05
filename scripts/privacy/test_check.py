"""Exercise the checker with simulated upstream regressions, without touching the checkout."""
from pathlib import Path
import shutil
import tempfile
import unittest

import check


class UnsafeMergeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        paths = {row[0] for row in check.GATES} | {
            check.POLICY, check.WORKFLOW, "scripts/privacy/workflow.sha256",
            "crates/core/src/lib.rs", "crates/core/src/model.rs",
        }
        for path in paths:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(check.ROOT / path, target)

    def replace(self, path, old, new):
        target = self.root / path
        source = target.read_text(encoding="utf-8")
        self.assertIn(old, source)
        target.write_text(source.replace(old, new), encoding="utf-8")

    def test_current_fork_passes(self):
        self.assertEqual(check.check(self.root), [])

    def test_restored_upstream_workflow_fails(self):
        (self.root / ".github/workflows/release.yml").write_text("on: push\n")
        self.assertTrue(any("may be active" in p for p in check.check(self.root)))

    def test_changed_workflow_permissions_fail(self):
        self.replace(check.WORKFLOW, "contents: read", "contents: write")
        self.assertTrue(any("workflow changed" in p for p in check.check(self.root)))

    def test_removed_transport_gate_fails(self):
        self.replace("crates/platform/src/http.rs", "pecofence_core::privacy::require_network()?;", "")
        self.assertTrue(any("request lost" in p for p in check.check(self.root)))

    def test_enabled_policy_fails(self):
        self.replace(check.POLICY, "pub fn network_allowed() -> bool {\n    false", "pub fn network_allowed() -> bool {\n    true")
        self.assertTrue(any("network_allowed must" in p for p in check.check(self.root)))

    def test_bypassed_network_requirement_fails(self):
        self.replace(check.POLICY, "Err(MESSAGE.into())", "Ok(())")
        self.assertTrue(any("require_network must" in p for p in check.check(self.root)))

    def test_upstream_default_enabled_fails(self):
        self.replace("crates/core/src/model.rs", "usage_stats: false,", "usage_stats: true,")
        self.assertTrue(any("usage_stats must default" in p for p in check.check(self.root)))

    def test_new_transport_outside_the_gated_module_fails(self):
        (self.root / "crates/core/src/new_transport.rs").write_text("use std::net::TcpStream;\n")
        self.assertTrue(any("new networking code" in p for p in check.check(self.root)))


if __name__ == "__main__":
    unittest.main()
