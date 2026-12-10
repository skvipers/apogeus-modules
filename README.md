# Apogeus Modules

[Русский](README.ru.md)

Optional modules for the [Apogeus personal assistant](https://github.com/skvipers/apogeus). Download individual ZIPs from [module releases](https://github.com/skvipers/apogeus-modules/releases). The initial packages use the same code and archive format as the five modules published with server beta 0.8.160.

| Module | What it adds | Distribution |
| --- | --- | --- |
| [Cinema](modules/cinema) | Movie and TV posters, recommendations and watch history | ZIP |
| [Experiments](modules/experiments) | Owner-approved Python experiments and reports | ZIP |
| [Leisure](modules/leisure) | Weather forecasts and suitable times for outdoor rides | ZIP |
| [Newspaper](modules/newspaper) | News digests presented as newspaper editions | ZIP |
| [Reminders](modules/reminders) | One-time and recurring reminders with snooze | ZIP |
| [Atmosphere](modules/atmosphere) | Visual effects and greeting cards in the owner app | Experimental source |
| [Music](modules/music) | Playback from connected folders and music cards in chat | Experimental source |

## Install or update

With Apogeus 0.8.161 and app build 95, open **Settings → Modules → Module catalog** to install or update any of the five ZIP packages. You can enable or disable them in the running server. For older releases or a manual installation, follow the steps below.

1. Download the ZIP for the module you want. Stop the instance. For an update, move the previous plugin directory outside the plugins folder as a backup.
2. Extract the ZIP into `<home>/plugins/`. For example, Cinema's manifest should be at `<home>/plugins/cinema/module.toml`. To try an experimental module, copy its directory from a tagged version of this repository into the same location.
3. From the server checkout, run `python -m apogeus --home <home> --provider echo check`, then start the server. Open **Settings → Modules** to check its status. For Cinema, the `/watched` command shows the watch history.

Settings and records live in `<home>/data/modules/<id>/`. Keep that directory when replacing plugin code. An editable fork in `<home>/modules/<id>/` takes precedence. Plugins run under the server's operating-system account.

## Development

Use Python 3.11 or later. Set `APOGEUS_CORE_ROOT` to an Apogeus server checkout with its Owner Channel test dependencies installed. Run these commands from this repository.

```powershell
python -m unittest discover -s tests
python tools/package_modules.py dist
```

The packager reads the package version from [VERSION](VERSION) and writes five ZIPs. Each contains the module code, manifest and MIT notice. Module source licensing is declared in each manifest. The [MIT notice](modules/LICENSE) applies to the modules. The repository tooling and tests retain the [Apogeus project license](LICENSE).
