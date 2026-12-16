# SPDX-License-Identifier: MPL-2.0
"""Red/green tests of scripts/validate.py and scripts/build.py on throwaway packs."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALIDATE = os.path.join(ROOT, "scripts", "validate.py")
BUILD = os.path.join(ROOT, "scripts", "build.py")
PKG = "com.example.app"


def manifest(**over):
    doc = {
        "format": 1,
        "pack": PKG,
        "version": "1.0.0",
        "app": PKG,
        "files": [{"source": "files/a.txt", "dest": "Android/data/%s/files/a.txt" % PKG}],
    }
    doc.update(over)
    return doc


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = os.path.join(self._tmp.name, "packs")
        os.makedirs(self.root)

    def pack(self, pkg=PKG, doc=None, files=None, raw=None):
        base = os.path.join(self.root, pkg)
        os.makedirs(os.path.join(base, "files"), exist_ok=True)
        with open(os.path.join(base, "pack.json"), "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(doc if doc is not None else manifest()))
        for name, data in (files if files is not None else {"files/a.txt": b"hello\n"}).items():
            path = os.path.join(base, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return base

    def run_validate(self):
        return subprocess.run([sys.executable, "-I", VALIDATE, self.root],
                              capture_output=True, text=True)

    def assertRefused(self, fragment):
        out = self.run_validate()
        self.assertNotEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn(fragment, out.stdout + out.stderr)


class Validate(Case):
    def test_good_pack(self):
        self.pack()
        out = self.run_validate()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_dir_name_not_a_package_id(self):
        self.pack(pkg="not_a_package", doc=manifest(pack="not_a_package", app="not_a_package"))
        self.assertRefused("not an Android package id")

    def test_pack_differs_from_dir(self):
        self.pack(doc=manifest(pack="com.other.app", app="com.other.app"))
        self.assertRefused("must equal the directory name")

    def test_pack_differs_from_app(self):
        self.pack(doc=manifest(app="com.other.app"))
        self.assertRefused("must be the same package id")

    def test_bad_format(self):
        self.pack(doc=manifest(format=2))
        self.assertRefused("format must be 1")

    def test_bad_version(self):
        self.pack(doc=manifest(version="not a version"))
        self.assertRefused("invalid pack version")

    def test_unknown_field(self):
        self.pack(doc=manifest(extra=1))
        self.assertRefused("unknown field")

    def test_missing_field(self):
        doc = manifest()
        del doc["version"]
        self.pack(doc=doc)
        self.assertRefused("missing version")

    def test_duplicate_key(self):
        self.pack(raw='{"format":1,"format":1}')
        self.assertRefused("duplicate key")

    def test_invalid_json(self):
        self.pack(raw="{")
        self.assertRefused("pack.json")

    def test_empty_files(self):
        self.pack(doc=manifest(files=[]), files={})
        self.assertRefused("files is empty")

    def test_source_outside_files(self):
        self.pack(doc=manifest(files=[{"source": "other/a.txt", "dest": "Documents/a.txt"}]),
                  files={"other/a.txt": b"x"})
        self.assertRefused("must sit under files/")

    def test_traversal_dest(self):
        self.pack(doc=manifest(files=[{"source": "files/a.txt", "dest": "../a.txt"}]))
        self.assertRefused("traversal")

    def test_absolute_dest(self):
        self.pack(doc=manifest(files=[{"source": "files/a.txt", "dest": "/sdcard/a.txt"}]))
        self.assertRefused("absolute")

    def test_backslash_dest(self):
        self.pack(doc=manifest(files=[{"source": "files/a.txt", "dest": "a\\b.txt"}]))
        self.assertRefused("backslash")

    def test_other_app_data_dir(self):
        self.pack(doc=manifest(files=[{"source": "files/a.txt",
                                       "dest": "Android/data/com.other.app/a.txt"}]))
        self.assertRefused("data directory of")

    def test_duplicate_dest(self):
        files = [{"source": "files/a.txt", "dest": "Documents/x"},
                 {"source": "files/b.txt", "dest": "Documents/x"}]
        self.pack(doc=manifest(files=files), files={"files/a.txt": b"a", "files/b.txt": b"b"})
        self.assertRefused("duplicate destination")

    def test_declared_source_missing(self):
        self.pack(files={})
        self.assertRefused("declared source is missing")

    def test_undeclared_file(self):
        self.pack(files={"files/a.txt": b"a", "files/extra.txt": b"b"})
        self.assertRefused("not declared")

    def test_nul_byte(self):
        self.pack(files={"files/a.txt": b"a\x00b"})
        self.assertRefused("NUL")

    def test_invalid_utf8(self):
        self.pack(files={"files/a.txt": b"\xff\xfe"})
        self.assertRefused("UTF-8")

    def test_too_large_entry(self):
        self.pack(files={"files/a.txt": b"a" * (4 * 1024 * 1024 + 1)})
        self.assertRefused("larger than")

    def test_nested_source_accepted(self):
        # PackManifest only requires a source to sit under files/: a
        # subdirectory is a valid source path and PackArchive reads it as is.
        self.pack(doc=manifest(files=[{"source": "files/config/app.json",
                                       "dest": "Documents/config/app.json"}]),
                  files={"files/config/app.json": b'{"a": 1}\n'})
        out = self.run_validate()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_empty_directory_ignored(self):
        # A directory holds no source: the app reads zip entries, not the tree.
        base = self.pack()
        os.makedirs(os.path.join(base, "files", "empty"))
        out = self.run_validate()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_symlink_refused(self):
        base = self.pack()
        os.symlink("/etc/hostname", os.path.join(base, "files", "link.txt"))
        self.assertRefused("symlink")

    def test_bad_pack_among_good_ones_fails(self):
        self.pack()
        self.pack(pkg="com.bad.app", doc=manifest(pack="com.bad.app", app="com.bad.app", format=9))
        self.assertRefused("com.bad.app")

    def test_repository_packs_are_valid(self):
        out = subprocess.run([sys.executable, "-I", VALIDATE, os.path.join(ROOT, "packs")],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_example_pack_is_marked_and_documented(self):
        base = os.path.join(ROOT, "packs", "dev.imranr.obtainium")
        with open(os.path.join(base, "pack.json"), encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["version"], "0.0.0-example")
        self.assertEqual(doc["app"], "dev.imranr.obtainium")
        with open(os.path.join(base, "files", "org.example.app.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"id": "org.example.app"})


class Build(Case):
    def test_zip_layout(self):
        self.pack()
        dist = os.path.join(self._tmp.name, "dist-out")
        out = subprocess.run([sys.executable, "-I", BUILD, self.root, dist],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        with zipfile.ZipFile(os.path.join(dist, PKG + ".zip")) as z:
            self.assertEqual(sorted(z.namelist()), ["files/a.txt", "pack.json"])
            self.assertEqual(z.read("files/a.txt"), b"hello\n")

    def test_zip_is_reproducible(self):
        self.pack()
        digests = []
        for n in ("one", "two"):
            dist = os.path.join(self._tmp.name, n)
            subprocess.run([sys.executable, "-I", BUILD, self.root, dist], check=True,
                           capture_output=True)
            with open(os.path.join(dist, PKG + ".zip"), "rb") as f:
                digests.append(f.read())
        self.assertEqual(digests[0], digests[1])

    def test_checksum_asset(self):
        self.pack()
        dist = os.path.join(self._tmp.name, "dist-sum")
        out = subprocess.run([sys.executable, "-I", BUILD, self.root, dist],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        target = os.path.join(dist, PKG + ".zip")
        with open(target, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        with open(target + ".sha256", encoding="utf-8") as f:
            self.assertEqual(f.read(), "%s  %s.zip\n" % (digest, PKG))

    def test_nested_source_zip(self):
        self.pack(doc=manifest(files=[{"source": "files/config/app.json",
                                       "dest": "Documents/config/app.json"}]),
                  files={"files/config/app.json": b'{"a": 1}\n'})
        dist = os.path.join(self._tmp.name, "dist-nested")
        out = subprocess.run([sys.executable, "-I", BUILD, self.root, dist],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        with zipfile.ZipFile(os.path.join(dist, PKG + ".zip")) as z:
            self.assertEqual(sorted(z.namelist()), ["files/config/app.json", "pack.json"])
            self.assertFalse(z.getinfo("files/config/app.json").is_dir())

    def test_build_refuses_invalid_pack(self):
        self.pack(doc=manifest(format=3))
        out = subprocess.run([sys.executable, "-I", BUILD, self.root, os.path.join(self._tmp.name, "d")],
                             capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)


class Workflows(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as f:
            return f.read()

    def test_release_tag_is_unique_and_zips_are_checksummed(self):
        text = self.read("release.yml")
        self.assertIn("GITHUB_RUN_NUMBER", text)
        self.assertIn("gh release create", text)
        self.assertIn("gh release upload", text)
        self.assertIn(".zip.sha256", text)

    def test_write_permission_only_on_the_release_job(self):
        self.assertEqual(self.read("release.yml").count("contents: write"), 1)
        self.assertNotIn("contents: write", self.read("validate.yml"))

    def test_validate_runs_on_pull_request(self):
        text = self.read("validate.yml")
        self.assertIn("pull_request:", text)
        self.assertIn("bash tests/test.sh", text)


if __name__ == "__main__":
    unittest.main()
