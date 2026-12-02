import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


SCRIPT = Path(__file__).resolve().parents[1] / "strip-private-registry-lockfile-entries.py"


class StripPrivateRegistryLockfileEntriesTest(unittest.TestCase):
    def test_removes_private_stanzas_from_yarn_lockfile(self):
        lockfile = '''"@proton-meet/proton-meet-core@npm:^1.0.0":\n  version: 1.0.0\n  resolution: "@proton-meet/proton-meet-core@npm:1.0.0"\n\n"@proton-docs/docs-editor@npm:^0.6.1":\n  version: 0.6.1\n  resolution: "@proton-docs/docs-editor@npm:0.6.1"\n\n"@protontech/mail-html-to-text-fast-wasm@npm:^0.1.2":\n  version: 0.1.2\n  resolution: "@protontech/mail-html-to-text-fast-wasm@npm:0.1.2"\n\n"public-dep@npm:^1.0.0":\n  version: 1.0.0\n  resolution: "public-dep@npm:1.0.0"\n'''
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "yarn.lock"
            output = Path(temp_dir) / "yarn-public.lock"
            source.write_text(lockfile, encoding="utf-8")

            subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(output)],
                check=True,
                capture_output=True,
                text=True,
            )

            cleaned = output.read_text(encoding="utf-8")

        self.assertNotIn("@proton-meet/proton-meet-core", cleaned)
        self.assertNotIn("@proton-docs/docs-editor", cleaned)
        self.assertNotIn("@protontech/mail-html-to-text-fast-wasm", cleaned)
        self.assertIn("public-dep@npm:^1.0.0", cleaned)

    def test_removes_private_packages_from_pnpm_lockfile(self):
        lockfile = """lockfileVersion: '9.0'
settings:
  autoInstallPeers: true
---
lockfileVersion: '9.0'
importers:
  applications/pass:
    dependencies:
      "@proton-meet/proton-meet-core":
        specifier: ^1.3.14
        version: 1.3.14
      "@proton-docs/docs-editor":
        specifier: 0.6.1
        version: 0.6.1
      "@protontech/mail-html-to-text-fast-wasm":
        specifier: 0.1.2
        version: 0.1.2
      private-mirror:
        specifier: ^1.0.0
        version: 1.0.0
      public-dep:
        specifier: ^1.0.0
        version: 1.0.0
packages:
  "@proton-meet/proton-meet-core@1.3.14":
    resolution:
      integrity: sha256-private-meet
  "@proton/proton-foundation-search@2.0.0":
    resolution:
      integrity: sha256-private-search
  "@proton-docs/docs-editor@0.6.1":
    resolution:
      integrity: sha256-private-docs-editor
  "@protontech/mail-html-to-text-fast-wasm@0.1.2":
    resolution:
      integrity: sha512-private-mail-html
  "@tpe/loki-client@0.2.1":
    resolution:
      integrity: sha1-private-tpe
      tarball: https://gitlab.protontech.ch/api/v4/projects/4357/packages/npm/loki-client.tgz
  "private-mirror@1.0.0":
    resolution:
      integrity: sha512-private-mirror
      tarball: https://nexus.protontech.ch/repository/private-npm/private-mirror.tgz
  "public-dep@1.0.0":
    resolution:
      integrity: sha512-public
snapshots:
  "@proton-meet/proton-meet-core@1.3.14": {}
  "@proton-docs/docs-editor@0.6.1": {}
  "@protontech/mail-html-to-text-fast-wasm@0.1.2": {}
  private-mirror@1.0.0: {}
  public-dep@1.0.0: {}
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "pnpm-lock.yaml"
            output = Path(temp_dir) / "pnpm-public-lock.yaml"
            source.write_text(lockfile, encoding="utf-8")

            subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(output)],
                check=True,
                capture_output=True,
                text=True,
            )

            documents = list(yaml.safe_load_all(output.read_text(encoding="utf-8")))
            lockfile = documents[-1]
            packages = lockfile["packages"]

        self.assertEqual(set(packages), {"public-dep@1.0.0"})
        self.assertEqual(set(lockfile["snapshots"]), {"public-dep@1.0.0"})
        self.assertEqual(
            set(lockfile["importers"]["applications/pass"]["dependencies"]),
            {"public-dep"},
        )


if __name__ == "__main__":
    unittest.main()
