"""Exercise the real freestanding image and PCM paths without opening devices."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class MediaTests(unittest.TestCase):
    def run_host(self, name, *sources):
        src = Path(__file__).resolve().parents[1] / 'drivers' / name
        cc = os.environ.get('HOST_CC') or shutil.which('cc') or shutil.which('clang')
        if not cc or not (src / sources[0]).is_file():
            self.skipTest(f'initialize {name} and install a C compiler')
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'host.exe'
            subprocess.run([cc, '-O2', '-std=c11', '-I', str(src / 'src'),
                            *(str(src / f) for f in sources), '-lm', '-o', str(exe)], check=True)
            subprocess.run([str(exe)], timeout=30, check=True)

    def test_rates(self):
        self.run_host('QcomAudio', 'tests/test_rates_host.c')

    def test_decimators(self):
        self.run_host('QcomAudio', 'tests/test_mic_hw_host.c', 'src/qcom_mic_hw.c')

    def test_image(self):
        self.run_host('QcomCamera', 'tests/test_image.c')

    def test_camera(self):
        self.run_host('QcomCamera', 'tests/test_cam_host.c', 'src/camss_core.c')
