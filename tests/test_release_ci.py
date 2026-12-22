"""Offline tests for release assembly, cryptographic gates and workflow wiring."""
from __future__ import annotations

import configparser
from fnmatch import fnmatchcase
import gzip
import hashlib
import lzma
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from scripts import assemble_release as assembly
from scripts import build_all_drivers as build
from scripts import verify_release_package as verify
from scripts.release_signing import ROOT, Signer

try:
    import yaml
except ImportError:
    yaml = None


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)


class Catalog(Scratch):
    def setUp(self):
        super().setUp()
        # Only the test fixture may generate a disposable key pair.
        cert = self.work / "cert"
        cert.mkdir()
        pem = cert / "winsheng_test.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-sha256", "-subj", "/CN=Catalog test fixture", "-addext", "basicConstraints=CA:FALSE",
            "-addext", "keyUsage=digitalSignature", "-addext", "extendedKeyUsage=codeSigning",
            "-keyout", cert / "winsheng_test.key", "-out", pem,
        ], check=True, stderr=subprocess.PIPE)
        der = subprocess.check_output(["openssl", "x509", "-in", pem, "-outform", "DER"])
        with self.assertRaisesRegex(ValueError, "pinned project certificate"):
            Signer(cert)
        with patch.object(verify, "CANONICAL_TEST_CERT_SHA256", hashlib.sha256(der).hexdigest()):
            self.signer = Signer(cert)
        self.package = self.work / "FpcFingerprint"
        self.package.mkdir()
        self.helper = self.package / "reload_driver.bat"
        self.helper.write_bytes(b"@echo off\r\n")
        (self.package / "WinShengFpc.inf").write_bytes(b"[Version]\r\n")
        self.cat = self.package / "WinShengFpc.cat"
        self.signer.catalog(self.package)
        self.assertIsNone(self.verify())

    def verify(self):
        return verify.verify_pkcs7_catalog(self.cat, self.signer.sha256)

    def test_modified_helper_and_membership(self):
        data = self.helper.read_bytes()
        self.helper.write_bytes(data + b"REM edited")
        self.assertRegex(self.verify(), "reload_driver.bat.*mismatch")
        self.helper.unlink()
        self.assertIn("stale", self.verify())
        self.helper.write_bytes(data)
        (self.package / "new.ps1").write_bytes(data)
        self.assertIn("missing catalog hashes", self.verify())
        self.signer.catalog(self.package)
        self.assertIsNone(self.verify())  # Equal hashes, distinct filenames.

    def test_signature_and_pin(self):
        self.assertIn("certificate", verify.verify_pkcs7_catalog(self.cat, "0" * 64))
        data = self.cat.read_bytes()
        self.cat.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        self.assertIn("signature verification failed", self.verify())
        self.cat.write_bytes(data[:-1])
        self.assertIn("DER", self.verify())

    def test_each_subject_digest(self):
        original = self.cat.read_bytes()
        for algorithm in (hashlib.sha1, hashlib.sha256):
            digest = algorithm(self.helper.read_bytes()).digest()
            self.cat.write_bytes(original.replace(digest, digest[:-1] + bytes([digest[-1] ^ 1]), 1))
            self.assertRegex(self.verify(), "reload_driver.bat.*mismatch")


class Packaging(Scratch):
    def base(self, extra=None):
        archive = self.work / "base.zip"
        files = {assembly.PRESENT: b"monitor", "compat/a": b"compat", "esp_files/b": b"esp",
                 "firmware/c": b"firmware", "drivers/QcomWcn7850Wifi/d": b"wifi",
                 "firmware/fpcsheng.elf": b"stale", "tools/WinShengGptFix.exe": b"old",
                 "drivers/FpcFingerprint/WinShengFpc.sys": b"old",
                 "drivers/FpcFingerprint/unlisted.ps1": b"unlisted",
                 "drivers/Adreno740/Adreno740.sys": b"old", "firmware/._meta": b"junk"}
        files.update({assembly.FPC + name: b"helper" for name in assembly.FPC_STATIC})
        files.update({name: b"uefi" for name in assembly.UEFI})
        files.update(extra or {})
        prefix = assembly.PREFIX + "/dist/"
        with zipfile.ZipFile(archive, "w") as z:
            sums = []
            for name, data in files.items():
                z.writestr(prefix + name, data)
                sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
            z.writestr(prefix + "SHA256SUMS.txt", "\n".join(sums))
        return archive

    def test_static_allowlist_and_uefi(self):
        for use_base in (True, False):
            dst = self.work / str(use_base)
            assembly.seed(self.base(), dst, use_base)
            for name in assembly.UEFI:
                self.assertEqual((dst / name).exists(), use_base)
            self.assertEqual({p.name for p in (dst / assembly.FPC).iterdir()}, set(assembly.FPC_STATIC))
            self.assertFalse((dst / "drivers/Adreno740").exists())
            self.assertFalse((dst / "tools/WinShengGptFix.exe").exists())
            self.assertEqual([p.name for p in (dst / "firmware").iterdir()], ["c"])

    def test_legacy_firmware_requires_feedback(self):
        fd = lzma.compress(b"legacy firmware without CPU feedback", format=lzma.FORMAT_ALONE,
                           filters=[{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24}])
        (self.work / verify.REQUIRED_UEFI_FDS[0]).write_bytes(fd)
        (self.work / verify.REQUIRED_UEFI_IMGS[0]).write_bytes(bytes(4096) + gzip.compress(fd))
        with self.assertRaisesRegex(ValueError, r"SILICIUM_UEFI\.fd lacks the SHNGPMU1.*Rebuild UEFI"):
            assembly.check_feedback(self.work)

    def test_bad_zip_paths(self):
        for i, name in enumerate(("compat/../evil", "esp_files/x\\y", "firmware/C", "firmware/c:alt")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unsafe"):
                assembly.seed(self.base({name: b"extra"}), self.work / f"invalid-{i}", True)

    def test_metadata_and_reproducible_archive(self):
        src = self.work / "src"
        src.mkdir()
        for name in (".DS_Store", "._hidden", "tool.pyc", "install.sh", "__pycache__/cache"):
            (src / name).parent.mkdir(exist_ok=True)
            (src / name).write_bytes(b"data")
        root = self.work / "release"
        assembly.copy_tree(src, root)
        self.assertEqual(list(root.iterdir()), [root / "install.sh"])
        first = self.work / "one.zip"
        second = self.work / "two.zip"
        assembly.write_archive(root, first)
        os.utime(root / "install.sh", (1000, 1000))
        assembly.write_archive(root, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as z:
            self.assertTrue(z.getinfo("release/install.sh").external_attr >> 16 & 0o111)

    def test_notes(self):
        notes = assembly.release_notes("更新", "Changes", "abc  file.zip")
        self.assertTrue(notes.startswith("> [!CAUTION]"))
        self.assertEqual([line for line in notes.splitlines() if line.startswith("#")],
                         ["### English", "### 中文", "### SHA-256"])
        self.assertIn("abc  file.zip", notes)

    def test_pinned_platform_download(self):
        spec = assembly.ensure_fastboot.OFFICIAL_ARCHIVES["windows"]
        with patch.object(assembly.ensure_fastboot, "download_verified_archive") as download, \
                patch.object(assembly.ensure_fastboot, "safe_extract_platform_tools") as extract:
            source = self.work / "platform-tools"
            source.mkdir()
            (source / "fastboot.exe").write_bytes(b"wrong")
            tools = self.work / "tools"
            tools.mkdir()
            with self.assertRaisesRegex(ValueError, "r37.0.4"):
                assembly.platform_tools(None, tools, self.work)
            self.assertEqual(download.call_args.args[2:], (spec["size"], spec["sha256"]))
            extract.assert_called_once_with(self.work / spec["filename"], self.work, "windows")

    def test_manifest_matches_gitlinks(self):
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        modules = configparser.ConfigParser(interpolation=None)
        modules.read(ROOT / ".gitmodules", encoding="utf-8")
        expected = {modules[sec]["path"]: modules[sec]["url"] for sec in modules.sections()}
        components = tomllib.loads((ROOT / "components.toml").read_text(encoding="utf-8"))["components"]
        self.assertEqual(len(components), len(expected))
        self.assertEqual({c["submodule"]: f"https://github.com/{c['repo']}.git"
                          for c in components.values()}, expected)

    def test_build_matrix(self):
        names = {"FpcFingerprint" if n == "WinShengFpc" else n for n, _, _ in build.DRIVERS}
        names.update(build.WDK_DRIVERS)
        self.assertEqual(names, set(verify.REQUIRED_DRIVERS) - {"Adreno740", verify.WIFI, "AndroidUsb"})
        self.assertEqual(len(names), 16)
        self.assertEqual(len(verify.NATIVE_TOOLS), 5)


@unittest.skipUnless(yaml, "Install PyYAML for workflow tests")
class Workflows(unittest.TestCase):
    def setUp(self):
        path = ROOT / ".github/workflows"
        self.adreno = yaml.safe_load((path / "adreno740-ci.yml").read_text())
        self.release = yaml.safe_load((path / "release-ci.yml").read_text())
        self.steps = self.release["jobs"]["assemble-and-release"]["steps"]

    def test_workflow_paths(self):
        scripts = yaml.safe_load((ROOT / ".github/workflows/scripts-ci.yml").read_text(encoding="utf-8"))
        smoke = next(s["run"] for s in scripts["jobs"]["release-tests"]["steps"]
                     if "build_all_drivers.py" in s.get("run", ""))
        self.assertIn("--unsigned", smoke)
        self.assertNotIn("--cert-dir", smoke)
        for event in ("push", "pull_request"):
            gpu = self.adreno[True][event]["paths"]
            for path in ("drivers/adreno740/kmd", "drivers/adreno740/umd/opencl",
                         "scripts/adreno740-fault-recovery.patch", "scripts/adreno740-panel-vsync.patch",
                         "scripts/adreno740-dwm-acquire.patch", "tests/test_opencl_priority.c",
                         "drivers/GptGuard", "tests/test_uefi_flash_host.c", "tools/WinShengPeAudit.c"):
                self.assertTrue(any(fnmatchcase(path, p) for p in gpu), path)
            for path in ("drivers/QcomAudio", "drivers/QcomCamera", "components.toml",
                         "installer/install.sh", "scripts/Configure-GptGuard.ps1", "tests/fixtures/sample.txt"):
                self.assertFalse(any(fnmatchcase(path, p) for p in gpu), path)
                self.assertTrue(any(fnmatchcase(path, p) for p in scripts[True][event]["paths"]), path)

    def test_artifact_contracts(self):
        self.assertIn("workflow_call", self.adreno[True])
        uploaded = [s["with"]["name"] for flow in (self.adreno, self.release)
                    for job in flow["jobs"].values() for s in job.get("steps", [])
                    if s.get("uses", "").startswith("actions/upload-artifact@")]
        downloaded = [s["with"]["name"] for s in self.steps
                      if s.get("uses", "").startswith("actions/download-artifact@")]
        self.assertEqual(len([name for name in downloaded if "adreno740" in name]), 9)
        self.assertCountEqual(uploaded, downloaded + ["verified-installer"])
        self.assertEqual(set(self.release["jobs"]["assemble-and-release"]["needs"]),
                         set(self.release["jobs"]) - {"assemble-and-release"})

    def test_default_legacy_base_forces_uefi_rebuild(self):
        options = self.release[True]["workflow_dispatch"]["inputs"]
        self.assertEqual(options["base_blobs_tag"]["default"], "v1.9.2")
        uefi = self.release["jobs"]["build-uefi"]
        self.assertEqual(uefi["env"]["SHENG_SGVR_INSTALLER"], "1")
        self.assertIn("|| (inputs.base_blobs_tag || 'v1.9.2') == 'v1.9.2'", uefi["if"])
        self.assertIn("inputs.rebuild_uefi", uefi["if"])
        self.assertTrue(any("check_feedback(" in s.get("run", "") for s in uefi["steps"]))
        download = next(s for s in self.steps if s.get("with", {}).get("name") == "uefi-sheng-artifacts")
        self.assertEqual(download["if"], "needs.build-uefi.result == 'success'")

    def test_release_requires_patched_adreno(self):
        self.assertNotIn("rebuild_adreno", self.release[True]["workflow_dispatch"]["inputs"])
        self.assertNotIn("if", self.release["jobs"]["adreno740"])
        self.assertIn("needs.adreno740.result == 'success'", self.release["jobs"]["assemble-and-release"]["if"])
        package = next(s["run"] for s in self.steps if "scripts/assemble_release.py" in s.get("run", ""))
        self.assertIn("--adreno-dir inputs/adreno", package)
        for job in ("host-tests", "build-wddm-kmd-arm64"):
            steps = self.adreno["jobs"][job]["steps"]
            apply = next(s for s in steps if "git -C drivers/adreno740/kmd apply" in s.get("run", ""))
            self.assertNotIn("if", apply)
            patches = ("shared-memory", "vram-test", "fault-recovery", "panel-vsync", "dwm-acquire")
            self.assertIn(" ".join(f"../../../scripts/adreno740-{name}.patch" for name in patches), apply["run"])
        host = self.adreno["jobs"]["host-tests"]["steps"]
        self.assertTrue(any("drivers/adreno740/kmd/tests/test_vsync.py" in s.get("run", "") for s in host))
        self.assertTrue(any("drivers/adreno740/kmd/tests/test_submit_waits.py" in s.get("run", "") for s in host))

    def test_signing_is_independent_of_publication(self):
        options = self.release[True]["workflow_dispatch"]["inputs"]
        self.assertNotIn("sign_with_fork_certificate", options)
        self.assertIs(options["publish_release"]["default"], False)
        env = self.release["jobs"]["assemble-and-release"]["env"]
        self.assertIn("github.ref == 'refs/heads/main'", env["SIGN_ARTIFACT"])
        self.assertIn("github.repository == 'ZnCl2-Juenfy/SharkyWoA-sheng'", env["SIGN_ARTIFACT"])
        self.assertIn("startsWith(github.ref, 'refs/tags/v')", env["SIGN_ARTIFACT"])
        self.assertNotIn("PUBLISH", env["SIGN_ARTIFACT"])
        self.assertNotIn("inputs.publish_release", env["SIGN_ARTIFACT"])
        publish = next(s for s in self.steps if 'gh release create "$TAG"' in s.get("run", ""))
        self.assertEqual(publish["if"], "github.event_name == 'push' || inputs.publish_release")

    def test_standalone_signing(self):
        for name in ("SM8550Perf", "QcomAudio", "QcomPower"):
            with self.subTest(driver=name):
                artifact = name.lower() + "-dev"
                path = ROOT / ".github/workflows" / (artifact + ".yml")
                workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
                self.assertEqual(list(workflow[True]), ["workflow_dispatch"])
                job = workflow["jobs"][artifact]
                self.assertIn("github.ref == 'refs/heads/main'", job["if"])
                self.assertIn("github.repository == 'ZnCl2-Juenfy/SharkyWoA-sheng'", job["if"])
                steps = job["steps"]
                build_step = next(s for s in steps if "build_all_drivers.py" in s.get("run", ""))
                self.assertIn("--only " + name + " --unsigned", build_step["run"])
                self.assertNotIn("env", build_step)
                signed = [s for s in steps if "WINSHENG_SIGN" in str(s)]
                self.assertEqual(len(signed), 1)
                self.assertIn("scripts.sign_dev_driver " + name, signed[0]["run"])
                for key in ("CERT", "KEY"):
                    self.assertIn("secrets.WINSHENG_SIGN_" + key + "_V2_PEM",
                                  signed[0]["env"][key + "_B64"])
                self.assertEqual(steps[-1]["with"]["name"], artifact)
                self.assertTrue(steps[-1]["with"]["path"].endswith("/" + artifact + "/"))

    def test_installer_and_update_scripts_pin_the_release_certificate(self):
        for path in (".github/workflows/release-ci.yml", "installer/generate_payload.py",
                     "scripts/WinShengInit.ps1", "scripts/Update-OnTablet.ps1"):
            with self.subTest(path=path):
                self.assertIn(verify.CANONICAL_TEST_CERT_SHA256, (ROOT / path).read_text(encoding="utf-8"))

    def test_publication_fails_closed(self):
        body = next(s["run"] for s in self.steps if s.get("name") == "Sign, verify and package")
        for publish, sign, cert, key in (("true", "false", "abc", "abc"), ("true", "true", "abc", ""),
                                         ("true", "true", "", "abc"), ("false", "true", "", "")):
            result = subprocess.run(["bash", "-eo", "pipefail", "-c", body], capture_output=True,
                                    env={**os.environ, "PUBLISH": publish, "SIGN_ARTIFACT": sign,
                                         "CERT_B64": cert, "KEY_B64": key})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"WINSHENG_SIGN", result.stdout + result.stderr)

    def test_pinned_recipes(self):
        with patch.object(sys, "path", [str(ROOT / ".github/scripts"), *sys.path]):
            import component_build
        for name, count in (("uefi", 6), ("iris", 2), ("winui3", 4)):
            _, _, steps = component_build.recipe(name)
            self.assertEqual(len(steps), count)
            if name != "winui3":
                for _, body in steps:
                    subprocess.run(["bash", "-n"], input=body, text=True, check=True)


if __name__ == "__main__":
    unittest.main()
