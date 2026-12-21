# Start in Mattermost

Open **Company → Owner tools** next to Search. On a narrow screen, use the Ghost icon in the search bar. The menu explains seven operations in English and Japanese. Selecting a command shows instructions. It does not post anything.

If you started a job in a registered room, check the ticket next to **Open latest case in DM** or open the matching case in the room thread. The requester sees the shortcut. Other participants can read the room’s progress and the command guide. Private case links stay out of room posts. In a conversation with Rin, send `!desk` for the command list.

## What changed in the thread

Send `!help` for the main steps or `!desk` for owner tools. The Web App shows one language at a time for these guides and model settings. Short answers can be a single date or name. Longer answers can use headings, lists and inline code. Switching the interface language leaves authored answers and source files in their original language.

In a discussion, the label **QA proposal · No action taken** means Mio suggested a check. Look for a separate inspection result before relying on it. When a case needs permission, read both private files for the version in the notification. A later adoption decision records your choice. The original project stays unchanged until someone applies it.

## Pick a person or request work

With three verified employee bots, send `!ask @takumi What can you help with?` as a new post in the registered room. Replace `takumi` with the configured bot username. Only the named bot replies with a fixed guide. For a real discussion, send `@team discuss What might slow down this release?` in the room. Each configured employee answers without starting a job that executes code. To start work, send a separate request such as `@all Check the timeout setting and propose a fix`. Other room members cannot approve or start jobs. See [room setup](office.md) and [targeted replies](targeted-replies.md).

## Ask for independent opinions

Send `!consult What should we verify before this release?` as a new top-level message in your direct conversation with Rin. Two or three assigned roles receive the question separately. Each gets one model call and no previous answers, chat history, browser access or execution tools. Open **報告.txt** from the reply to see each role, its model and an output reference. A disagreement stays visible. Use `!stop` in that thread to cancel.

The default uses the registered model for all three roles. The administrator can select different models available at that endpoint in [the consultation settings](delegation.md). Each request consumes model calls, including calls cancelled after dispatch. Reply `!usage` in the original thread to compare counts, input and output tokens, and [estimated costs](usage.md). An unknown price is never reported as zero.

## Keep instructions and personal notes separate

| In the requester’s DM | What happens |
| --- | --- |
| `!identity show` | Lists [links between roles, bot accounts and local persona IDs](people.md). The IDs do not grant account access or synchronize upstream storage. |
| `!memory list dev` | Lists notes for the developer in this room. Review and allow a particular note before using `!memory draft dev ID`. Revoke or delete it to block future reuse. A draft stays in the DM. |
| `!skill list` | Lists [saved instructions](skillbook.md). Check the source, text and version before authorizing a draft. A change invalidates the earlier approval. |
| `!rule help` | Explains [how to test a rule](rules.md) against a time, a retry count and a budget. These evaluations cannot send a reminder or run a job. |
| `!tools browser` | Shows [where a tool runs and who can revoke access](integrations.md). Use the browser host’s management panel for sharing changes. |

These notes and instructions are stored locally and in Mattermost messages. Keep credentials out of both. Deleting a note cannot recall a message already delivered.

## Decide what happens to a patch

Reply `!review` in the case DM. Check the changes and QA result. Use the exact `!adopt` command shown for the submitted revision if you choose to accept it. This records a decision. The original working tree remains unchanged.

On the machine holding the case, set `JOB` and `PATCH` to the job and complete patch reference. Set `REPO` to the clean source tree and `NEW_TREE` to a new directory outside it. Run the first command to compare the base. The second creates a separate branch and working tree for inspection.

```sh
ghostco prepare-delivery "$JOB" "$PATCH" --workspace "$REPO"
ghostco prepare-delivery "$JOB" "$PATCH" --workspace "$REPO" --destination "$NEW_TREE"
git -C "$NEW_TREE" status --short
```

After a maintainer has committed the changes and opened a public pull request, `ghostco verify-pr "$NEW_TREE" "$PR_URL"` compares the local branch and commit to the PR and its successful checks. Neither command publishes or merges code. See [delivery](delivery.md), [PR evidence](pull-evidence.md) and [verification records](verification.md).
