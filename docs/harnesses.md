# Choose an agent runtime for each employee

Open **Ghost Company → Owner tools → Employee runtimes** in Mattermost. In your private conversation with the coordinator, send `!models`. It lists the employees, assigned connection names and target IDs. Keep provider keys on the receiver. Anyone who can see the room can read the instructions. Only the registered owner can change the assignments by DM.

## One request, several tools

An employee is a role. A connection selects a driver and a model. The receiver takes a snapshot of all four assignments when a new request starts. A reply to an earlier DM keeps the same connections as its original request. Restarting the receiver drops in-memory DM history. The service retains the chosen assignments on disk.

| Employee | Role | What uses the connection |
| --- | --- | --- |
| Rin | `single` | Ordinary single-agent DMs, including follow-up questions. Routing and approval checks do not call a model. |
| Shiori | `research` | Reads an authorized page, including a profile question. Only choose a service that may receive that material. |
| Takumi | `dev` | Proposes code and explains results. The receiver shows the owner the exact Python it would execute. |
| Mio | `qa` | Gives independent advice in `!consult`. Registered checks alone determine the QA verdict. |

A team request goes from Research to Development to independent QA. `!consult` starts one text-only request per specialist in parallel. Each sees the question and its own instructions. The model receives no new file, approval or delegation permissions. The receiver retains the deadline, role limits, shared budget of 24 calls and stopping authority. An unavailable service stops its request. There is no automatic change to another model.

## Configure the receiver

With the receiver stopped, review [the example](../examples/harnesses.json). Each name under `instances` is a choice you authorize the owner to select. Remove unused connections. A role inherits `default` unless listed in `roles`. The receiver also accepts `setup` as a connection value to keep a model registered by `ghostco setup`. Installations without a runtime registry continue using their previous configuration.

| Target form | Runtime and credentials |
| --- | --- |
| `opencode/NAME` | OpenCode CLI. Put a native OpenCode executable on PATH or set `GHOSTCO_OPENCODE_BIN` to its absolute path. The receiver uses a disposable profile and a new session for each inference. |
| `claude-glm/glm-5.4` | Claude Code CLI with a Z.AI GLM connection. Set `ZAI_CODING_API_KEY` and optionally the absolute path in `GHOSTCO_CLAUDE_BIN`. Check plan and model availability before use. |
| `zai/glm-5.4` | Z.AI standard Chat Completions API using `ZAI_API_KEY`. API charges may apply. |
| `zhipu/glm-4.5` | Zhipu standard Chat Completions API using `ZHIPU_API_KEY`. API charges may apply. |
| `setup` | The endpoint and model registered with `ghostco setup`. |

The IDs are examples. Provider catalogs and availability vary. [OpenCode's free models](https://opencode.ai/docs/console/models/) can retain inputs. Do not point a work or personal profile at a provider unless its data handling is acceptable. [Z.AI documents its API endpoint and authentication](https://docs.z.ai/guides/overview/quick-start). An M3 Code login does not grant this separate process its credentials.

```sh
ghostco harness free
ghostco harness install examples/harnesses.json
ghostco harness show
ghostco harness check single
```

The first command refreshes the OpenCode catalog in an empty profile. Check that the intended IDs appear. Install stores the mapping in `data/harnesses.json` within `GHOSTCO_HOME`. It does not send a prompt. `check` sends a fixed test question to the selected employee and requires a specific answer. It can consume quota. For a different employee use `research`, `dev` or `qa`. Start `ghostco serve` with the normal [owner and room settings](getting-started.md).

The earlier optional `data/consult.json` selects model names at a single endpoint. Back it up outside the home before adopting the new registry. Having both settings would make the destination ambiguous, so the receiver rejects that combination. To update connections, stop the receiver and use `ghostco harness install --replace path/to/updated.json`. Keep a backup first. To return to single-provider mode, stop the receiver, move the registry outside the home and check the old model settings.

### Use a local GLM model for development

In a fresh receiver home, a local OpenAI-compatible endpoint can supply the `setup` entry. This example assumes that [GLM 4.7 Flash](https://ollama.com/library/glm-4.7-flash/tags) is already available on the receiver at port 11434. Review the external destinations first and replace any free model name missing from `ghostco harness free`.

```sh
ghostco setup --base-url http://127.0.0.1:11434/v1 --model glm-4.7-flash:q4_K_M
ghostco harness install examples/harnesses-local-dev.json
ghostco harness check dev
```

Only the last command asks the model for a reply. The supplied file routes development to local GLM and uses the named OpenCode entry for the other roles. Check the route shown by `!models` in the owner's DM before sharing any work.

## Switch without sending a prompt

Send these commands as separate messages to the coordinator. Replace `engineering` with an alias from your own list.

```text
!models
!models set dev engineering
!consult Which parts of the proposed change need a test?
```

Use a fresh DM root for the consultation. Reply there with `!usage` for per-role calls, reported token counts and estimates when prices are known. Use `!stop` to cancel pending work. The receiver does not retract data already sent. With the service stopped, the equivalent local selection is `ghostco harness set dev engineering`.

OpenCode must list the exact model under the OpenCode provider with zero input and output costs and no nonzero auxiliary price. The session transcript must confirm the provider, model, agent, zero cost and one text-only turn. Claude Code must report the requested GLM model in its single result. Standard GLM calls check the response model. These are checks of provider receipts. They cannot independently attest the underlying model weights.

## How to verify the route

The owner sees a warning next to any connection with a missing local executable or credential. An unmarked row only confirms the local prerequisites. A successful `harness check` also requires a reply with the expected content, model identity and tool restrictions.

OpenCode uses its native [local server](https://github.com/anomalyco/opencode/blob/127bdb30784d508cc556c71a0f32b508a3061517/packages/opencode/src/cli/cmd/serve.ts) in a temporary profile, with a random loopback port and a per-call password. The receiver checks that anonymous access is refused, creates one tool-denied session and listens for that session’s events. A request for permission, retry or model switch stops the call. The process exits and the profile is removed. The receiver never initiates another attempt. A provider or CLI may have internal retries before reporting an event.

For the native transport checks, install the test dependencies and the desired CLI locally. From a source checkout, run `python -B -m tools.lab_runtime_clients --runtime both`. Use `opencode` or `claude` instead of `both` to test one. The two model endpoints are loopback fixtures. The test uses a disposable credential and synthetic prompt. It spends no inference quota. The CLIs may refresh their own metadata.

| Run on 2026-12-20 | Observation |
| --- | --- |
| [Disposable Mattermost service](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50617037492/job/156186041710) | Owner DM switches, existing conversation routing, three parallel roles and guest rejection passed with scripted model replies. |
| OpenCode CLI 1.18.3 and Claude Code on Windows | Both native clients sent one text request each to local fixtures with no tools. The OpenCode fixture also returned HTTP 429. The receiver stopped after one request. |
| OpenCode live catalog and research request | Ten entries passed the current price checks. The live `opencode/mimo-v2.6-flash-free` request reported the free usage limit after 3.55 seconds. There was no live answer. Earlier probes of three other models timed out before the event check was added. |
| GLM 4.7 Flash on the receiver | On Windows, `ghostco harness check dev` selected the `engineering` entry and received the exact word `LANTERN` from a local Ollama server. Model digest prefix `4475827791a2`. This check used a synthetic prompt and no tools. |
| GLM 5.4 through Z.AI | The GLM 5.4 route was enrolled. The receiver had no GLM credential. The local CLI test confirms message handling only. |

These observations apply to the tested environment. Never assume the same models or prices remain available.

---

## 日本語での操作

Mattermost の **Ghost Company → 本人用ツール → 社員とモデル** を開きます。受付のリンとの本人DMで `!models` を送ると、社員と接続名が表示されます。開発担当を変える場合は `!models set dev engineering` のように、一覧にある接続名を指定します。切り替えは次の新規依頼から有効です。以前の依頼への返信は元の接続先を使います。

`single` は単独依頼の受付、`research` は資料の調査、`dev` は修正案の作成、`qa` は並列相談の検査担当です。`!consult 質問` で3人の意見を受け取れます。実際の検査の合否は登録した検査プログラムで決まります。実行許可は引き続き本人DMで行います。

運用PCでは、上のコマンド例に沿って接続設定を登録できます。APIキーをチャットやJSONに書かないでください。無料モデルでも入力が保存される場合があります。業務資料や個人のページを送ってよい接続先だけを登録してください。利用できない接続先から別のモデルへ自動で切り替えることはありません。
