# Astraloid-config-packs

Mirror of the config packs read by Thor Assistant, the assistant app of the
[Astraloid](https://github.com/AstralEmu/Astraloid) ROM.

## What a pack is

A pack holds settings for one Android app: a few UTF-8 text files that Thor
Assistant copies into shared storage after the user downloads the pack. The ROM
ships no pack. It reads the releases of this repository, offers a pack for every
installed app that has one, verifies the SHA-256 that GitHub publishes for the
asset, and merges the files without overwriting a line the user changed.

## Naming

- A pack is a release asset named `<android package id>.zip`, for example
  `dev.imranr.obtainium.zip`. Any other asset is ignored by the app.
- The source of a pack is the directory `packs/<android package id>/`. The
  directory name must be a valid package id; the workflows fail on any other
  name.
- `pack` and `app` in `pack.json` must both equal that package id.

## Layout

    packs/<package id>/
      pack.json
      files/<anything pack.json declares>

`pack.json`:

    {
      "format": 1,
      "pack": "<package id>",
      "version": "1.0.0",
      "app": "<package id>",
      "files": [
        { "source": "files/settings.json",
          "dest": "Android/data/<package id>/files/settings.json" }
      ]
    }

Rules (the same as the app's `PackManifest` and `PackArchive`, enforced by
`scripts/validate.py`):

- No other field; `format` is 1; `version` matches `[A-Za-z0-9][A-Za-z0-9._+-]{0,63}`.
- `source` is under `files/`; `dest` is relative: no leading slash, no `..`, no
  backslash, no empty segment. `Android/data/<x>` may only name the pack's own
  package.
- No duplicate source or destination, 1 to 128 files.
- `files/` holds exactly the declared sources: no undeclared file, no symlink.
  Each file is UTF-8 text without NUL, at most 4 MiB; the whole pack is at most
  32 MiB.
- Version 1 of the app writes shared storage only (`/storage/emulated/0`), never
  an app's private `/data/data` directory.

## The example pack

`packs/dev.imranr.obtainium/` is an example, marked by its version
`0.0.0-example`. Obtainium is the ROM's preinstalled app store, so the example
can be tried on a device right after the first release. It adds one entry to
Obtainium's app list:

    {"id": "org.example.app"}

That entry is the documented sample of the main repository
(`tests/apps/test.sh`); it configures nothing else. Replace or remove the
directory when the pack of that app is real. The release workflow publishes it
like any other pack, as `dev.imranr.obtainium.zip`.

## Add a pack

1. Create `packs/<package id>/pack.json` and `packs/<package id>/files/...`.
2. Run `python3 -I scripts/validate.py packs` and `bash tests/test.sh`.
3. Open a pull request. The `validate` workflow runs the same checks with no
   secret.

## How a release is made

A push to `main` (or a `v*` tag) runs the `release` workflow: it runs the tests,
validates every pack, zips each `packs/<package id>/` into `<package id>.zip`
with `pack.json` at the zip root, writes `<package id>.zip.sha256`, then
creates or updates the release and uploads both files. The zips are
reproducible, so an unchanged pack keeps its digest. The release tag is the
pushed tag, or `vYYYY.MM.DD-<run number>` (UTC date and workflow run number):
Thor Assistant compares tags part by part, so every run is newer than the one
before it and an updated pack is offered again. Only the upload job has
`contents: write`.

Thor Assistant verifies the SHA-256 that the GitHub API publishes for the asset
(`digest`), and falls back to the `<package id>.zip.sha256` asset of the same
release.

## License

MPL-2.0, like the main repository. See `LICENSE`.
