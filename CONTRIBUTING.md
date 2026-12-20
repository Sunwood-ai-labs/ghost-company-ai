# Contributing

Start a short-lived `feature/*` branch from `develop`. Keep commits focused, test each public entry point, and merge verified features back into `develop` without fast-forwarding. Stabilize releases on `release/*`. Merge accepted releases into `main`, tag there, then merge back into `develop`. Fix production incidents on `hotfix/*` from `main`.

Use synthetic inputs. Keep user configuration, login state, chat content, local traces, and real service credentials outside version control. Do not count a fixture run as live acceptance. Never publish private evidence in issues or pull requests.

## Publishing a release

Write the GitHub title and release notes in English under `docs/releases`. Keep the walkthrough in Japanese under `docs/guides`. Add the release headline to `tools/headers.mjs` and run `node tools/headers.mjs`. Put the matching cover first on both pages. Check the desktop and mobile renderings of the cover before publishing.

Run `python -m tools.check_docs --tag v0.x.y` and `python -m tools.check_release_art`. After pushing the tag, use `python -m tools.release_notes v0.x.y RUN_ID` for the GitHub title and body. Check the public page, cover and downloads after publishing. For documentation fixes on old releases, pin the artwork to its full commit ID using `--art-commit`. Preserve the existing tags and download hashes.
