# Getting started with Ghost Company

Start with a local file you can inspect. Then connect one Mattermost bot and try rejecting a proposal before you approve one. Add a private room only after the owner DM works.

This guide covers v0.8.2. Start in the root of your [Ghost Company source checkout](https://github.com/Sunwood-ai-labs/ghost-company-ai). Use the same revision for the receiver and plugin. Some CLI messages and bot replies are in Japanese. The [disposable lab guide](self-checks.md) shows what has been verified before connecting any account.

## 1. Try the offline demo

Use Python 3.11 or newer and Git. Installation may download dependencies. The demo itself needs no account, model, Docker daemon or network connection.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ghostco --version
ghostco demo --output ../ghostco-demo
cat ../ghostco-demo/hello.txt
```

On Windows, use PowerShell from the same source directory.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\ghostco.exe --version
.\.venv\Scripts\ghostco.exe demo --output ..\ghostco-demo
Get-Content -Encoding utf8 ..\ghostco-demo\hello.txt
```

The demo simulates the DM, model and approval. It runs a fixed program locally and checks for an empty directory before approval, one file containing `テスト` (“test”) afterward, and zero extra runs when the request arrives again. The output directory must be new. Use `ghostco demo` without `--output` to repeat the test in temporary storage.

## 2. Install the required Mattermost plugin

The offline demo is the only step here that can simulate approval. For the connected walkthrough, use Mattermost 10.11.0 or later on Linux amd64. Back up the installation. Download `ghost-company-v0.8.2.tar.gz` from the [release](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.8.2) and compare its SHA-256 with `SHA256SUMS.txt`. To build the archive yourself, use the activated Python environment, Go 1.24.3 or newer and a POSIX shell. Choose an unused archive name.

```sh
python -m pip install .
mkdir -p dist
(
  cd server || exit 1
  CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o ../dist/ghost-drive .
) && ghostco plugin --server dist/ghost-drive --output dist/ghost-company-drive.tar.gz
```

As a system administrator, upload the archive under **System Console → Plugins → Plugin Management**. Upgrade any existing installation under the same ID, `ai.sunwood.ghost-company`. A web-only bundle lacks the server required for private records and shared files. Enable the plugin, check the server logs and reload Mattermost Web over HTTPS.

In a disposable private channel, select **Drive** beside search or **Ghost → Drive** on a narrow screen. Save a small text file in a project folder, reload and compare the contents. Save a second version under the same name and open both versions. Follow the [drive guide](drive.md) to test member access and revocation. Members with read access can see earlier versions too. Folder names do not restrict access.

### Connect the owner’s DM

Use a disposable Linux host with the package installed, a local Docker Engine, the ACL tools and a dedicated Mattermost bot. The receiver connects outbound.

Use a fresh private home for settings, records and source copies. Keep the workspace separate. An approved program can read its contents, so leave out credentials, sockets, browser profiles and unrelated projects. Requests, output and authorized page text can reach the model. Mattermost can retain DMs.

The example assumes Ollama already serves `qwen2.5:3b` locally. Check the image source and digest before use. Replace both Mattermost values with your HTTPS site root without a trailing slash or `/api/v4` and the human owner’s 26-character user ID (lowercase letters and digits).

```sh
umask 077
docker pull python:3.12-slim
export GHOSTCO_HOME="$HOME/.ghostco-trial"
parent="$(mktemp -d)"
export GHOSTCO_WORKSPACE="$parent/work"
mkdir "$GHOSTCO_WORKSPACE"
setfacl -m u:65534:rwx "$GHOSTCO_WORKSPACE"
ghostco setup --base-url http://127.0.0.1:11434/v1 --model qwen2.5:3b
export MM_URL='https://chat.example.invalid'
export MM_OWNER_ID='<owner-user-id>'
ghostco serve
```

Enter the dedicated bot token at the hidden prompt. For unattended use, supply `MM_BOT_TOKEN` through a secret manager. For a remote Chat Completions endpoint, use HTTPS and pass an environment variable name such as `--key-env MY_MODEL_API_KEY` to `setup`. Keep the key value out of commands and files. Setup saves the configuration. The first model request tests connectivity.

### Try a conversation

In a new one-to-one DM with the bot, ask “Answer in one sentence. What is a smoke test?” Reply in the same thread to ask for an example. Start a new top-level message to change topics. Ordinary questions need no command. A text answer does not establish that anything ran.

### Check the approval boundary

1. As the owner, send `!help` in a one-to-one DM with the bot. Look for the command list. Start a new top-level message saying “Write the UTF-8 text テスト to hello.txt in the working directory.”
2. Open the source and execution conditions for the proposed version in the owner DM’s drive. Read the entire Python program, check the runtime and confirm which files it can change. Keep these records private and leave bot-generated versions untouched. In a second terminal, set `GHOSTCO_WORKSPACE` to the same absolute path and check that `test ! -e "$GHOSTCO_WORKSPACE/hello.txt"` succeeds.
3. Reply **in the proposal’s DM thread** with `!reject 1a2b3c4d`, replacing the example with the displayed code. Check `!status` and confirm the file is still absent.
4. Send a fresh request. If the program does exactly what you intend, reply there with `!approve` followed by a space and the new eight-character hexadecimal code. If the source or conditions have changed, stop and review a fresh proposal. Compare the bot’s report with `cat "$GHOSTCO_WORKSPACE/hello.txt"` on the host. Reject unexpected code, including unrelated reads.

Each approval covers one program. It expires after 300 seconds or at the job deadline, whichever comes first. One job can run at a time, with 900 seconds including approvals and up to 24 primary model calls. Busy requests do not queue. Send `!stop` in the original thread to request cancellation. Writes may survive.

Docker mounts the workspace at `/work` and runs as UID/GID 65534 with a read-only root filesystem and loopback networking only. The host does not pull missing images or fall back to local Python. For pytest, build from the source directory with `docker build -t ghostco-pytest:3.12 - < Dockerfile.pytest` and add `--runtime pytest` when starting `ghostco serve`. Review tests and fixtures as executable code. See [Docker limits and recovery](isolation.md).

### Choose a model for a new request

For a local setup, follow [the OpenCode and Ollama guide](harnesses.md). Check each connection on the receiver. In Rin's DM, use `!models` to find the registered names. The [example](../examples/harnesses-opencode-local.json) uses `!models set single office` for Rin and `!models set dev engineering` for Takumi. To ask Rin alone, start a new DM post with Rin’s name and a comma. Try “Rin, when does a 30-minute meeting starting at 10 end?” Open the replies under that post and ask a follow-up there. With the team enabled, this conversation still uses the `single` connection. It cannot run code, browse, or delegate a task. Start a separate request for team work. A saved assignment does not confirm connectivity. The highlighted part is what you can copy and send. No command runs when you select it.

## 3. Prepare Research, Dev and QA

Stop the idle receiver with Ctrl+C before changing modes. Keep the same shell, home and Mattermost settings. Choose a dedicated, non-sensitive Git repository with a committed baseline. Replace the path below. Team jobs copy regular files from `HEAD` and omit uncommitted changes, links and submodules. The baseline limit is 4,096 files and 32 MiB.

```sh
export GHOSTCO_WORKSPACE='/absolute/path/to/trial-repository'
git -C "$GHOSTCO_WORKSPACE" rev-parse HEAD
git -C "$GHOSTCO_WORKSPACE" status --short
config="$(mktemp -d)"
cp examples/roster.example.json "$config/roster.json"
cp examples/checks.example.json "$config/checks.json"
```

Keep the configuration directory outside the repository and writable only by the administrator. Use durable private paths for ongoing service. Review the [roster](../examples/roster.example.json) and [checks](../examples/checks.example.json) before startup. The sample check expects a root-level `settings.json` with numeric `login_timeout_seconds` equal to 30. Adapt it to the project. Each check should verify the required behavior independently and exit nonzero on failure.

### Choose what Research can read

Sharing starts off. The sample roster selects `work`, a registered GitHub notifications page. For a public trial, change Research’s `profile_id` in the copied roster to `public`. This roster entry opens `https://example.com/`. For other public pages, use [a registered page and numbered links in the owner’s DM](desktop-browser.md). It can demonstrate reading a page, but cannot supply evidence about a private project. Insufficient evidence can stop a job before Dev starts.

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
ghostco panel --port 8765
```

Run as a non-root user with Chromium sandboxing enabled. On the same host open `http://127.0.0.1:8765/`, sign in as `admin` with the password printed in the terminal and save permission to share the public page text. Keep the panel local and its output private. Stop the panel after saving. Start the team receiver from the same shell.

```sh
ghostco serve --roster "$config/roster.json" --checks "$config/checks.json"
```

Send `!profile public` in a new owner DM. Reply in that thread with `!check` and then `!ask What is this page for?`. Check the answer against the page. A profile selection in a DM does not change the roster. After a policy change, start a new thread.

For `work` or `personal`, follow [private browser setup](browser.md) first. Use separate non-root Linux accounts for the browser and trusted Research process, a fresh browser profile, manual sign-in and a separate sharing grant. Set `GHOSTCO_BROWSER_UID` on the receiver to the browser account’s numeric UID. Keep Dev and QA away from both accounts and their sessions. Never copy a personal profile. Revocation cannot recall text already sent to a model.

## 4. Register one private room

[Register departments](departments.md) to switch between private rooms in one company. The [resident office guide](resident.md) covers keeping a Windows installation available across sessions.

Stop the idle team receiver. Invite the owner and coordinator bot to a private channel (`P`) or group DM (`G`). Public channels are unsupported. Replace the channel ID and run the following in the same shell.

```sh
export CHANNEL_ID='<mattermost-channel-id>'
ghostco room "$CHANNEL_ID" --output "$config/office.json"
```

This reads membership without posting or inviting anyone. The output file must be new. Compare the channel ID, type and **every** member ID with Mattermost and the [room example](../examples/office.example.json). Keep this file private. Start the receiver only after you approve the list.

```sh
ghostco serve --roster "$config/roster.json" \
  --checks "$config/checks.json" --office "$config/office.json"
```

As the owner, post `!members` and check the roles.

### Discuss a question in the room

For discussion, invite all three employee bots before generating the membership file. If membership has changed, stop the idle receiver and generate a fresh file. Include every member and add the three `speakers` entries as in the [employee bot example](../examples/office-speakers.example.json). Supply their tokens privately as described in [room setup](office.md), then restart with the reviewed file.

Ordinary room conversation does not start a discussion. As the owner, begin a post with one target and `discuss` or `相談`. Try `@qa discuss Which timeout cases should we test?` or `@team discuss What risks should we check first?` for all three roles. Repeat the target and keyword in a thread reply for a follow-up. Answers are visible in the room. Discussion does not run tools, edit files or approve work.

To discuss a document, select a specific version in the room’s shared drive and append your question. For example, use `@dev discuss 〔Login／plan.md／v2〕 Which setting needs to change?` if that version exists. Keep the full-width separators. Choose one UTF-8 .txt, .md or .csv file up to 12 KiB. Share only material suitable for the room and the model. Keep private DM content, execution records and codes out of the room.

### Request work

Send `!qa Run the baseline checks` to test the committed version. Open the coordinator’s new DM thread and inspect the check before approving it. Compare the reported result with the committed input. A failing baseline can be the expected result.

| Start a new room post with | What happens |
| --- | --- |
| `!research` | Research reads the registered source and sends findings privately. |
| `!team` or `!dev` | Research gathers evidence, Dev edits a private copy and QA checks the submitted version. |
| `!qa` | QA checks a read-only copy of Git HEAD. |

For a relevant registered source, try `!team Investigate the login timeout, update settings.json to match the documented value and run the checks.` The room sees your request and progress. Keep sensitive details out of it. Only `MM_OWNER_ID` can direct work, stop it or approve execution. Use the matching coordinator DM for code, approval codes and results. Approve each Dev program and each QA check separately. QA uses a separate read-only copy. One rework cycle is allowed.

## 5. Review a proposal and record a decision

After QA passes, reply `!review` in the original coordinator DM thread. Open the review in that DM’s drive. Check the submitted files, diff and QA result. Follow the page commands, such as `!review 2`, through the last page.

Copy one complete command from the final page into the same DM thread. The short reference identifies the reviewed version in that conversation. For example, `!adopt R-1A2B-3C4D` records acceptance. Use the actual reference shown with `!adopt`, `!decline` or `!revise`. If the version is stale, request `!review` again. A recorded decision cannot be overwritten. Adoption does not authorize execution, apply changes or publish them. Apply reviewed changes manually. A revision needs a fresh request.

For local inspection, copy the full job and patch references from `!status` into `JOB_ID` and `PATCH_REF`. Run `ghostco review "$JOB_ID" "$PATCH_REF"` under the same account and home. The CLI takes the full patch reference beginning with `P`.

### Track an issue or a pull request

An operator can [register a GitHub or Gitea repository](repositories.md#operator-setup) on the receiver. Send `!repo list` to Rin in your private DM. In the thread for the case, send `!repo link hinata issue 1 pr 2`, replacing the alias and numbers. You can also link just the issue or just the PR.

Reply `!repo` in that thread after the PR changes. Open the current commit and check its results before you decide. `!repo unlink` removes only that thread’s association. The lookup is read-only and never approves a run, adopts a revision or updates the remote repository.

### Choose a channel header

In a channel you can edit, select **Company → Channel header**. Preview a drawing or choose a PNG, JPEG or WebP file up to 8 MiB. Check the channel name, then select **Save**. Choose **Default** to restore the original drawing. [See the picker and the saved headers](releases/v0.7.0.md).

### Optional interface settings

Open **Company** beside search, or **Ghost** at the top of a narrow screen. In Japanese, the first shortcut after search is the Company button. The control beside Close switches languages. The local browser panel has its own language setting.

Use `ghostco avatars ./ghost-avatars` to export the coordinator, Research, Dev, QA and crowned CEO avatars into a new directory. Each PNG is 256 pixels square. The command only writes files. Apply a profile picture to its intended account in Mattermost if you want to use it.

## Optional Ghost Bot conversations

On the receiver PC, back up its data and run `ghostco native install`, then `ghostco native check` under the same account and home. Use a registered local model. In the owner's DM with Rin, send `!ghost auto Inspect this order. Eight lamps passed and four are in transit. Have all twelve passed?`. Reply in the same thread to continue. Send `!ghost info` there to check the assignment.

The receiver keeps these conversations separate from operator profiles and the channel drive. See [installation, notes and queue controls](ghost-runtime.en.md) and the [screenshots](releases/v0.8.0.md) before opening the operator console.

## When something stops

- **Room silent** — Check `!help` in the owner DM. Check the room type and exact membership. After a join or departure, generate a new candidate, review it and restart. Use `!pause` and `!resume` for new requests in that room. Omitting `--office` disables groups.
- **Docker cannot write** — Check the selected image and UID 65534 access to the dedicated directory. Keep QA read-only.
- **Unknown outcome** — Leave the workspace on hold. Send `!status` in the original owner DM thread. Have the administrator match the recorded full container ID and `ghostco-<run_id>` name, inspect the exit status and check the files. Preserve evidence before cleanup. A recovered exit code cannot establish which files changed. Never resubmit while the state remains `UNKNOWN`. There is no automatic retry or rollback.

See [room operations and optional employee bots](office.md), [team constraints](team.md), [checks and decisions](workflow.md) and the [project overview](../README.md).
