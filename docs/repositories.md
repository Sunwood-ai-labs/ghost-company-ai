# Track a case in GitHub or Gitea

[日本語](repositories.ja.md) · [Shared drive](drive.md)

Keep team documents and their versions in Drive. Track development work by linking an issue, a pull request (PR), or both to the case thread. For example, keep the specification in Drive and use the thread to check whether the PR has changed since review.

## Owner and employees

Employees can give the owner the repository name and issue or PR numbers. The configured owner sends commands in a native Mattermost DM thread with the dedicated bot. For an existing case, use the owner DM thread linked to that case. Stay in the same thread for updates.

1. Send `!repo list` to find the registered name. Replace `NAME` below with that name.
2. Choose **one** command for this thread.

   | Track | Command |
   | --- | --- |
   | Issue only | `!repo link NAME issue 12` |
   | PR only | `!repo link NAME pr 15` |
   | Both, issue first | `!repo link NAME issue 12 pr 15` |

3. Send `!repo` whenever you need fresh data. An unlinked thread shows the repository directory. There is no background polling.
4. To change the selection, send `!repo unlink`, then link again. Each thread holds one link. Pairing two numbers records the owner's choice locally. It neither creates nor confirms a relationship on GitHub or Gitea.

Repository commands are read-only. They do not push code, create PRs or send repository data to AI models. Browser links carry no API credentials. Sign in with an account that has its own access.

## Read the result

The link keeps the initial PR head commit as a reference. Checks describe the head observed during the latest request. If the head changed, review the new commit. If it moves during the request, send `!repo` again.

| Result | What to do |
| --- | --- |
| No checks | No applicable result was reported. Confirm whether CI should run. |
| Unknown or partial | The result could not be verified. Check permissions and inspect CI directly. |
| Pending | Check again later with `!repo`. |
| Failure | Open the run to investigate a failed, cancelled or timed-out check. |
| Success | The reported checks passed. Verify mergeability and business acceptance separately. |

Gitea reports commit statuses. GitHub also includes check runs. Use `!review` separately for review.

## Operator setup

Register up to eight repositories. Replace `NAME` with a unique alias of 1–24 lowercase letters, digits or hyphens, starting with a letter. Match `OWNER/REPO` exactly. Choose the command for your provider.

```sh
ghostco repo add NAME github OWNER/REPO
ghostco repo add NAME gitea OWNER/REPO --base-url https://git.example.org --token-env GHOSTCO_FORGE_NAME
```

Either command accepts `--token-env GHOSTCO_FORGE_NAME`. Pass only the variable name. Set the token value only in the receiver environment. Never put it in configuration or a DM. Restart the receiver after changing credentials or registering a repository that uses them.

- **GitHub** — Public repositories can use anonymous access. For a token, restrict access to the repository and grant read access to Issues, Pull requests, Commit statuses, Checks and Metadata.
- **Gitea** — Grant `read:repository` and `read:issue`. Use an HTTPS origin without a path for hosted instances. For Gitea on the receiver PC, HTTP requires `http://127.0.0.1:PORT`. On a phone, that address points to the phone itself.

Run `ghostco repo list` to inspect registrations and `ghostco repo check NAME` to check access. To remove a registration, run `ghostco repo remove NAME`. If a registration disappears or the repository moves, restore or correct the registration and check access. For a changed target, unlink the old selection in the affected thread and link the verified target again.
