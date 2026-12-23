"""Exercise both INF staging passes with the actual pinned sources."""
from pathlib import Path
import re
import tempfile
import unittest

from scripts.driver_identity import LABELS, stage_inf
from scripts.build_all_drivers import ROOT, SOURCE_DIRS
from scripts import verify_release_package as verify


class DriverIdentity(unittest.TestCase):
    def test_all_project_packages(self):
        packages = {'FpcFingerprint' if n == 'WinShengFpc' else n for n in LABELS}
        self.assertEqual(packages, set(verify.REQUIRED_DRIVERS) - {verify.WIFI})
        for name in LABELS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                directory = {'Adreno740': 'adreno740/kmd', 'QcomIris': 'QcomIris/kmd'}.get(
                    name, SOURCE_DIRS.get(name, name))
                src = ROOT / 'drivers' / directory / (name + '.inf')
                dst = Path(tmp) / src.name
                stage_inf(src, dst)
                first = dst.read_bytes()
                stage_inf(dst, dst)
                self.assertEqual(first, dst.read_bytes())
                self.assertRegex(first, rb'(?mi)^Provider\s*=\s*"ZnCl2-Juenfy"')
                self.assertNotIn(b'SharkyWoA', first)
                immutable = rb'(?im)^(?:%[^%]+%\s*=|AddService|ServiceBinary|CatalogFile|ClassGuid).*$'
                self.assertEqual(re.findall(immutable, src.read_bytes()), re.findall(immutable, first))

    def test_wake_pair_ranks_above_197_recovery(self):
        for name, version in [('WinShengFpc', b'1.0.50.6'), ('ShengKeys', b'2.3.1.5')]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                src = ROOT / 'drivers' / SOURCE_DIRS[name] / (name + '.inf')
                dst = Path(tmp) / src.name
                stage_inf(src, dst)
                first = dst.read_bytes()
                self.assertIn(b'12/22/2026,' + version, first)
                stage_inf(dst, dst)
                self.assertEqual(first, dst.read_bytes())

    def test_power_upgrade_matches_startup_log(self):
        src = ROOT / 'drivers/QcomPower'
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / 'QcomPower.inf'
            stage_inf(src / dst.name, dst)
            date, version = re.search(rb'(?mi)^DriverVer\s*=\s*([0-9/]+),([0-9.]+)', dst.read_bytes()).groups()
            month, day, year = map(int, date.split(b'/'))
            self.assertGreaterEqual((year, month, day), (2026, 12, 19))
            self.assertGreater(tuple(map(int, version.split(b'.'))), (2, 1, 5, 0))
            self.assertIn(b'#define QCOMPOWER_VERSION "' + version + b'"',
                          (src / 'src/QcomPower.c').read_bytes())

    def test_release_pin(self):
        workflow = (ROOT / '.github/workflows/release-ci.yml').read_text(encoding='utf-8')
        self.assertIn('expected=' + verify.CANONICAL_TEST_CERT_SHA256, workflow)
        for kind in ('CERT', 'KEY'):
            self.assertIn('secrets.WINSHENG_SIGN_' + kind + '_V2_PEM', workflow)
