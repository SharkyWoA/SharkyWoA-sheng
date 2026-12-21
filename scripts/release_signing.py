"""Signing shared by the standalone cross-build and the final release job."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from scripts import verify_release_package as verify

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit/SM8550Kit"


def tool(env, *names):
    if os.environ.get(env):
        return os.environ[env]
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    raise FileNotFoundError(f"Set {env} or install one of {names}")


class Signer:
    def __init__(self, directory: Path):
        self.ossl = tool("OSSLSIGNCODE", "/opt/homebrew/bin/osslsigncode", "osslsigncode")
        self.epoch = os.environ.get("SOURCE_DATE_EPOCH")
        self.key = directory / "winsheng_test.key"
        self.pem = directory / "winsheng_test.pem"
        self.der = directory / "winsheng_test.cer"
        if not self.pem.is_file() or not self.key.is_file():
            raise FileNotFoundError("The fixed project certificate and key are required for signing")
        cert = subprocess.check_output(["openssl", "x509", "-in", self.pem, "-outform", "DER"])
        self.sha256 = hashlib.sha256(cert).hexdigest()
        if self.sha256 != verify.CANONICAL_TEST_CERT_SHA256:
            raise ValueError("Signing certificate does not match the pinned project certificate")
        if self.der.exists():
            if self.der.read_bytes() != cert:
                raise ValueError("DER certificate does not match PEM")
        else:
            self.der.write_bytes(cert)
        if subprocess.check_output(["openssl", "x509", "-in", self.pem, "-pubkey", "-noout"]) != (
            subprocess.check_output(["openssl", "pkey", "-in", self.key, "-pubout"])
        ):
            raise ValueError("Private key does not match certificate")

    def sign(self, src: Path, dst: Path):
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
            signed = Path(tmp) / dst.name
            subprocess.run([
                self.ossl, "sign", "-certs", self.pem, "-key", self.key, "-h", "sha256",
                "-n", f"Xiaomi Pad 6S Pro {dst.stem}", *(["-time", self.epoch] if self.epoch else []),
                "-in", src, "-out", signed,
            ], check=True)
            signed.replace(dst)

    def catalog(self, directory: Path):
        inf, = directory.glob("*.inf")
        shutil.copyfile(self.der, directory / self.der.name)
        subprocess.run([sys.executable, KIT / "tools/make_cat.py", directory,
                        inf.with_suffix(".cat"), self.pem, self.key], check=True)
