"""Opt-in owner dialogue against a real, disposable loopback HostServer."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode


def require(ok, stage):
    if not ok:
        raise RuntimeError(stage)


TURNS = (("Which moon?", "Violet-87."), ("Which dock?", "Dock-32."))


def cycle(server, model, life):
    # Observe the real enqueued Job without blocking an HTTP handler in say()
    # (its upstream wait=True deadline is ten minutes).
    submitted = {}
    submit = life._submit

    def observe(job, *args, **kwargs):
        if job.kind == "owner":
            submitted[job.id] = job
        return submit(job, *args, **kwargs)

    life._submit = observe

    def request(route, body=None, *, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Session-API-Key"] = server.token
        with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as conn:
            conn.request(
                "GET" if body is None else "POST",
                "/api/" + route,
                None if body is None else json.dumps(body),
                headers,
            )
            with conn.getresponse() as response:
                require(response.status == (200 if auth else 401), f"{route} {response.status}")
                return json.load(response) if auth else response.status

    new = {"identity": "linden", "title": "Lunar itinerary"}
    denied = [request("ghost/new_chat", new, auth=False)]
    chat = request("ghost/new_chat", new)["chat"]
    require(chat and chat != "main", "chat allocation")
    base = {"identity": "linden", "chat": chat, "wait": False}
    denied.append(request("ghost/say", {**base, "text": "Rejected"}, auth=False))
    query = "chat?" + urlencode({"identity": "linden", "chat": chat})
    denied.append(request("agent/" + query, auth=False))
    expected = []
    for question, answer in TURNS:
        receipt = request("ghost/say", {**base, "text": question})
        require(receipt.get("chat") == chat and receipt.get("queued") in submitted, "receipt")
        job = submitted.pop(receipt["queued"])
        require(job.done.wait(5), f"owner job incomplete after {model.calls} calls")
        result = job.result or {}
        require(
            result.get("chat") == chat and result.get("answer") == answer,
            f"owner reply after {model.calls} fixture calls",
        )
        expected.extend([("user", question), ("reply", answer)])

    def transcript(alias):
        page = request(alias + "/" + query)
        require(page["chat"] == chat and page["complete"], "incomplete history")
        rows = [r for r in page["records"] if r["event"] in ("user", "reply")]
        require([(r["event"], r["text"]) for r in rows] == expected, "dialogue")
        require(all(r["from_owner"] for r in rows[::2]), "owner attribution")
        return rows

    require(transcript("ghost") == transcript("agent"), "alias mismatch")
    for identity in ("linden", "maple"):
        listing = request("agent/chats?identity=" + identity)
        require(listing["identity"] == identity, "identity routing")
        ids = [row["chat"] for row in listing["chats"]]
        require((chat in ids) == (identity == "linden"), "chat visibility")
    require(model.calls == 2 and model.continuity, "model context")
    return {
        "unauthorized": denied,
        "owner_turns": model.calls,
        "same_records": True,
        "prior_turn_in_context": True,
        "isolated_listing": True,
    }


def child():
    folder = Path.cwd()
    require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and folder.name.startswith("ghost-http-chat-")
        and Path(os.environ["HOME"]) == folder
        and Path(os.environ["HARNESS_DATA"]) == folder / "harness"
        and Path(os.environ["HARNESS_HOME"]) == folder / "packages",
        "isolated home required",
    )
    endpoint = None

    def guard(event, args):
        if event == "socket.bind" and endpoint is None and args[1] == ("127.0.0.1", 0):
            return
        if endpoint and event == "socket.connect" and args[1] == endpoint:
            return
        if endpoint and event == "socket.getaddrinfo" and args[:2] == endpoint:
            return
        if event.startswith(
            (
                "subprocess.",
                "os.exec",
                "os.spawn",
                "os.system",
                "os.startfile",
                "os.fork",
                "os.posix_spawn",
            )
        ):
            raise FileNotFoundError("no processes in the lab")
        if event.startswith("socket.") and event != "socket.__new__":
            raise PermissionError("lab sockets only")

    sys.addaudithook(guard)
    from harness import onboarding, sdk
    from harness.host import server as host
    from harness.runtime.decision.model import ScriptedChat
    from harness_agent.memory import state
    from harness_agent.runtime.life import Life, Service
    from harness_agent.runtime.session import Session

    def forbidden(*args, **kwargs):
        (folder / "attempt").touch()
        raise RuntimeError("agent execution forbidden")

    # Owner HTTP has no shared rooms. Windows' asyncio socketpair creates a
    # second listener, which the single-endpoint policy must continue to deny.
    Service.get_commons = lambda self: None
    Life.attach_commons = lambda self, space: require(space is None, "unexpected shared space")
    sdk.chat_model = forbidden
    onboarding.prepare_agent = forbidden
    Life.act = forbidden
    Session._make_action_guard = lambda self: forbidden
    Session._life_tools = lambda self: {}
    Session._host_tools = lambda self, run=None: {}

    class Model(ScriptedChat):
        continuity = False

        def complete(self, system, messages, **options):
            history = json.dumps(messages)
            require(self.calls < 2 and TURNS[self.calls][0] in history, "unexpected prompt")
            if self.calls == 1:
                self.continuity = all(part in history for part in TURNS[0])
            return super().complete(system, messages, **options)

    model = Model([a for _, a in TURNS], waits=False)
    data = folder / "harness"
    require(host.data() == data and not host.address_file(data).exists(), "unexpected home")
    bot = state.create(
        "linden", display="Linden", settings={"agent.proactive": "off", "learning.mode": "off"}
    )
    state.create(
        "maple", display="Maple", settings={"agent.proactive": "off", "learning.mode": "off"}
    )
    state.use(bot.id)
    (data / "models.json").write_text("[]", encoding="utf8")
    host.check_data()
    host.mark_data(data)
    with closing(host.TaskHost(data)) as app, host.HostServer(("127.0.0.1", 0), app) as server:
        endpoint = server.server_address
        path = host.address_file(data)
        address = {**server.state(), "token": server.token}
        require(
            address["pid"] == os.getpid()
            and address["url"] == f"http://127.0.0.1:{server.server_port}",
            "listener mismatch",
        )
        host.atomic_write(path, json.dumps(address), private=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        try:
            server.start_background()
            lives = server.background["agent"].lives
            lives[bot.id].model_factory = lambda: model
            lives[bot.id].model_ready_fn = lambda *args: True
            lives["maple"].model_factory = forbidden
            # TaskHost requires model metadata even with an injected chat callback.
            fixture = {
                "provider": "ollama",
                "model": "http-chat-fixture",
                "stream": False,
                "base_url": address["url"] + "/disabled",
            }
            (data / "models.json").write_text(json.dumps([fixture]), encoding="utf8")
            thread.start()
            result = cycle(server, model, lives[bot.id])
        finally:
            if thread.is_alive():
                server.shutdown()
                thread.join(2)
                require(not thread.is_alive(), "listener shutdown")
            for service in list(server.background.values()):
                service.close()
            path.unlink(missing_ok=True)
    require(not (folder / "attempt").exists(), "unexpected model or tool call")
    require(not any(folder.rglob(".git")), "unexpected git root")
    require(server.socket.fileno() == -1 and not path.exists(), "host cleanup")
    result["listener_closed"] = True
    (folder / "result.json").write_text(json.dumps(result), encoding="utf8")


def exercise(root):
    from ghostco import native

    with tempfile.TemporaryDirectory(prefix="ghost-http-chat-") as tmp:
        folder = Path(tmp).resolve()
        env = native.environment(folder)
        env.update(PATH=env["TEMP"], NO_PROXY="*")
        proc = subprocess.Popen(
            native.command(root, "--child", script=Path(__file__)),
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        try:
            _, errors = proc.communicate(timeout=18)
            if proc.returncode:
                lines = [
                    line
                    for line in errors.decode(errors="replace").splitlines()
                    if "lab_native_http_chat.py" in line or line.startswith("RuntimeError:")
                ]
                frames = [line.split('", line ')[-1] for line in lines[-3:]]
                raise RuntimeError(f"HTTP chat failed at {frames}") from None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=3)
        result = json.loads((folder / "result.json").read_bytes())
    require(not folder.exists(), "home cleanup")
    return {**result, "home_removed": True}


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        from ghostco.native import checked

        print(json.dumps(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))))
