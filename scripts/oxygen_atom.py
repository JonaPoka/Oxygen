#!/usr/bin/env python3
# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""
Oxygen Browser — Atom tool

Makes signing keys, packs an Atom folder into a signed .oxatom file, and checks
.oxatom files. docs/atoms.md describes Atoms. Only the Python standard library is
needed.

    python scripts/oxygen_atom.py keygen my-key.txt
    python scripts/oxygen_atom.py pack path/to/atom --key my-key.txt
    python scripts/oxygen_atom.py verify my-atom.oxatom

Keep the key file private: whoever has it can publish updates of your Atoms.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path

# Ed25519, as in RFC 8032 section 5.1. Slow, but packing signs once.
P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, P - 2, P)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P:
        x = x * SQRT_M1 % P
    if (x * x - x2) % P:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


_GY = 4 * pow(5, P - 2, P) % P
_GX = _recover_x(_GY, 0)
G = (_GX, _GY, 1, _GX * _GY % P)


def _add(a, b):
    ax, ay, az, at = a
    bx, by, bz, bt = b
    xa = (ay - ax) * (by - bx) % P
    xb = (ay + ax) * (by + bx) % P
    c = 2 * at * bt * D % P
    dd = 2 * az * bz % P
    e, f, g, h = xb - xa, dd - c, dd + c, xb + xa
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _multiply(scalar: int, point):
    result = (0, 1, 1, 0)
    while scalar:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _equal(a, b) -> bool:
    return ((a[0] * b[2] - b[0] * a[2]) % P == 0 and
            (a[1] * b[2] - b[1] * a[2]) % P == 0)


def _compress(point) -> bytes:
    z = pow(point[2], P - 2, P)
    x, y = point[0] * z % P, point[1] * z % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(data: bytes):
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % P)


def _sha512_int(data: bytes) -> int:
    return int.from_bytes(hashlib.sha512(data).digest(), "little")


def _expand(seed: bytes) -> tuple[int, bytes]:
    digest = hashlib.sha512(seed).digest()
    scalar = int.from_bytes(digest[:32], "little")
    scalar &= (1 << 254) - 8
    scalar |= 1 << 254
    return scalar, digest[32:]


def public_key(seed: bytes) -> bytes:
    return _compress(_multiply(_expand(seed)[0], G))


def sign(seed: bytes, message: bytes) -> bytes:
    scalar, prefix = _expand(seed)
    key = _compress(_multiply(scalar, G))
    r = _sha512_int(prefix + message) % L
    big_r = _compress(_multiply(r, G))
    h = _sha512_int(big_r + key + message) % L
    s = (r + h * scalar) % L
    return big_r + s.to_bytes(32, "little")


def verify(key: bytes, message: bytes, signature: bytes) -> bool:
    if len(key) != 32 or len(signature) != 64:
        return False
    a = _decompress(key)
    big_r = _decompress(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or big_r is None or s >= L:
        return False
    h = _sha512_int(signature[:32] + key + message) % L
    return _equal(_multiply(s, G), _add(big_r, _multiply(h, a)))


# The format, as chrome/browser/oxygen/atoms/atom_package.cc reads it.
DIGEST_PREFIX = b"OxygenAtom/1\n"
SIGNATURE_PREFIX = b"OxygenAtomSignature/1\0"
MAX_SIZE = 8 * 1024 * 1024
FILE_PATH = re.compile(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*\.(?:js|css|html|json|svg|png)")


def digest(manifest: bytes, files: dict[str, bytes]) -> bytes:
    text = DIGEST_PREFIX + hashlib.sha256(manifest).hexdigest().upper().encode() + b"\n"
    for path in sorted(files):
        text += f"{path} {hashlib.sha256(files[path]).hexdigest().upper()}\n".encode()
    return hashlib.sha256(text).digest()


def fingerprint(data: bytes) -> str:
    text = data[:16].hex().upper()
    return " ".join(text[i:i + 4] for i in range(0, len(text), 4))


def manifest_files(manifest: dict) -> set[str]:
    named = [(entry.get("file", ""), extension)
             for kind, extension in (("scripts", ".js"), ("styles", ".css"))
             for entry in manifest.get(kind, [])]
    named += [(manifest[key], extension)
              for key, extension in (("background", ".js"), ("options", ".html"))
              if key in manifest]
    named += [(path, "") for path in manifest.get("assets", [])]
    for path, extension in named:
        if not FILE_PATH.fullmatch(path) or not path.endswith(extension):
            raise SystemExit(f"atom.json: not a {extension} file: {path!r}")
    if not named and not manifest.get("theme"):
        raise SystemExit(
            "atom.json: an Atom needs a script, a style, a theme or a background part.")
    return {path for path, _ in named}


def read_key(path: Path) -> bytes:
    try:
        seed = bytes.fromhex(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError) as error:
        raise SystemExit(f"{path}: not a key from 'keygen' ({error})")
    if len(seed) != 32:
        raise SystemExit(f"{path}: not a key from 'keygen'")
    return seed


def keygen(args: argparse.Namespace) -> int:
    if args.key.exists():
        raise SystemExit(f"{args.key} exists already. Nothing was changed.")
    seed = secrets.token_bytes(32)
    # Readable only by this user where the system supports it.
    descriptor = os.open(args.key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(seed.hex() + "\n")
    print(f"Wrote {args.key}. Keep it private and backed up.")
    print(f"Your key, as Oxygen shows it: {fingerprint(public_key(seed))}")
    return 0


def pack(args: argparse.Namespace) -> int:
    folder: Path = args.folder
    manifest = (folder / "atom.json").read_bytes()
    try:
        parsed = json.loads(manifest)
    except json.JSONDecodeError as error:
        raise SystemExit(f"atom.json is not valid JSON: {error}")
    files = {path: (folder / path).read_bytes() for path in sorted(manifest_files(parsed))}
    seed = read_key(args.key)
    key = public_key(seed)
    package = {
        "oxygen_atom": 1,
        "manifest": manifest.decode("utf-8"),
        "files": {path: base64.b64encode(data).decode() for path, data in files.items()},
        "publisher_key": base64.b64encode(key).decode(),
        "signature": base64.b64encode(
            sign(seed, SIGNATURE_PREFIX + digest(manifest, files))).decode(),
    }
    out = args.out or Path(f"{parsed.get('id', folder.name)}-{parsed.get('version', '0')}.oxatom")
    text = json.dumps(package, indent=1)
    if len(text) > MAX_SIZE:
        raise SystemExit("The Atom is larger than 8 MB.")
    out.write_text(text, encoding="utf-8")
    print(f"Wrote {out}")
    print(f"Key:     {fingerprint(key)}")
    print(f"Content: {fingerprint(digest(manifest, files))}")
    return 0


def check(args: argparse.Namespace) -> int:
    package = json.loads(args.file.read_text(encoding="utf-8"))
    manifest = package["manifest"].encode("utf-8")
    files = {path: base64.b64decode(data) for path, data in package["files"].items()}
    key = base64.b64decode(package["publisher_key"])
    content = digest(manifest, files)
    if not verify(key, SIGNATURE_PREFIX + content, base64.b64decode(package["signature"])):
        print("The signature is WRONG: the Atom was changed after it was signed.")
        return 1
    if set(files) != manifest_files(json.loads(manifest)):
        print("The files don't match atom.json.")
        return 1
    print("The signature is valid.")
    print(f"Key:     {fingerprint(key)}")
    print(f"Content: {fingerprint(content)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("keygen", help="make a signing key")
    command.add_argument("key", type=Path)
    command.set_defaults(run=keygen)
    command = commands.add_parser("pack", help="sign a folder into an .oxatom file")
    command.add_argument("folder", type=Path)
    command.add_argument("--key", type=Path, required=True)
    command.add_argument("--out", type=Path)
    command.set_defaults(run=pack)
    command = commands.add_parser("verify", help="check an .oxatom file")
    command.add_argument("file", type=Path)
    command.set_defaults(run=check)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
