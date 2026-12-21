# Running the resident office on Windows

[日本語](resident.ja.md)

This guide describes one configured PC. The shortcuts and service setup are installation-specific.
There is no bundled installer here. Cold boot has not been verified.

## Open the office

1. Sign in to Windows. Open **こもれび工房** on the desktop or in the Start menu.
2. The browser opens a private Tailnet HTTPS entry. Use your authorized identity and your own Mattermost account. Routine use requires no administrator rights.
3. If the Tailnet is offline, the shortcut also checks the loopback sign-in page on this PC. Remote access still requires the private network. Keep both entry points private.
4. Check the team and room before posting. The reference team is private, with three shared rooms, four departments, one joint project, five human test accounts and four bots.
   Native sidebar categories are per user. They grant no access. See [Switching departments](departments.md).

## What starts at sign-in

One Windows Startup shortcut launches a single desktop receiver and wakes a dedicated systemd-enabled WSL2 distribution on the same PC.
PostgreSQL, Mattermost and local inference run in separate Docker containers with the restart policy `unless-stopped`.
Signing out ends the desktop session. Sleep suspends availability. After waking or signing in again, check the receiver and services before resending a request.
Offline, external pages may be unavailable even if local chat works.

## Check a browser request

Have the operator register the `python` page for `public` and allow the intended content sharing.
Employee Chrome opens visibly in a dedicated profile. Never import the owner's personal profile or cookies.
In the owner’s DM with Rin, start a new thread with the first command. Send the other two as separate replies in that thread. Wait for each response.

```text
!profile public python
!check
!ask [1] What is this page about?
```

Confirm that the check identifies the intended page as [1] before asking. Check the answer against the visible page.
See [Desktop browser](desktop-browser.md) for this workflow and [Browser permissions](browser.md) for sharing controls.

## Diagnose and recover

- Reopen the office and check that existing rooms and messages load. If only remote access fails, check Tailnet connectivity and identity first.
- As operator, use `wsl --list --verbose` to identify the resident distribution. Inside it, check `systemctl is-active docker` and `docker ps -a`. Match all three containers to the installation record before acting.
- Check database readiness with `docker exec <postgres> pg_isready`. Replace angle brackets and names with verified container names. Check the affected service with `docker logs --tail 50 <name>` locally. Keep logs private.
- If PostgreSQL is ready and only Mattermost is stuck, wait for active work to finish and run `docker restart <mattermost>`. Reopen the office and repeat the DM check.
- If chat loads but replies fail, check inference and the Windows receiver. Exit only the resident receiver if stuck, confirm it has closed, then run its Startup shortcut once.

## Back up and pause the installation

Keep the resident home, worktree, startup files and storage separate from disposable Labs. Never point Lab cleanup at them.
Before maintenance, pause writes and make a consistent PostgreSQL dump with matching uploads, configuration, plugins, local weights, home, worktree and startup files.
Encrypt backups. Keep OS-bound credentials protected and plan to reauthorize on another PC. Test recovery in an isolated environment.

1. Open `shell:startup` in Windows Run. Move only the resident launcher shortcut to a safe folder outside Startup. Leave the desktop and Start menu links intact.
2. Finish active work and exit the resident receiver. In the dedicated distribution, run `docker stop <mattermost> <inference>`, then `docker stop <postgres>`. Confirm all three are stopped with `docker ps -a`. Keep containers and volumes.
3. To resume, restore the shortcut and run it once. Explicitly start stopped containers with `docker start <postgres>`, wait for database readiness, then run `docker start <mattermost> <inference>`. Verify one receiver, existing messages and a fresh reply.
