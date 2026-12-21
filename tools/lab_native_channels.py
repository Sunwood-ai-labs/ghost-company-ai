"""Exercise native channel management with in-process transport and synthetic Discord frames."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent_space.space import Refused
from harness.sdk import Credentials, Problem, SpaceEnvironment, data
from harness_agent.memory.state import Identity
from harness_agent.places import channels
from harness_agent.places.chats import Chats
from harness_agent.places.places import SpacePlace
from harness_agent.runtime.life import Life
from harness_discord.space import DiscordSpace, Settings


def _check(ok, label):
    if not ok:
        raise AssertionError(label)


def _reject(code, action):
    try:
        action()
    except (Problem, Refused) as exc:
        _check(exc.code == code, f"expected {code}, got {exc.code}")
    else:
        raise AssertionError(f"accepted: {code}")


class _Session:
    """Use the native place lifecycle without starting a host or model."""

    connect = Life.connect
    reconnect = Life.reconnect
    disconnect = Life.disconnect
    _open_place = Life._open_place
    alive = False

    def __init__(self, identity, chats):
        self.identity = identity
        self.chats = chats
        self.places = {}
        self.channel_kinds = {}
        self.logged_in = {}
        self._place_online_state = {}

    def tell(self, *args):
        raise AssertionError("unexpected background event")

    def life(self, name):
        _check(name == self.identity.id, "wrong session")
        return self


class _Transport:
    """Replace the owner socket only. Use the actual admission and registered verb handlers."""

    def __init__(self, adapter):
        self.adapter = adapter

    def connect(self, address, *, key, role, timeout):
        _check(address == "lab" and role == "owner", "owner endpoint")
        self.adapter.space.handlers.admit({"role": role, "participant": key.identity})
        return SimpleNamespace(participant=self, next_id=lambda: "lab", close=lambda: None)

    def act(self, verb, target, args, **kwargs):
        ctx = SimpleNamespace(args=args, emit=self.adapter.space.emit)
        try:
            reply = self.adapter.space.handlers.verbs[verb](ctx)
        except Refused as exc:
            return SimpleNamespace(end="refused", reason=exc)
        return SimpleNamespace(end="done", result=reply["result"])


def _groups(call, adapter):
    dispatch = adapter._on_dispatch
    dispatch(
        "GUILD_CREATE",
        {
            "name": "Lab",
            "channels": [{"id": "10", "name": "desk", "type": 0}, {"id": "11", "type": 2}],
            "threads": [{"id": "12", "name": "notes", "type": 11}],
        },
    )
    candidates = call()["channels"][0]["groups"]
    _check(
        [(g["id"], g["name"], g["entered"]) for g in candidates]
        == [("10", "Lab / #desk", None), ("12", "Lab / #notes", None)],
        "guild and thread discovery",
    )
    _reject("group_mode", lambda: call("groups", groups=["10"], mode="invalid"))
    joined = call("groups", groups=["10", "12"], mode="mention")
    _check(joined["result"]["entered"] == ["10", "12"], "bulk entry")
    changed = call("groups", groups=["12"], mode="all")
    _check(changed["channels"][0]["entered"] == {"10": "mention", "12": "all"}, "modes")

    def incoming(mid, group):
        dispatch(
            "MESSAGE_CREATE",
            {
                "id": mid,
                "channel_id": group,
                "guild_id": "1",
                "author": {"id": "7"},
                "content": mid,
            },
        )

    def history():
        things = adapter._observe(SimpleNamespace(forms=[]))["structure"]["things"]
        return [m["text"] for m in things if m["type"] == "discord.message"]

    incoming("first", "10")
    incoming("second", "12")
    _check(history() == ["first", "second"], "joined history")
    left = call("leave_group", group="10")
    _check(left["channels"][0]["entered"] == {"12": "all"}, "leave one group")
    incoming("excluded", "10")
    incoming("third", "12")
    _check(history() == ["second", "third"], "history after leaving")
    call("groups", groups=["10"])
    _check(history() == ["first", "second", "third"], "re-entry history")
    return {"candidates": len(candidates), "history_after_rejoin": len(history())}


def _binding(call, adapter, chats):
    def dm(mid, user, content):
        adapter._on_dispatch(
            "MESSAGE_CREATE",
            {"id": mid, "channel_id": "dm-" + user, "author": {"id": user}, "content": content},
        )

    # The outbound notification never enters a REST client or an event loop.
    with (
        patch.object(adapter.api, "send_message", return_value=None, new_callable=Mock) as send,
        patch.object(adapter, "_spawn"),
    ):
        code = call("owner_code")["result"]["code"]
        _check(code and chats.read("main")[-1]["owner_code"] == code, "owner receipt")
        dm("bind", "7", code)
        dm("reuse", "8", code)
        row = call()["channels"][0]
        _check(row["owner"] == "7" and not adapter.settings.owner_codes, "one-time binding")
        (request,) = row["pending"]
        _check(request["user"] == "8" and request["code"] in send.call_args.args[1], "pair request")
        _reject("channel_refused", lambda: call("pair", code="invalid"))
        _check(not call()["channels"][0]["paired"], "invalid approval")
        approved = call("pair", code=" " + request["code"].lower() + " ")["channels"][0]
        _check(approved["paired"] == ["8"] and not approved["pending"], "pair approval")
        _reject("channel_refused", lambda: call("unpair", user="9"))
        _check(call()["channels"][0]["paired"] == ["8"], "wrong user changed binding")
        revoked = call("unpair", user="8")["channels"][0]
        _check(not revoked["paired"] and revoked["owner"] == "7", "pair revocation")
        return {"owner_bound": True, "pair_revoked": True, "pair_refusals": 2}


def exercise() -> dict:
    identity = Identity("channel-lab")
    with Chats(identity) as chats, patch.object(SpacePlace, "start"):
        session = _Session(identity, chats)
        server = SimpleNamespace(background={"agent": session})

        def call(action=None, **fields):
            body = {"identity": identity.id, "action": action, **fields}
            if action != "add":
                body["account"] = "discord"
            return channels.channels(server, body)

        _check("discord" in {k["kind"] for k in call()["kinds"]}, "installed channel")
        _reject("field_required", lambda: call("add", kind="discord"))
        created = call("add", kind="discord", values={"token": "lab-first", "dm": "off"})
        _check(created["account"] == "discord", "account id")
        _reject("channel_offline", lambda: call("test"))
        (row,) = channels.accounts(session)
        path = identity.directory / row["config"]
        secret = row["secrets"]["HARNESS_DISCORD_TOKEN"]
        vault = Credentials(data())
        _check(Settings(path).dm == "off" and vault.secret(secret) == "lab-first", "initial config")
        _reject("field_choice", lambda: call("set", values={"dm": "bad"}))
        changed = call("set", values={"dm": "pairing", "token": "lab-second"})
        _check(changed["result"]["values"]["dm"] == Settings(path).dm == "pairing", "reload")
        _check(vault.secret(secret) == "lab-second", "secret rotation")
        _check("lab-second" not in str(changed) + path.read_text(encoding="utf-8"), "secret leak")
        place = session.places["discord"]
        adapter = DiscordSpace("", settings=Settings(path), owner_identity=place.key.identity)
        transport = _Transport(adapter)
        _reject(
            "forbidden",
            lambda: transport.connect(
                "lab",
                key=channels._key(SimpleNamespace(identity=Identity("other"))),
                role="owner",
                timeout=30,
            ),
        )
        place.environment = SimpleNamespace(address="lab", close=lambda: None)
        place.online = True
        adapter._on_dispatch("READY", {"user": {"id": "99"}})
        with patch.object(SpaceEnvironment, "connect", transport.connect):
            groups = _groups(call, adapter)
            binding = _binding(call, adapter, chats)
            status = call("test")["result"]
            _check(
                status
                == {
                    "account": "discord",
                    "ok": True,
                    "state": "logged_in",
                    "owner": "7",
                    "groups": 2,
                },
                "in-process connection check",
            )
        removed = call("remove")
        _check(not removed["channels"] and not path.exists() and not session.places, "removal")
        _check(vault.secret(secret) is None, "secret cleanup")
        _reject("no_account", lambda: call("test"))
        return {
            **groups,
            **binding,
            "wrong_identity_refused": True,
            "connection": "synthetic_transport",
            "configured_groups": status["groups"],
            "account_removed": True,
        }
