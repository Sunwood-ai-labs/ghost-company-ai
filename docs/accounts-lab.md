# GC-05 disposable account exercise

Run on a non-root Ubuntu runner with Python 3.11+, the project installed with
`.[browser,test]`, OpenSSL, sandbox-capable Google Chrome and access to the
local Docker socket. Use the images pinned in `tools/lab_mattermost.py`.
Pre-pull them before timing the job. Leave `GHOSTCO_SCREEN_DIR` unset.

```sh
GHOSTCO_BROWSER_CHANNEL=chrome python -B -m tools.lab_accounts
```

When sharing startup with another lab, run
`await tools.lab_accounts.exercise(mm)` inside a fresh
`async with tools.lab_mattermost.lab() as mm` before other exercises.
Run serially because the test temporarily patches the launch method and URL table.
The exercise has a 105-second timeout, including three six-second login-tab
flushes. Allow 180 seconds total in CI including Docker startup and cleanup.
The standalone command inherits the Docker lab's separate setup timeouts.

Two random ordinary users sign in through browser fetches to a pinned loopback
TLS adapter. It relays password logins and Mattermost Set-Cookie headers,
then renders the username and ID returned by a fresh cookie-only
`/api/v4/users/me` lookup. No admin or bot token enters Chrome. The adapter
supplies the metadata expected by the engine. This covers real server sessions
without exercising the Mattermost web UI or a hosted provider.

After both profiles close, each new Chrome process must return exactly its
own ID to the counting answer callback. Public must lose its session on close.
Revoking sharing and subsequently regranting it must both deny the old
selection before navigation. After a successful fresh read, signing the work
profile into the personal account must produce the personal ID at the server
and zero callback calls for the work selection. The personal profile must
still work independently.

Broker dispatch runs in process with the OS isolation predicate stubbed as in
the browser lab. Run the separate Linux broker checks for OS isolation.
No model service is contacted. A failed check exits nonzero. The success line
is emitted only after temporary profile cleanup.
