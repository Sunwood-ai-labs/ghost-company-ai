![Ghost Company — One human CEO. Four AI ghosts.](assets/readme-header.svg)

[![Checks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml/badge.svg?branch=develop)](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml) [![Release](https://img.shields.io/github/v/release/Sunwood-ai-labs/ghost-company-ai?color=51469c&label=Release)](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/latest) [![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-38798b)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/pyproject.toml) [![MIT license](https://img.shields.io/badge/License-MIT-15705e)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/LICENSE)

[![English](https://img.shields.io/badge/English-51469c)](README.md) [![日本語](https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-74778a)](README.ja.md)

# Ghost Company

**Ask for a fix in a Mattermost thread. Review the code in a private DM.**

Ghost Company is a self-hosted coding assistant for one human decision-maker and four AI teammates. A request in a registered room starts a sequence of research, development and independent QA. Teammates can follow progress in the room. Only the configured owner can authorize execution.

[Try the local demo](#try-the-local-demo) · [Connect Mattermost](docs/getting-started.md) · [Download v0.3.1](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.3.1) · [What changed](docs/releases/v0.3.1.md) · [Employee runtimes](docs/harnesses.md) · [15 browser tests across five roles](docs/journey-results.md) · [Test results](docs/controlled-results.md) · [Roadmap](docs/roadmap.md) · [Task progress](docs/tasks.md) · [Issues](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues)

<p align="center">
  <a href="assets/screens/en/room.png"><img src="assets/screens/en/room.png" alt="Mint workspace with the CEO's login-timeout request and six replies on the right"></a>
</p>

*The CEO asks why logins time out. The team replies in one thread, and Rin opens a private route to the proposed change. This screenshot uses Mint. The default is Pastel.*

Select any screenshot to open it at full size. The [Web App trial](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50591245797) used Mattermost Team Edition 10.11.0, disposable accounts, scripted model replies and Chrome at desktop and 390 px widths. We test [live model inference](docs/inference-lab.md) separately.

## Meet the team

Open **Company** beside the search box. On narrow screens, use **Ghost**. Switch languages with the button next to **Close**. Ghost Company remembers that choice in this browser. Mattermost has its own language setting. Existing posts, approval text, code and plan titles keep their original language.

<p align="center">
  <a href="assets/screens/en/home-owners.png"><img src="assets/screens/en/home-owners.png" alt="The Company menu, including the language button beside Close" width="266"></a>
  <a href="assets/screens/en/roles.png"><img src="assets/screens/en/roles.png" alt="The crowned CEO and four teammates, with roles and responsibilities" width="266"></a>
  <a href="assets/screens/en/skills.png"><img src="assets/screens/en/skills.png" alt="Takumi's input-validation skill with its draft and source" width="266"></a>
</p>

| Teammate | Role | What happens when you ask |
| --- | --- | --- |
| **Rin** | Coordinator | Receives the request and sends approvals, results and the private thread link to the owner. |
| **Shiori** | Research | `@research` checks a registered source that you have agreed to share. |
| **Takumi** | Development | `@dev` runs the full workflow and proposes a change in a separate copy. |
| **Mio** | QA | Checks the submitted revision in a read-only copy. A standalone `@qa` checks the registered Git baseline. |

Use **Skills** to search nine request templates by keyword or role. You can read the source and edit a draft before sending. To add one to a room, close the thread and use the empty main composer. The crowned Ghost is the human CEO. The plugin never changes your profile picture.

## Get a second opinion

Select **Company → Owner tools** or message Rin with `!desk`. To compare independent answers, start a new DM thread with `!consult Which tests cover the login timeout?`. Each assigned role receives only your question. No files are opened or changed.

Use **Open latest case in DM** to return to the matching ticket. Reply `!usage` there to see calls and tokens by role. Prices are estimates when configured. Missing prices stay unknown.

<p align="center">
  <a href="assets/screens/en/owner-tools.png"><img src="assets/screens/en/owner-tools.png" alt="Owner tools in the room, showing the private case shortcut and the instructions for asking independent advisers" width="320"></a>
</p>

The [new Company menu and Owner tools](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50607540517) were captured with live model inference in an isolated Mattermost Web session. [Explore all seven commands](docs/owner-tools.md) or [check the status of each development task](docs/tasks.md).

## Follow a request from chat to review

> @team Logins sometimes fail after one second. Check the documented timeout, propose a fix and test it.

Use `@team` in a registered group DM or private channel. The alias `@all` may also notify people in Mattermost. Open the replies beneath the request to see who is working and which approval is due.

<p align="center">
  <a href="assets/screens/en/thread.png"><img src="assets/screens/en/thread.png" alt="The room thread shows separate Dev and QA approval requests and a shortcut to the DM" width="266"></a>
  <a href="assets/screens/en/cases.png"><img src="assets/screens/en/cases.png" alt="A completed case with separate links to the room and the private thread" width="266"></a>
  <a href="assets/screens/en/review.png"><img src="assets/screens/en/review.png" alt="A private test report showing the proposed timeout change from 1 to 30 and a passing QA result" width="266"></a>
</p>

1. **Locate the case.** Select **Open this case in DM** or use **Cases → Open private thread**. People in the room can see progress. The private shortcut is for the requester.
2. **Check each proposed run.** Read the full Python program and runtime details. In the matching DM thread, reply with `!approve <code>` or `!reject <code>`. Development and QA require separate approvals. Use `!status` to check progress or `!stop` to request a stop.
3. **Read the diff.** Send `!review` in the same DM after QA passes. In this example, the proposed timeout changes from 1 to 30 seconds. Use `!adopt`, `!decline` or `!revise` with the displayed revision to record one decision. The original repository stays untouched. A maintainer applies accepted changes separately.

You can start with one dedicated bot in a DM. Add a [roster and checks](docs/getting-started.md#3-prepare-research-dev-and-qa) for the three-stage flow. Separate [speaker accounts](examples/office-speakers.example.json) let each teammate post under their own name.

## What happens if the last message never arrives?

Reply with `!status` in the original DM. Check the job state, the delivery status and the recorded file changes before sending a new request. In the [recovery test](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50610697373/job/156166173135), the server rejected the last message. After a restart, the bot reported both the completed job and the failed delivery. The file contained exactly one append.

## Try the local demo

Install Git and Python 3.11 or newer. Choose a new output directory. Installation downloads dependencies. The demo itself runs offline.

```sh
git clone --branch v0.3.1 --depth 1 https://github.com/Sunwood-ai-labs/ghost-company-ai.git
cd ghost-company-ai
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ghostco demo --output ../ghostco-demo
cat ../ghostco-demo/hello.txt
```

The demo simulates the DM, model and approval with a fixed local script. It checks that the folder is empty before approval, that `hello.txt` contains `テスト` (“test”) afterward, and that redelivery creates no additional run. See the [PowerShell commands](docs/getting-started.md#1-try-the-offline-demo) for Windows.

For real use, follow the [Mattermost and Docker setup](docs/getting-started.md#2-connect-the-owners-dm). You need a dedicated Linux execution host, Docker, a model endpoint and a Mattermost bot. For the workspace shown here, verify the [Web App plugin](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/download/v0.3.1/ghost-company-v0.3.1.tar.gz) against `SHA256SUMS.txt` in the release. Ask your Mattermost administrator to upload and enable it in the System Console, then reload the Web App. The native mobile apps keep their own interface.

To export the five optional 256 px avatars, run `ghostco avatars ./ghost-avatars` with a new destination. The human owner's avatar is `ceo.png`.

## Plan work and choose your colors

Use **Calendar** for a day, week, month or year view. **Schedule** groups each repeating series in one row. Plans use Japan time and belong to your Mattermost account. A draft copies the title and start time. The private note stays out. You choose when to send it. Plans never trigger an automatic run.

<p align="center">
  <a href="assets/screens/en/calendar.png"><img src="assets/screens/en/calendar.png" alt="Monthly calendar with the selected date and a plan assigned to Mio" width="266"></a>
  <a href="assets/screens/en/schedule.png"><img src="assets/screens/en/schedule.png" alt="A weekly series shown once in the searchable schedule" width="266"></a>
  <a href="assets/screens/en/colors.png"><img src="assets/screens/en/colors.png" alt="Five palettes, with Pastel selected" width="266"></a>
</p>

Choose **Pastel**, **Violet**, **Mint**, **Apricot** or the native **Mattermost** theme in **Colors**. **Guide** controls the wallpaper separately. Browser appearance preferences stay on this device. Personal plans follow your account.

## Read diagrams in the conversation

Use Markdown for headings, lists, quotes and tables. Open a long post with **Show more**. The plugin draws supported `mermaid` and `sysml` blocks locally. **Show source** reveals the original text. Try the [copyable examples](docs/diagrams.md). SysML supports a subset of v2 packages, part definitions, part usages and connections.

<p align="center">
  <a href="assets/screens/en/mermaid.png"><img src="assets/screens/en/mermaid.png" alt="A Markdown table and Mermaid flowchart in a chat reply" width="318"></a>
  <a href="assets/screens/en/sysml.png"><img src="assets/screens/en/sysml.png" alt="Expanded post with Mermaid and a SysML v2 parts diagram plus a zoom control" width="318"></a>
</p>

## Control what Research can read

Open **Company → Settings and sharing** for instructions. On the machine that owns the browser, run `ghostco panel` and open the local address it prints on that same machine. Use the links in the panel header to switch languages.

<p align="center">
  <a href="assets/screens/en/panel.png"><img src="assets/screens/en/panel.png" alt="Local browser settings with separate work, personal and public sharing choices"></a>
</p>

Sign-in and sharing are separate. Work and personal profiles require OS user isolation. Grant access only to pages you intend to send to your configured model. Revoking permission stops later sharing. Previously sent text cannot be recalled.

## Operational limits

- **One active job.** A request gets up to 900 seconds and 24 primary model calls. Approval expires after five minutes or when the job deadline arrives, whichever comes first. A stopped job may already have written files.
- **Uncertain results.** When the status is `UNKNOWN`, further runs on that workspace pause. Check `!status` in the original thread before taking action. See [recovery steps](docs/getting-started.md#when-something-stops).
- **Data handling.** Mattermost may retain DMs. The configured model can receive requests, tool output and authorized page text. Keep secrets, personal profiles and unrelated files out of the workspace.
- **Scope.** The workflow uses fixed roles. Compare [82 Ghost Bot features and 94 M3 Code features](docs/comparison.md), with source links and a separate inventory of command and tool definitions. [Upstream Ghost commands](docs/upstream.md) use an isolated local environment.

## Contribute and verify

[Contribution guide](CONTRIBUTING.md) · [Issue tracker](docs/tasks.md) · [Verification record](docs/verification.md) · [Releases](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases) · [MIT license](LICENSE)

```sh
python -m pip install '.[test,browser]'
python -m pytest -q tests
node --test tests/test_*.cjs
python -m tools.check_docs --tag v0.3.1
python -m tools.check_gallery
python -m tools.check_release_screens
ruff check src tests tools
```

The [integration lab](.github/workflows/verify.yml) uses isolated Ubuntu runners. It runs [two model-backed requests and twenty controlled tasks](docs/self-checks.md) in the Web App using Chrome with touch input at 390 × 844. No personal account or device is required. The [original field study](docs/acceptance.md) is optional. Changes land on `develop` and verified releases are tagged on `main`. See the [Japanese edition](README.ja.md) for the complete operator reference.
