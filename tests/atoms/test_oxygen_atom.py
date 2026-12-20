# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Tests scripts/oxygen_atom.py: Ed25519 against RFC 8032, and pack and verify."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "oxygen_atom.py"
sys.path.insert(0, str(SCRIPT.parent))
import oxygen_atom  # noqa: E402

# RFC 8032 section 7.1, tests 1 to 3.
VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a"
     "33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e1"
     "5996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d1"
     "6f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


class Ed25519Test(unittest.TestCase):
    def test_rfc_8032(self) -> None:
        for seed, key, message, signature in VECTORS:
            seed, key = bytes.fromhex(seed), bytes.fromhex(key)
            message, signature = bytes.fromhex(message), bytes.fromhex(signature)
            self.assertEqual(oxygen_atom.public_key(seed), key)
            self.assertEqual(oxygen_atom.sign(seed, message), signature)
            self.assertTrue(oxygen_atom.verify(key, message, signature))
            self.assertFalse(oxygen_atom.verify(key, message + b"x", signature))
            broken = bytes([signature[0] ^ 1]) + signature[1:]
            self.assertFalse(oxygen_atom.verify(key, message, broken))


class PackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "atom").mkdir()
        (self.dir / "atom" / "atom.json").write_text(json.dumps({
            "format": 1, "id": "hello", "name": "Hello", "version": "1.0",
            "scripts": [{"file": "hello.js", "sites": ["example.com"]}]}))
        (self.dir / "atom" / "hello.js").write_text("console.log('hi')")

    def run_tool(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.dir,
                              capture_output=True, text=True)

    def test_pack_and_verify(self) -> None:
        self.assertEqual(self.run_tool("keygen", "key.txt").returncode, 0)
        self.assertNotEqual(self.run_tool("keygen", "key.txt").returncode, 0)
        result = self.run_tool("pack", "atom", "--key", "key.txt", "--out", "a.oxatom")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.run_tool("verify", "a.oxatom").returncode, 0)

        package = json.loads((self.dir / "a.oxatom").read_text())
        # The browser refuses any other key.
        self.assertEqual(set(package), {"oxygen_atom", "manifest", "files",
                                        "publisher_key", "signature"})
        package["files"]["hello.js"] = base64.b64encode(b"alert(1)").decode()
        (self.dir / "b.oxatom").write_text(json.dumps(package))
        self.assertEqual(self.run_tool("verify", "b.oxatom").returncode, 1)

    def test_packs_the_background_part(self) -> None:
        for name in ("bg.js", "settings.html", "settings.js"):
            (self.dir / "atom" / name).write_text("//")
        (self.dir / "atom" / "atom.json").write_text(json.dumps({
            "format": 1, "id": "hello", "name": "Hello", "version": "1.0",
            "background": "bg.js", "options": "settings.html",
            "assets": ["settings.js"], "permissions": ["storage"]}))
        self.run_tool("keygen", "key.txt")
        result = self.run_tool("pack", "atom", "--key", "key.txt", "--out", "a.oxatom")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(json.loads((self.dir / "a.oxatom").read_text())["files"]),
                         {"bg.js", "settings.html", "settings.js"})

    def test_refuses_files_outside_the_atom(self) -> None:
        (self.dir / "atom" / "atom.json").write_text(json.dumps({
            "format": 1, "id": "hello", "name": "Hello", "version": "1.0",
            "scripts": [{"file": "../secret.js", "sites": ["example.com"]}]}))
        self.run_tool("keygen", "key.txt")
        self.assertNotEqual(self.run_tool("pack", "atom", "--key", "key.txt").returncode, 0)


if __name__ == "__main__":
    unittest.main()
