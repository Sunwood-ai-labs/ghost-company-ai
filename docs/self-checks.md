# Reproduce a request in a disposable Mattermost

[日本語の手順](guides/v0.1.12.md) · [Workflow](../.github/workflows/verify.yml) · [Task inputs](templates/pilot.csv)

Start with the **Disposable integration lab** workflow in Actions. The runs below are independent. Each creates its own Mattermost instance with local accounts and a new workspace on the runner. No personal account, shared workspace, inference key or phone is needed. Leave the capture certificate empty to run without exporting images.

## Who chooses the next action?

In the `meeting` job, a script sends the requests and three employee bots generate replies with a local model. In `journeys`, Playwright follows fixed steps in the Web App. These checks can catch a regression in an ordered sequence. The [independent sessions](live-personas.md) record how five AI agents found their own way through the interface, including wrong turns and retests. The [optional field study](acceptance.md) records human observations separately.

| Suite | What the test does | Evidence |
| --- | --- | --- |
| `natural` | A Japanese DM asks for a file without supplying code. Qwen proposes Python. The client compares the full visible proposal with a small set of allowed operations, then replies to that thread. | [One execution, exact file bytes and no preapproval file events](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597360842) |
| `crew` | The CEO addresses `@all`, confirms the channel notification, opens the private conversation, approves Dev and QA separately and requests `!review`. | [Four browser posts, three model calls and an unchanged checkout](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597553733) |
| `scenarios` | The client runs one isolated task per row of the kit. It uses fixed Python proposals and an offline notification reader to make errors reproducible. | [Twenty measured outcomes](controlled-results.md) |

Chrome runs the Mattermost Web App at **390 × 844 CSS pixels with touch input**. The harness uses the API to provision the site, establish a session, send a readiness probe and read back the actual posts. Task requests, profile selections and votes go through the page's composer and send button. A wrong channel, thread, author, edited prompt or changed proposal fails the check. The tests do not send a second vote after a timeout.

## What the twenty results mean

- **P-01 through P-08** run pytest in Docker. The expected result may be a failing test or an empty test directory. The checker compares the measured counts, failure details and workspace. P-07 runs the baseline and the failed-only selection in the same approved program. P-08 must also save the report.
- **P-09 through P-14** apply a small change in the disposable workspace. The checker inspects the files and the rerun. The last case checks a regression against two versions.
- **P-15 through P-20** select a profile in one DM thread and ask for a summary in a reply. Chrome loads only the selected synthetic HTML through a local route. The browser engine checks its account marker and sharing revision. An independent answer check covers dates in Japan, priorities, categories and a zero count. Any host execution fails these cases.

A pass requires the original DM, a delivered answer in the same thread and the matching host receipt when execution was required. The Actions summary shows elapsed seconds per case, including setup of that case and verification. It excludes the shared server startup and Docker image build. No request, approval number, private URL or message body is included in that table.

The controlled cases measure software behavior. They use no language model. The two separate model runs use Qwen 2.5 3B through local Ollama. Notification pages use an in-process test transport. The `runtime` suite separately exercises Linux user isolation and the browser broker. Neither native app behavior nor a participant's completion rate is measured here.

## Track a changed pull request

The [repository check](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50833563929) runs in the `speakers` job on a separate Mattermost instance. The script creates a private Gitea project, sends `!repo` commands through the Mattermost API and compares the owner DM with the two real commits. It verifies failed, absent and successful check results, a receiver restart, guest isolation and unlinking. Chrome checks the English desktop and Japanese phone-width layouts. No model is needed. Run `python -B -m tools.lab_repository` on an isolated Linux host for the API checks. Set `GHOSTCO_SCREEN_DIR` for both screenshots.

## Check channel illustrations

The [drive test](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50846364862) also switches between Sales and Development, checks each saved picture after a reload and restores both defaults. It tests a custom PNG, permissions, previews and touch selection in Chrome. The five screenshots come from this disposable workspace.

## Run locally on an isolated Linux host

Use Ubuntu 24.04 with Python 3.12, Chrome, Japanese fonts, Git and Docker. Run as an unprivileged user with access to a disposable local Docker daemon. The first run downloads dependencies and public images.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install '.[test,browser]'
docker build -t ghostco-pytest:3.12 - < Dockerfile.pytest
GHOSTCO_BROWSER_CHANNEL=chrome GHOSTCO_SCREEN_DIR="$PWD/.venv/scenarios" python -B -m tools.lab_scenarios
```

The temporary screen directory enables the Web App plugin on this test server. The scenario suite does not export conversations. A successful run ends with `PASS scenarios=20` and `cleanup=true`. A failure prints a case ID or setup step and code locations. Inspect the first failing step before starting another run.

The [original field protocol](acceptance.md) remains separate. These jobs never fill in its CSVs or submit a decision to adopt a patch.
