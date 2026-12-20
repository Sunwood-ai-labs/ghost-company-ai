# Disposable Mattermost transport lab

Use a fresh Ubuntu GitHub Actions hosted runner with Python 3.11+, a running
local Docker Engine at /var/run/docker.sock, and Docker Hub access. Allow
15 minutes for pulls, startup and teardown. Run from the checkout root.

```sh
python -m pip install .
python tools/lab_mattermost.py
```

The project installs httpx and websockets. No secrets, model or existing
Mattermost installation are needed. Docker creates a unique bridge, PostgreSQL
16 Alpine with no published port, and Mattermost Team Edition 10.11.0 with
only 127.0.0.1 on a random host port. The script checks the port mapping before
connecting. Use an isolated runner because Docker administrators can inspect
temporary credentials and the bridge permits outbound traffic. Never upload
container logs, environment dumps or Docker inspect output. Normal teardown
removes both containers, anonymous volumes and the bridge. Discard the runner
if interrupted.

The lab keeps email delivery off and suppresses the setup banner with
`MM_EMAILSETTINGS_ENABLEPREVIEWMODEBANNER=false`. It reads both values back
from the server and rejects screenshots that still contain the notice in
English or Japanese. The lab sets `ServiceSettings.SiteURL` to the actual loopback address and
random host port assigned by Docker, then reads it back before recording
either language. The temporary browser context denies notifications for
the local test origin only. The browser test also measures how far the
search header sits from the top. Other system messages remain visible.

On your own Mattermost server, set `EmailSettings.EnablePreviewModeBanner`
to `false` or add the environment variable above to the Mattermost service
and recreate that service. Use the address people actually visit for
`ServiceSettings.SiteURL`. Keep your existing mail settings. The plugin
does not change the server configuration.

The first disposable account is the owner and system administrator. The lab
adds a second human and a dedicated bot, then observes authenticated WebSocket
events through the production transport. It checks the owner DM root and
follow-up, a bot reply read back in the same thread, and rejection of six
invalid destinations. It requires delivery of negative events to the socket
before checking that none reached the handler. These cover a third-party DM,
group DM, public channel, incoming webhook to the bot DM, edit, and a reply to
an edited root. The edit seed predates the connection so the original post
cannot be mistaken for an edit. Missing frames, wrong destinations and extra
bot messages fail the run. Failures show exception types and code locations
without dumping requests.

A PASS line covers transport isolation only. GC-04 job creation, execution,
approval, workspace state and model behavior require separate end-to-end checks.

## Reuse in a CLI test

Run a Python module from the repository root with the package installed.
Use a fresh private CLI home, a clean subprocess environment and bounded waits.
Keep the CLI inside the context and stop it before teardown.

```python
from tools.lab_mattermost import lab


async def scenario():
    async with lab() as mm:
        env = mm.cli_env()  # merge into the isolated CLI environment, never log
        # Start the CLI and wait for its authenticated listener here.
        root = (await mm.post("test request"))["id"]
        await mm.post("follow up", root=root)
        messages = await mm.posts()  # newest first, last 100, bot view
        return [p["id"] for p in messages if p["root_id"] == root]
```

The environment helper supplies GHOSTCO_MM_URL, GHOSTCO_MM_OWNER_ID,
GHOSTCO_MM_BOT_TOKEN and loopback proxy exclusions. For a third-party DM use
`await mm.post("test request", channel=mm.foreign, token=mm.other)`.
The owner can also post to mm.public and mm.group. The lab API uses owner
credentials by default. Avoid printing response objects or tokens.
