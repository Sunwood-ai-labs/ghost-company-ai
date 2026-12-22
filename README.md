![Ghost Company — One human CEO. Four AI ghosts.](assets/readme-header.svg)

[![Checks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml/badge.svg?branch=develop)](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml) [![Release](https://img.shields.io/github/v/release/Sunwood-ai-labs/ghost-company-ai?color=51469c&label=Release)](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/latest) [![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-38798b)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/pyproject.toml) [![MIT license](https://img.shields.io/badge/License-MIT-15705e)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/LICENSE)

[![English](https://img.shields.io/badge/English-51469c)](README.md) [![日本語](https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-74778a)](README.ja.md)

# Ghost Company

**Ask four AI teammates for help in Mattermost. Keep the conversation short and the work in shared folders.**

The human owner sets priorities and approves each run. Rin handles requests, Shiori looks things up, Takumi proposes changes and Mio checks the submitted revision. In a private room, ask for opinions on a specific document or send the team a task. Execution decisions stay in the owner’s direct messages.

[Try the local demo](#try-the-local-demo) · [Connect Mattermost](docs/getting-started.md) · [Download v0.8.3](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.8.3) · [What changed](docs/releases/v0.8.3.md) · [Employee runtimes](docs/harnesses.md) · [15 scripted browser tests](docs/journey-results.md) · [Five AI agents exploring Mattermost (Japanese)](docs/live-personas.md) · [Test results](docs/controlled-results.md) · [Roadmap](docs/roadmap.md) · [Task progress](docs/tasks.md) · [Issues](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues)

**Ask a Ghost Bot in a private thread.** Once the [optional runtime](docs/ghost-runtime.en.md) is installed, send `!ghost auto` followed by a question in your DM with Rin. Keep a note for that conversation or manage its waiting questions. [See the DM and operator console](docs/releases/v0.8.0.md).

**Which commit passed?** Keep the brief in the shared drive and [link its GitHub or Gitea issue and pull request](docs/repositories.md) in Rin’s private thread. Reply `!repo` to compare the original commit with the current one and see checks for that revision.

**Find the right channel at a glance.** Open **Company → Channel header** to [choose an illustration](docs/releases/v0.7.0.md) or upload your own. Sales and Development can share a project without sharing a header.

<p align="center">
  <a href="assets/screens/v0.4.3/meeting.png"><img src="assets/screens/v0.4.3/meeting.png" alt="Research, Development and QA suggest preparations for a meeting of twelve in a Mattermost thread"></a>
</p>

*The team is preparing a meeting for twelve. The owner asks Shiori to repeat just the venue. Her reply gives the room name, and nothing else.* [Read the test record](docs/releases/v0.4.3.md).

## One company, four departments

In [Komorebi Works](docs/department-trial.md), Sales had 20 lamps for 24 visitors. Development had four possible replacements. Quality could only start testing them after the scheduled opening. Four colleagues reported in one thread, where the CEO decided to wait.

[![Two departments in the English switcher and a draft still in the Operations composer](assets/screens/v0.5.0/member.png)](assets/screens/v0.5.0/member.png)

[Register departments](docs/departments.md) · [Keep an office on a Windows PC](docs/resident.md) · [Ask an employee to read a registered page](docs/desktop-browser.md)

<p>
  <a href="assets/screens/v0.5.0/readiness.png"><img src="assets/screens/v0.5.0/readiness.png" alt="Rin recommends holding the opening until the lamps pass inspection" width="340"></a>
  <a href="assets/screens/v0.5.0/menu.png"><img src="assets/screens/v0.5.0/menu.png" alt="A check in the owner's DM returns the numbers of available links" width="340"></a>
</p>

*Left, the corrected answer in a separate deadline test. Right, how to choose a page in Rin’s DM. These are scripted browser captures. The [five AI participants](docs/department-trial.md) chose their own actions in a separate session.*

## Work from the same revision

Choose **Drive** beside search or **Ghost → Drive** on a narrow screen. Open a folder, search by filename and pick the revision to discuss. Use **Discuss this version** to prepare a draft in the current private room. Add your question and send it when ready. The three speakers can read the selected text. They cannot see files in your separate bot DM through that reference.

<p align="center">
  <a href="assets/screens/v0.4.0/drive-en.png"><img src="assets/screens/v0.4.0/drive-en.png" alt="English drive with search results, author and revision numbers for a project document"></a>
</p>

Choose **Open file** on a proposal to read the revision the team used. Choose **Open latest** to see what changed, then close the file to return to the conversation.

<p align="center">
  <a href="assets/screens/v0.4.3/cited.png"><img src="assets/screens/v0.4.3/cited.png" alt="The first revision cited in the meeting offers a shortcut to the latest version" width="340"></a>
  <a href="assets/screens/v0.4.3/latest.png"><img src="assets/screens/v0.4.3/latest.png" alt="The same notice with version 2 selected in the revision history" width="340"></a>
</p>

The selected version stays explicit even if someone saves a newer one. The [setup and access guide](docs/drive.md) covers room membership, file limits and backups. Install the **Linux amd64 server plugin and matching receiver** together when upgrading from v0.3.

<p align="center">
  <a href="assets/screens/v0.4.0/sidebar.png"><img src="assets/screens/v0.4.0/sidebar.png" alt="Narrow Mattermost sidebar with icons for chat, town square, engineering and announcements and a lock on private rooms" width="266"></a>
  <a href="assets/screens/v0.4.2/handover.png"><img src="assets/screens/v0.4.2/handover.png" alt="Rin separates room booking and reception into two pending tasks without being asked for Markdown" width="266"></a>
  <a href="assets/screens/v0.4.2/permission.png"><img src="assets/screens/v0.4.2/permission.png" alt="The private request identifies the developer’s working copy, the files to inspect and two masked choices" width="266"></a>
</p>

**From left to right** · A lock marks the private room. Rin turns a handover into two tasks. In a different thread, the owner can inspect the source and execution terms before allowing one change to a working copy.

Select any screenshot for its full resolution. We used disposable Mattermost accounts and Chrome on desktop and at narrow widths. See [the conversations and files in v0.4.0](docs/releases/v0.4.0.md) and [the commands and model checks in v0.4.1](docs/releases/v0.4.1.md). The [earlier workspace tour](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50591245797) below uses scripted replies. [How we tested the new replies](docs/releases/v0.4.2.md)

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

## Choose a model for each employee

Rin can answer a question about a room booking with Qwen while Takumi uses GLM for code proposals. Both can run through OpenCode on the receiver. The [local configuration](examples/harnesses-opencode-local.json) calls these connections `office` and `engineering`.

In your DM with Rin, send `!models` to see the names your administrator registered. Send `!models set single office` for Rin or `!models set dev engineering` for Takumi. Start a new conversation to use the change. Earlier threads keep their original assignment.

<p align="center">
  <a href="assets/screens/v0.4.3/models.png"><img src="assets/screens/v0.4.3/models.png" alt="Rin confirms the change for new solo requests, shows the model ID and explains that the connection is untested" width="340"></a>
  <a href="assets/screens/v0.4.3/answer.png"><img src="assets/screens/v0.4.3/answer.png" alt="A new request asks which label to select at reception. Rin replies LANTERN" width="340"></a>
</p>

Saving a connection does not test it. The second screen shows a separate question sent to local Qwen through OpenCode. Rin read the invitation and answered **LANTERN**. [Set up an employee connection](docs/harnesses.md) · [See the checks](docs/releases/v0.4.3.md)

### Who uses which model?

Send `!models` to see all four assignments. Check each row for a missing credential or local service. Open the private record for full identifiers. If you need a list of tasks, ask a question like “What are the two things I should prepare?” Rin can reply with a heading and two bullets.

[![An English DM lists four employees and their connections. Longer details stay in a private file](assets/screens/v0.4.2/directory.png)](assets/screens/v0.4.2/directory.png)

## Get a second opinion

Select **Company → Owner tools** or message Rin with `!desk`. To compare independent answers, start a new DM thread with `!consult Which tests cover the login timeout?`. Each assigned role receives only your question. Open the private report from Rin’s reply. No files are opened or changed.

Use **Open latest case in DM** to return to the matching ticket. Reply `!usage` there and open the linked usage record to see calls and tokens by role. Prices are estimates when configured. Missing prices stay unknown.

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
  <a href="assets/screens/v0.4.2/decision.png"><img src="assets/screens/v0.4.2/decision.png" alt="Rin identifies the case and the chosen revision and reports that adoption has been recorded without applying it" width="266"></a>
</p>

1. **Locate the case.** Select **Open this case in DM** or use **Cases → Open private thread**. People in the room can see progress. The private shortcut is for the requester.
2. **Check each proposed run.** Open both the Python source and the conditions named in the owner DM. Read the exact versions before replying `!approve <code>` or `!reject <code>` in that thread. Development and QA each need a separate approval. Check progress with `!status` or request a stop with `!stop`.
3. **Read the diff.** After QA passes, reply `!review` and open the private record. Use `!review 2` for the next page. The final page gives you a short reference. Send the listed `!adopt`, `!decline` or `!revise` command to record one decision. A maintainer can [apply the accepted patch in a new worktree](docs/delivery.md).

You can start with one dedicated bot in a DM. Add a [roster and checks](docs/getting-started.md#3-prepare-research-dev-and-qa) for the three-stage flow. Separate [speaker accounts](examples/office-speakers.example.json) let each teammate post under their own name.

## What happens if the last message never arrives?

Reply with `!status` in the original DM. Check the job state, the delivery status and the recorded file changes before sending a new request. In the [recovery test](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50610697373/job/156166173135), the server rejected the last message. After a restart, the bot reported both the completed job and the failed delivery. The file contained exactly one append.

## Try the local demo

Install Git and Python 3.11 or newer. Choose a new output directory. Installation downloads dependencies. The demo itself runs offline.

```sh
git clone --branch v0.8.3 --depth 1 https://github.com/Sunwood-ai-labs/ghost-company-ai.git
cd ghost-company-ai
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ghostco demo --output ../ghostco-demo
cat ../ghostco-demo/hello.txt
```

The demo simulates the DM, model and approval with a fixed local script. It checks that the folder is empty before approval, that `hello.txt` contains `テスト` (“test”) afterward, and that redelivery creates no additional run. See the [PowerShell commands](docs/getting-started.md#1-try-the-offline-demo) for Windows.

Follow the [Mattermost and Docker setup](docs/getting-started.md#2-install-the-required-mattermost-plugin). Download the [Linux amd64 plugin](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/download/v0.8.3/ghost-company-v0.8.3.tar.gz) and compare its SHA-256 with `SHA256SUMS.txt` from the release. A Mattermost administrator can upload and enable the plugin in the System Console. Reload the Web App. The native mobile apps keep their own interface.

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
- **Data handling.** Mattermost may retain DMs. The configured model can receive requests, selected document text, tool output and authorized page text. Keep secrets, personal profiles and unrelated files out of the workspace.
- **Scope.** The workflow uses fixed roles. Compare [82 Ghost Bot features and 94 M3 Code features](docs/comparison.md), with source links and a separate inventory of command and tool definitions. [Ghost Bot verification](docs/comparison/ghost-v080.md) lists the entry point and limits for each feature. The [older management commands](docs/upstream.md) use a separate Python environment.

## Contribute and verify

[Contribution guide](CONTRIBUTING.md) · [Issue tracker](docs/tasks.md) · [Verification record](docs/verification.md) · [Releases](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases) · [MIT license](LICENSE)

```sh
python -m pip install '.[test,browser]'
python -m pytest -q tests
node --test tests/test_*.cjs
python -m tools.check_docs --tag v0.8.3
python -m tools.check_gallery
python -m tools.check_release_screens
ruff check src tests tools
```

The [integration lab](.github/workflows/verify.yml) uses isolated Ubuntu runners. It runs [two model-backed requests and twenty controlled tasks](docs/self-checks.md) in the Web App using Chrome with touch input at 390 × 844. No personal account or device is required. The [original field study](docs/acceptance.md) is optional. Changes land on `develop` and verified releases are tagged on `main`. See the [Japanese edition](README.ja.md) for the complete operator reference.
