# Contributing

The [disposable lab](docs/self-checks.md) runs the user paths on synthetic accounts. Before publishing, run the `all` suite on the release commit and check every job in its [matrix](.github/workflows/verify.yml). Verify the downloaded files again after publication. Keep optional field research out of this process.

Start a short-lived `feature/*` branch from `develop`. Keep commits focused, test each public entry point, and merge verified features back into `develop` without fast-forwarding. Stabilize releases on `release/*`. Merge accepted releases into `main`, tag there, then merge back into `develop`. Fix production incidents on `hotfix/*` from `main`.

Use synthetic inputs. Keep user configuration, login state, chat content, local traces, and real service credentials outside version control. Report [scripted journeys](docs/journey-results.md), [independent AI sessions](docs/live-personas.md) and participant feedback separately. For an independent session, give the agent a goal and the permitted actions. Let it choose the steps from the rendered app and check the resulting state. Never publish private evidence in issues or pull requests.

## Publishing a release

Write the GitHub title and release notes in English under `docs/releases`. Keep the walkthrough in Japanese under `docs/guides`. Add the release headline to `tools/headers.mjs` and run `node tools/headers.mjs`. Put the matching cover first on both pages. Check the desktop and mobile renderings of the cover before publishing.

### Document a visible change

Capture the changed controls on the actual build with disposable accounts. Review the original PNGs for secrets, approval codes, unrelated screens and personal data. Save only the approved images in `assets/screens/v0.x.y/`. Keep the full resolution, include both widths where layout matters and retain a local record of the build and environment. Use a matching test run or compare the exact build to the release tag before describing a capture as evidence.

Put a `## On screen` section near the start of the English note. Describe the action and result, include an inline screenshot with useful alt text and link the image to its original. Link the corresponding Actions run in the same section. State when an image came from a separate local capture. Give the browser width and clarify when replies were scripted. For narrow screenshots, follow the [calendar example](docs/releases/v0.1.10.md). Use linked images with `width="340"` in a centered paragraph. This lets GitHub stack them on a phone. Table cells can shrink each image to about 120 px. At a 390 px viewport, check that each portrait fills the available width and opens its full-size PNG.

In `assets/screens/releases.json`, add the version with its numeric `run` and an `images` object mapping each repository-relative path to the file's SHA-256 digest. For screenshots from several runs, replace `run` with `runs` mapping each of those same paths to its numeric run ID. Describe which steps the script chose and keep private exploration screenshots out of the release. When a release has no visible change, record just `no_ui` with an English explanation. The checker compares filenames, paths, PNG integrity, digests, full-size links and the run reference. A maintainer still needs to inspect the pixels and confirm the capture matches the build.

### Verify and publish

Build from a clean export of the release commit. From the checkout at that commit, run `python -m tools.check_wheel path/to/package.whl` before uploading. The checker compares each package entry with the Git object in `HEAD`. A clean `git status` can hide line endings that differ from the commit. If the check fails, rebuild from the export, regenerate the checksums and verify the files you intend to upload.

Run `python -m tools.check_docs --tag v0.x.y`, `python -m tools.check_gallery`, `python -m tools.check_release_art` and `python -m tools.check_release_screens`. After pushing the tag, use `python -m tools.release_notes v0.x.y RUN_ID` for the GitHub title and body. Open the published page at desktop and narrow widths. Check the cover, each screenshot, the full-size links and the downloads. For documentation fixes on old releases, pin the artwork to its full commit ID using `--art-commit`. Preserve the existing tags and download hashes.
