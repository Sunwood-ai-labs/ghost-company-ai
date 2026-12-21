# Ghost Bot for the owner and the operator

[日本語](ghost-runtime.md) · [Screenshots](releases/v0.8.0.md) · [Evidence by feature, in Japanese](comparison/ghost-v080.md)

Use the coordinator's direct messages for questions and notes. Use the operator console on the host PC to work with identities, schedules, tools and skills. The console has its own storage. It does not mirror private DMs, personal Mattermost plans or files from the shared drive.

## Install the optional runtime

Complete the [Mattermost setup](getting-started.md) first. Use the same OS account and `GHOSTCO_HOME` as the receiver. Back up existing data before upgrading.

```sh
ghostco native install
ghostco native check
```

The installer fetches the [pinned source](https://github.com/EvolvingLMMs-Lab/the-harness/tree/85f00a9693fcbea727bb796b3371e8ecfb4cdabd) for The Harness 0.93.0 and agent 0.7.0, plus seven Python wheels. It verifies each download and the extracted tree before installing. An existing tree is checked in place. To work offline, supply the [listed files](../src/ghostco/native_lock.py) with `ghostco native install --archive source.tar.gz --wheels wheels`. The `check` command cannot install packages or start a host. Ordinary employee requests still work without this runtime.

On Windows, a deeply nested home could prevent the first question from reaching the model. [Update the receiver to v0.8.1](releases/v0.8.1.md) and keep its existing home and thread.

## Ask in a private thread

Only the configured owner can start this workflow. Create a new DM post to the coordinator.

> `!ghost auto Inspect this report. We need 12 lamps. Eight passed and four have yet to arrive. Did all 12 pass?`

The word “Inspect” routes the question to QA. Automatic routing chooses one role by topic. Mixed or unmatched topics go to the coordinator. Auto routing requires a loopback first hop or a registered local OpenCode route. Check where any local proxy forwards data. If the selected connection is remote, automatic routing stops.

Choose a role explicitly with `!ghost single`, `!ghost research`, `!ghost dev` or `!ghost qa` followed by the question. Check employee connections with `!models`. Follow up in the same thread without a prefix. A thread keeps its role and connection. Start a fresh post after changing either. Each question can have up to 4,000 characters. The assigned model receives the question and up to 15 recent exchanges within 12,000 characters of history. The bridge blocks tools, code execution and approvals.

| Reply | Result |
| --- | --- |
| `!ghost info` | Show the last recorded role, model, result and reported token counts for this thread. |
| `!ghost remember stock Count only lamps that passed inspection.` | Save a private note for this thread. |
| `!ghost notes` or `!ghost recall stock` | List the notes or display the selected text. |
| `!ghost use stock We need 19. Thirteen passed. Seven are in transit. How many more must pass?` | Send this note and question to the model when the thread is idle. Expect six. |
| `!ghost forget stock` | Remove the note. Previous posts, replies and information already sent to a model remain. |

Saving, listing, recalling and forgetting notes do not call a model. Each thread holds up to 12 notes. Names allow 24 characters. Use one line of up to 240 characters per note, without links, mentions or commands.

### Waiting questions

The receiver accepts four active Ghost conversations including paused ones, with up to five waiting questions each.

- `!ghost pause` holds the queue. The current answer can finish. `!ghost queue` lists references.
- Replace `REF` with the reference beginning with `Q-`. Use `!ghost first REF`, `!ghost edit REF new question` or `!ghost remove REF`. When paused and idle, `!ghost send REF` sends just that item.
- `!ghost resume` continues the queue. `!ghost clear` cancels waiting questions. `!stop` also stops the current turn in the bridge. A remote provider may still process data it has received.
- After a receiver restart, unstarted requests stay paused for review. Resuming checks the original post, owner, conversation, expiry and connection again. Interrupted work is not replayed automatically.

## Manage an operator profile

Start the console in a terminal on the host PC.

```sh
ghostco native --profile sales console serve
```

In a second terminal on that PC, run the following commands.

```sh
ghostco native --profile sales console status
ghostco native --profile sales console open
```

Open **Calendar** for plans and activity. **Customizations → Behavior Tree → Simulate** predicts a branch without running a task. Under **Skills**, compare two revisions before restoring a program. Undo restores program source. A separate `SKILL.md` keeps its current text.

Use `ghostco native --profile sales console stop` when finished. Keep authenticated launch URLs private. The listener runs on 127.0.0.1. The default idle limit is 7,200 seconds. To set a limit from 10 to 86,400 seconds, add `--idle-seconds 600` to `serve`. Active jobs, queued work and pending approvals can keep a host alive. A saved schedule cannot guarantee execution while the host is offline.

**Use different profiles for unrelated work.** An upstream identity can use background from its other conversations. The default profile lives under `native/operator` and the sales example uses `native/operator-sales`. Use a lowercase letter followed by up to 31 lowercase letters, digits or hyphens. Profiles separate data directories. The operating system account still determines permissions.

### Register a local model and inspect identities

Stop the console before enrolling a model. Substitute an installed Ollama tag. Supply the same `--origin http://127.0.0.1:11434` on both model commands if you need to change the port.

```sh
ghostco native --profile sales local qwen3:4b-instruct-2507-q4_K_M
ghostco native --profile sales probe qwen3:4b-instruct-2507-q4_K_M
ghostco native --profile sales run ghost list --json
ghostco native --profile sales run agent status --all --json
```

`local` adds a choice for this operator. `probe` sends one fixed prompt and checks the response and model fingerprint. Neither command changes the [employee assignments](harnesses.md). The `ghost status` and `agent status` commands inspect identities and their trees. Use `console status` for the host process.

### Check a local OpenCode connection

Use an existing installation of OpenCode and Ollama. If OpenCode is outside your PATH, set `GHOSTCO_OPENCODE_BIN` to the absolute path of its executable. On Windows, select the `.exe` file.

```sh
ghostco native acp-check qwen3:4b-instruct-2507-q4_K_M --origin http://127.0.0.1:11434
```

This command uses the upstream ACP client in a temporary directory. It checks a fresh challenge string and verifies the local model fingerprint before and after the request. It denies tool use, skips account enrollment and leaves employee assignments unchanged. Omit `--profile`.

Some upstream discovery commands cache a catalog or prepare additional software. Use this check to test an existing installation without installing a client.

With the host stopped, `ghostco native --profile sales clone source target` creates a new identity from an existing one. It copies personality, avatar, skills, tests and disabled versions of additional reactions. It leaves out memory, chat history, connections and credentials. Review the content of skills for private information before copying them.

### Operator privileges and integrations

Use `ghostco native --profile sales run chat` to open the terminal chat. Type `/ghost` or `/agent` to open the identity picker. Press Esc to return. First use may prompt for setup.

Use `ghostco native run ghost --help` to check the pinned CLI. Legacy free text can become a message. To use the SDK in a trusted Python file, run `ghostco native --profile sales script example.py`. The existing `ghostco ghost` commands keep their own offline environment.

The CLI, scripts and console have the operator’s OS permissions. Mattermost approvals do not govern them. Browsing ACP choices in this console reads saved entries only. Establish which external clients, credentials and costs you authorize before connecting a provider.

### Keep Grok updates in the chosen profile

When starting `run`, `script` or `console serve`, `ghostco native` sets the child's `GROK_HOME` to the selected profile's `.grok` directory. With `--profile sales` the location under `GHOSTCO_HOME` is `native/operator-sales/.grok`. The default is `native/operator/.grok`. Selecting a profile does not install Grok or copy login data.

The npm installer can write executables and settings outside its package directory. Ghost Company checks for redirects through `.grok`, `bin` and `config.toml`, and rejects a hard-linked settings file at startup. If a check fails, leave the shared files intact and choose a fresh profile. This setting does not restrict operating system permissions or apply to a tool that overrides the location or runs outside Ghost Company.

### Pass one task from another app

A trusted MCP client can start `ghostco native --profile sales run mcp serve` over standard input and output. The fixed version lists 11 tools including package installation and screen observation. Restrict client access accordingly. No persistent client configuration is installed by this command. Submitting work can start an upstream host. Check its status after disconnecting.

The [one-off task test](../tools/lab_native_mcp.py) uses `run_task` with `workspace` set to `none` and scripted model replies. An optional `budget` accepts an object such as `{"max_model_calls":2,"max_wall_seconds":8}`. Scalars and arrays were rejected. A `chat` field does not route this task to a Ghost conversation.

### Check unattended task permissions

[An isolated CLI test](../tools/lab_native_headless.py) stopped before inference when no workspace choice was supplied. **An operator task using `--workspace none` could still read an ordinary text file outside the working directory.** A synthetic sensitive file required approval and was denied without a terminal. The scripted model then produced a final answer and the command returned zero. Inspect individual operation results. Use a separate OS account with restricted file access when data must be kept private. The owner DM's `!ghost` command does not execute programs.

### Check for revisions to shared sources

Run the [example](../examples/commons_review.py) from the repository root. It creates two fictional files in a temporary directory. The check fails first for unread files and then for a revision after reading. It passes after the script reads the revised file again. The example makes no model calls and sends nothing externally.

```sh
ghostco native --profile review-demo script examples/commons_review.py
```

Only operator scripts launched with `ghostco native … script` can import `ghostco_review`. Run only trusted code. Give `SourceReview` pairs of operator-assigned assignee IDs and paths to UTF-8 text files in native Commons.

Call `read` to get each file’s text. Call `require_current()` just before use. It returns a tuple of texts in declaration order if all files have been read and still match. Otherwise, `IncompleteReview` reports one-based file numbers in the tuples `unread`, `changed`, and `unavailable`. Repeat `read` for each changed or unavailable file. Pass on the returned text to avoid reopening a path that may have changed since the check.

The check cannot distinguish identical saves or prevent concurrent writes. It does not prove that anyone understood, accepted, or sent the material. It never runs automatically and does not cover Drive or DMs.

## Local reports

These local checks work without the optional runtime. They do not call a model.

- `ghostco native capacity . --min-free-percent 15` groups up to 16 paths by volume, reports totals and free space, and flags volumes with less than 15% free. It uses input numbers in place of paths. The current directory is the default. Use `--json` for byte counts. Warnings still return success.
  - Add `--report inspection-01.md` to save a UTC timestamp and the table in a new file in the current directory. Use up to 80 letters, digits, underscores or hyphens before `.md`. Existing files are protected.
  - The command runs once and sends nothing. Review the contents and destination before saving a copy to the [room’s shared storage](drive.md).
- To hand off a report, use `--report` with `--json`. This adds `report_sha256` and `report_utc` to the usual JSON. Keep the original JSON separately in a trusted location. Leave shared evidence untouched until you verify it. This PowerShell example checks a claim of one warning.

  ```powershell
  $measurement = ghostco native capacity . --min-free-percent 20 --report inspection.md --json
  if ($LASTEXITCODE -ne 0) { throw "Capacity measurement failed" }
  $measurement | ghostco native capacity-check inspection.md --warnings 1
  ```

  `capacity-check` reads one JSON object from standard input (UTF-8 without a BOM, up to 16,384 bytes). The example pipes ASCII-only JSON. The command checks the named report in the current directory against the original JSON. It recalculates the warning count from the recorded byte counts and compares it with `--warnings`. Append `--json` for JSON output.

  Exit codes are 0 for a match, 1 for a count mismatch, and 2 for invalid input or an invalid report. The check uses no model, takes no new measurements, sends nothing, and schedules nothing. The hash cannot authenticate the person who took the measurement. A recipient who replaces both files can defeat the check.

- `ghostco native lessons --since 2026-01-01 --until 2026-01-31 --limit 10` reads UTF-8 JSON lines on standard input. Use a range of up to 31 inclusive days. Limits are 1,000 lines and 131,072 bytes.

```json
{"date":"2026-01-03","role":"qa","attempt":"a600001","issue":"quantity","corrected":true}
```

Use `single`, `research`, `dev` or `qa` and an attempt ID with `a` and six digits. Issue names are `read_coverage`, `wrong_version`, `quantity`, `missing_check` and `time_conflict`. Do not include original messages. Groups with two distinct attempts or an explicit correction are eligible. The report returns up to 20 review candidates with source line numbers, unverified hypotheses, next steps and acceptance criteria. It cannot change policies or install a skill.

Add `--compare-from 2026-01-16` to split counts by role and issue before that date and from that date onward. Choose a date after `--since` and no later than `--until`. The same role, issue and attempt ID cannot span the boundary. These counts cover submitted candidates only. Evaluating an intervention requires comparable tasks and complete records on both sides, including attempts without corrections.

[Remaining field tests](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/22) include external accounts, long-running schedules, learning outcomes and desktop integration.
