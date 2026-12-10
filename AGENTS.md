# Apogeus module agent guide

Official optional modules live in `modules/<id>/`. Each has a `module.toml` manifest and a `module.py` entry point with `setup(api)`. The SDK and protected system modules live in [the server](https://github.com/skvipers/apogeus). Use the SDK and the module's `api.data_dir`. Run consequential actions through `api.submit`. [Module authoring guide](https://github.com/skvipers/apogeus/blob/main/.claude/skills/apogeus-module/SKILL.md)

Set `APOGEUS_CORE_ROOT` to a compatible server checkout. Run `python -m unittest discover -s tests` here. Check the user-visible result from a disposable instance with the module installed in `<home>/plugins/<id>/`. Link open acceptance gaps in the shared [feature register](https://github.com/skvipers/apogeus/blob/main/docs/FEATURES.md).

`python tools/package_modules.py dist` builds the five active MIT packages from `VERSION`. Music and Atmosphere are experimental source packages. Publish ZIPs in this repository's [releases](https://github.com/skvipers/apogeus-modules/releases). [Installation](README.md#install-or-update) · [Release guide](https://github.com/skvipers/apogeus/blob/main/docs/RELEASES.md)
