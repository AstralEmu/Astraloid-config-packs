#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Validates config packs against what Thor Assistant requires of them.

Usage: validate.py <packs-dir> [<package id> ...]

Every sub-directory of <packs-dir> (or only the ids given) is one pack. The
rules mirror PackManifest and PackArchive of the Astraloid repository
(overlay/thor-assistant): a pack the app would refuse must fail here, before
it is released. Exit status 0 when every pack is valid, 1 otherwise.
"""
import json
import os
import re
import stat
import sys

FORMAT = 1
MAX_FILES = 128
MAX_PATH = 512
MAX_ENTRY = 4 * 1024 * 1024
MAX_PACK = 32 * 1024 * 1024
MANIFEST = "pack.json"
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")


class Invalid(Exception):
    pass


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Invalid("%s: duplicate key %s" % (MANIFEST, json.dumps(key)))
        out[key] = value
    return out


def _no_constant(name):
    raise Invalid("%s: %s is not valid JSON" % (MANIFEST, name))


def _string(obj, key):
    value = obj.get(key)
    if not isinstance(value, str):
        raise Invalid("%s: %s must be a string" % (MANIFEST, key))
    return value


def _keys(obj, what, allowed):
    for key in obj:
        if key not in allowed:
            raise Invalid("%s: unknown field %s" % (what, json.dumps(key)))
    for key in allowed:
        if key not in obj:
            raise Invalid("%s: missing %s" % (what, key))


def _relative(path, what):
    if not path:
        raise Invalid("%s: empty %s" % (MANIFEST, what))
    if len(path) > MAX_PATH:
        raise Invalid("%s: %s too long" % (MANIFEST, what))
    if path.startswith("/"):
        raise Invalid("%s: absolute %s %s" % (MANIFEST, what, json.dumps(path)))
    for ch in path:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            raise Invalid("%s: control character in the %s" % (MANIFEST, what))
        if ch == "\\":
            raise Invalid("%s: backslash in the %s" % (MANIFEST, what))
    if path.endswith("/"):
        raise Invalid("%s: trailing slash in the %s" % (MANIFEST, what))
    for segment in path.split("/"):
        if segment == "":
            raise Invalid("%s: empty segment in the %s" % (MANIFEST, what))
        if segment in (".", ".."):
            raise Invalid("%s: traversal in the %s %s" % (MANIFEST, what, json.dumps(path)))


def parse_manifest(text, directory):
    """Returns the manifest dict, or raises Invalid with the first problem."""
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except json.JSONDecodeError as e:
        raise Invalid("%s: %s" % (MANIFEST, e))
    if not isinstance(doc, dict):
        raise Invalid("%s: object expected" % MANIFEST)
    _keys(doc, MANIFEST, ("format", "pack", "version", "app", "files"))
    fmt = doc["format"]
    if type(fmt) is not int or fmt != FORMAT:
        raise Invalid("%s: format must be %d" % (MANIFEST, FORMAT))
    pack = _string(doc, "pack")
    if not PACKAGE.fullmatch(pack):
        raise Invalid("%s: the pack id must be an Android package id: %s" % (MANIFEST, json.dumps(pack)))
    if pack != directory:
        raise Invalid("%s: pack %s must equal the directory name %s"
                      % (MANIFEST, json.dumps(pack), json.dumps(directory)))
    version = _string(doc, "version")
    if not VERSION.fullmatch(version):
        raise Invalid("%s: invalid pack version %s" % (MANIFEST, json.dumps(version)))
    app = _string(doc, "app")
    if not PACKAGE.fullmatch(app):
        raise Invalid("%s: invalid app package %s" % (MANIFEST, json.dumps(app)))
    if app != pack:
        raise Invalid("%s: pack %s and app %s must be the same package id"
                      % (MANIFEST, json.dumps(pack), json.dumps(app)))
    files = doc["files"]
    if not isinstance(files, list):
        raise Invalid("%s: files must be an array" % MANIFEST)
    if not files:
        raise Invalid("%s: files is empty" % MANIFEST)
    if len(files) > MAX_FILES:
        raise Invalid("%s: more than %d files" % (MANIFEST, MAX_FILES))
    sources, dests = set(), set()
    for item in files:
        if not isinstance(item, dict):
            raise Invalid("%s: files entry: object expected" % MANIFEST)
        _keys(item, MANIFEST + ": files entry", ("source", "dest"))
        source, dest = _string(item, "source"), _string(item, "dest")
        _relative(source, "source")
        if not source.startswith("files/") or source == "files/":
            raise Invalid("%s: source must sit under files/: %s" % (MANIFEST, json.dumps(source)))
        _relative(dest, "dest")
        if source in sources:
            raise Invalid("%s: duplicate source %s" % (MANIFEST, json.dumps(source)))
        sources.add(source)
        if dest in dests:
            raise Invalid("%s: duplicate destination %s" % (MANIFEST, json.dumps(dest)))
        dests.add(dest)
        parts = dest.split("/")
        if len(parts) >= 3 and parts[0] == "Android" and parts[1] == "data" and parts[2] != app:
            raise Invalid("%s: %s is the data directory of %s, not of %s"
                          % (MANIFEST, json.dumps(dest), parts[2], app))
    return doc


def _tree(base):
    """Relative paths of every entry below base/files, symlinks included."""
    found = []
    for top, dirs, names in os.walk(os.path.join(base, "files")):
        for name in dirs + names:
            path = os.path.join(top, name)
            if os.path.islink(path) or not os.path.isdir(path):
                found.append(os.path.relpath(path, base).replace(os.sep, "/"))
    return found


def validate_pack(root, directory):
    """Raises Invalid for the first problem of the pack in root/directory."""
    if not PACKAGE.fullmatch(directory):
        raise Invalid("directory name %s is not an Android package id" % json.dumps(directory))
    base = os.path.join(root, directory)
    manifest_path = os.path.join(base, MANIFEST)
    if os.path.islink(manifest_path) or not os.path.isfile(manifest_path):
        raise Invalid("%s is missing or not a regular file" % MANIFEST)
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise Invalid("%s: not valid UTF-8" % MANIFEST)
    doc = parse_manifest(text, directory)
    declared = {item["source"] for item in doc["files"]}
    for entry in os.listdir(base):
        if entry not in (MANIFEST, "files"):
            raise Invalid("%s is not part of a pack (only %s and files/)" % (entry, MANIFEST))
    total = len(text.encode("utf-8"))
    for source in sorted(declared):
        path = os.path.join(base, source)
        if os.path.islink(path):
            raise Invalid("%s is a symlink" % source)
        if not os.path.isfile(path):
            raise Invalid("declared source is missing: %s" % source)
    for rel in _tree(base):
        path = os.path.join(base, rel)
        if os.path.islink(path):
            raise Invalid("%s is a symlink" % rel)
        if rel not in declared:
            raise Invalid("%s is not declared in %s" % (rel, MANIFEST))
    for source in sorted(declared):
        with open(os.path.join(base, source), "rb") as f:
            data = f.read()
        if len(data) > MAX_ENTRY:
            raise Invalid("%s is larger than %d bytes" % (source, MAX_ENTRY))
        if b"\x00" in data:
            raise Invalid("%s contains a NUL byte" % source)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise Invalid("%s is not valid UTF-8" % source)
        total += len(data)
    if total > MAX_PACK:
        raise Invalid("the pack is larger than %d bytes" % MAX_PACK)
    return doc


def pack_dirs(root, only=()):
    if only:
        return list(only)
    return sorted(e for e in os.listdir(root) if not e.startswith("."))


def validate_all(root, only=()):
    """Returns the list of error lines; empty when every pack is valid."""
    errors = []
    for directory in pack_dirs(root, only):
        path = os.path.join(root, directory)
        if not only and not os.path.isdir(path):
            errors.append("%s: not a directory" % directory)
            continue
        try:
            validate_pack(root, directory)
        except Invalid as e:
            errors.append("%s: %s" % (directory, e))
    return errors


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = argv[1]
    if not os.path.isdir(root):
        print("%s: not a directory" % root, file=sys.stderr)
        return 2
    errors = validate_all(root, argv[2:])
    for line in errors:
        print(line)
    if errors:
        return 1
    print("%d pack(s) valid" % len(pack_dirs(root, argv[2:])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
