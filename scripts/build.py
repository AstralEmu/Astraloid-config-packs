#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Zips every pack into <package id>.zip with pack.json at the zip root.

Usage: build.py <packs-dir> <out-dir>

Every pack is validated first (scripts/validate.py); an invalid pack stops the
build before any zip is written. The zips are reproducible: fixed timestamps,
fixed entry order and permissions, so an unchanged pack keeps its SHA-256. Each
zip gets a <package id>.zip.sha256 asset beside it, the fallback digest the app
accepts when the GitHub API publishes none.
"""
import hashlib
import importlib.util
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("packs_validate", os.path.join(HERE, "validate.py"))
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)

STAMP = (1980, 1, 1, 0, 0, 0)


def add(zf, name, data):
    info = zipfile.ZipInfo(name, STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def build_pack(root, out, directory):
    base = os.path.join(root, directory)
    with open(os.path.join(base, validate.MANIFEST), "rb") as f:
        manifest = f.read()
    sources = sorted(item["source"] for item in json.loads(manifest)["files"])
    target = os.path.join(out, directory + ".zip")
    with zipfile.ZipFile(target, "w") as zf:
        add(zf, validate.MANIFEST, manifest)
        for source in sources:
            with open(os.path.join(base, source), "rb") as f:
                add(zf, source, f.read())
    with open(target, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(target + ".sha256", "w", encoding="utf-8", newline="\n") as f:
        f.write("%s  %s\n" % (digest, os.path.basename(target)))
    return target


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    root, out = argv[1], argv[2]
    errors = validate.validate_all(root)
    if errors:
        for line in errors:
            print(line)
        return 1
    os.makedirs(out, exist_ok=True)
    for directory in validate.pack_dirs(root):
        print(build_pack(root, out, directory))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
