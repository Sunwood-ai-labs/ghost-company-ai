"""Named, operator-enrolled agent runtimes. A job captures its own immutable route map."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import briefs, glm_api, ollama_identity, opencode
from .config import _path
from .model import Agent, Model, ModelConfig, ModelError, ProviderError
from .names import DEFAULT_NAMES, Names

ROLES = {"single": "Coordinator", "research": "Research", "dev": "Dev", "qa": "QA"}
_ALIAS = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_GLM = re.compile(r"(?:zai|zhipu|claude-glm)/glm-[a-z0-9]+(?:[.-][a-z0-9]+)*")
_INVALID = "社員の実行設定を確認してください。Check data/harnesses.json."
_GUIDE = "!models または !models set dev 登録名 / Choose a role and a listed connection."
_MAX = 16384


@dataclass(frozen=True)
class External(Agent):
    target: str

    async def complete(self, messages, properties) -> dict:
        provider, _, name = self.target.partition("/")
        try:
            async with asyncio.timeout(90):
                if provider == "opencode-local":
                    payload = await opencode.complete(self.target, messages, properties=properties)
                    expected = self.target
                elif provider == "opencode":
                    payload = await opencode.complete(self.target, messages)
                    expected = self.target
                elif provider == "claude-glm":
                    from . import claude_glm

                    payload = await claude_glm.complete(name, messages)
                    expected = name
                elif provider in {"zai", "zhipu"}:
                    payload = await glm_api.complete(provider, name, messages)
                    expected = name
                else:
                    raise ValueError
            if not isinstance(payload, dict) or payload.get("model") != expected:
                raise ValueError
            return payload
        except opencode.ProviderStopped as exc:
            raise ProviderError(exc.code) from None
        except glm_api.RequestFailed as exc:
            raise ProviderError(exc.reason) from None
        except TimeoutError:
            raise ProviderError("timeout") from None
        except (OSError, ValueError, RuntimeError, RecursionError):
            pass
        raise ModelError(
            f"{provider} の応答を確認できません。設定と利用状況を確認してください。他のモデルへの転送はありません。"
        )


def _validate(spec):
    if (
        not isinstance(spec, dict)
        or spec.keys() != {"version", "default", "instances", "roles"}
        or type(spec["version"]) is not int
        or spec["version"] != 1
    ):
        raise ValueError(_INVALID)
    items = spec["instances"]
    roles = spec["roles"]
    if (
        not isinstance(items, dict)
        or not 1 <= len(items) <= 24
        or not isinstance(spec["default"], str)
        or spec["default"] not in items
        or not isinstance(roles, dict)
        or not roles.keys() <= ROLES.keys()
        or not all(isinstance(v, str) and v in items for v in roles.values())
    ):
        raise ValueError(_INVALID)
    for name, target in items.items():
        if (
            not isinstance(name, str)
            or not _ALIAS.fullmatch(name)
            or not isinstance(target, str)
            or len(target) > (111 if target.startswith("opencode-local/") else 110)
            or not (target == "setup" or _GLM.fullmatch(target) or opencode.valid_name(target))
        ):
            raise ValueError(_INVALID)
    return spec


def _unique(fields):
    data = dict(fields)
    if len(data) != len(fields):
        raise ValueError(_INVALID)
    return data


def read_spec(file: Path) -> dict:
    with file.open("rb") as f:
        data = f.read(_MAX + 1)
    if len(data) > _MAX:
        raise ValueError(_INVALID)
    try:
        return _validate(json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique))
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None


def _file(home):
    return _path(home.absolute() / "data" / "harnesses.json")


def _compatible(home: Path):
    if (home / "data/consult.json").exists():
        raise ValueError(
            "consult.json と harnesses.json は併用できません。先に旧相談設定を退避してください。"
        )


def install(home: Path, spec: dict, *, previous: dict | None = None):
    _validate(spec)
    _compatible(home)
    path = _file(home)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = (json.dumps(spec, ensure_ascii=True, indent=2) + "\n").encode()
    if len(data) > _MAX:
        raise ValueError(_INVALID)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temporary = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if previous is None:
            try:
                os.link(temporary, path)
            except FileExistsError:
                raise ValueError("登録済みです。設定を確認してから更新してください。") from None
        else:
            if read_spec(path) != previous:
                raise ValueError("実行設定が変更されました。再読み込みしてください。")
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _prerequisites(target):
    """Report missing local dependencies only. Never forward paths, keys or probe input."""
    if target == "setup":
        return "", ""
    provider = target.split("/", 1)[0]
    if provider in ("zai", "zhipu", "claude-glm"):
        key = {"zai": "ZAI_API_KEY", "zhipu": "ZHIPU_API_KEY", "claude-glm": "ZAI_CODING_API_KEY"}[
            provider
        ]
        if not re.fullmatch(r"[!-~]+", os.getenv(key, "")):
            return "認証未設定", "Missing credentials"
    try:
        if provider == "opencode-local":
            try:
                ollama_identity.origin()
            except ValueError:
                return "ローカル接続未設定", "Local server not configured"
            try:
                opencode._ripgrep()
            except (OSError, ValueError):
                return "rg 未設定", "Install ripgrep"
        if provider in ("opencode", "opencode-local"):
            opencode._binary()
        elif provider == "claude-glm":
            from . import claude_glm

            claude_glm._binary()
    except (ValueError, OSError, RuntimeError):
        return "CLI未設定", "CLI unavailable"
    return "", ""


class Registry:
    def __init__(self, home: Path, parent: Model | None, spec: dict):
        self.home = home
        self.parent = parent
        self._spec = copy.deepcopy(_validate(spec))

    @classmethod
    def load(cls, home: Path, parent=None):
        spec = read_spec(_file(home))
        _compatible(home)
        if "setup" in spec["instances"].values() and parent is None:
            parent = Model(ModelConfig.load(home))
        return cls(home, parent, spec)

    @classmethod
    def optional(cls, home: Path, parent=None):
        if not _file(home).exists():
            return None
        return cls.load(home, parent)

    def snapshot(self):
        return Registry(self.home, self.parent, self._spec)

    def alias(self, role):
        if role not in ROLES:
            raise ValueError(_GUIDE)
        return self._spec["roles"].get(role, self._spec["default"])

    def target(self, role):
        return self._spec["instances"][self.alias(role)]

    def client(self, role):
        target = self.target(role)
        if target == "setup":
            if self.parent is None:
                raise ModelError(_INVALID)
            return self.parent
        return External(target)

    def label(self, role):
        target = self.target(role)
        return self.client(role).config.model if target == "setup" else target

    def select(self, role, name):
        if role not in ROLES or name not in self._spec["instances"]:
            raise ValueError(_GUIDE)
        new = copy.deepcopy(self._spec)
        new["roles"][role] = name
        if new != self._spec:
            install(self.home, new, previous=self._spec)
            self._spec = new

    def describe(self, names: Names = DEFAULT_NAMES):
        lines = ["社員と実行先 / Employee runtimes"]
        for role, title in ROLES.items():
            label = briefs.model_id(self.label(role)) or "[ID hidden]"
            lines.append(f"{names.name(title)} ({role})  {self.alias(role)}  {label}")
        lines.append("接続一覧 / Connections")
        for alias, target in self._spec["instances"].items():
            ja, en = _prerequisites(target)
            warning = f"  [{ja} / {en}]" if ja else ""
            lines.append(f"{alias}  {target}{warning}")
        lines.append(
            "設定の確認のみ。接続未検証。/ Local configuration only, not a connection test."
        )
        lines.extend(
            [
                "!models set dev 登録名 / Select a listed connection.",
                "新規の依頼から適用。進行中の作業はそのままです。/ New requests only.",
                "依頼や許可した資料は選択先に送られます。/ Requests and approved material go to the selected service.",
                "QA の合否は登録検査で決まります。/ Checks determine the verdict.",
            ]
        )
        return "\n".join(lines)

    def reply(self, text: str, names: Names) -> briefs.Brief:
        if text == "!models":
            roles = [(role, names.name(title), self.alias(role)) for role, title in ROLES.items()]
            connections = {
                alias: (
                    briefs.model_id(
                        self.parent.config.model if target == "setup" and self.parent else target
                    ),
                    _prerequisites(target),
                )
                for alias, target in self._spec["instances"].items()
            }
            return briefs.directory(roles, connections, self.describe(names))
        fields = text.split()
        if len(fields) != 4 or fields[:2] != ["!models", "set"]:
            return briefs.models_help("syntax")
        role, alias = fields[2:]
        if role not in ROLES:
            return briefs.models_help("role")
        if alias not in self._spec["instances"]:
            return briefs.models_help("alias")
        self.select(role, alias)
        return briefs.saved(
            names.name(ROLES[role]),
            role,
            alias,
            briefs.model_id(self.label(role)),
            _prerequisites(self.target(role)),
        )

    def command(self, text: str, names: Names) -> str:
        response = self.reply(text, names)
        return response.document or response.ja


async def manage(args):
    from .config import _locks, home_dir

    if args.action == "free":
        try:
            for value in await opencode.catalog():
                print(value)
        except (TimeoutError, OSError):
            raise ValueError("OpenCode のカタログを取得できません。") from None
        return
    home = home_dir()
    if args.action in {"install", "set"}:
        with _locks(home):
            if args.action == "install":
                spec = read_spec(args.file)
                if "setup" in spec["instances"].values():
                    Model(ModelConfig.load(home))
                previous = read_spec(_file(home)) if args.replace else None
                install(home, spec, previous=previous)
            else:
                Registry.load(home).select(args.role, args.alias)
    registry = Registry.load(home)
    if args.action == "check":
        name = registry.label(args.role)
        print(f"{args.role} → {name}", flush=True)
        answer = await registry.client(args.role).propose(
            "Reply with only a JSON object with the key summary containing the requested word.",
            [{"role": "user", "content": "Write exactly LANTERN in summary."}],
            report=True,
        )
        if answer.summary.strip() != "LANTERN":
            raise ValueError("The test response did not match.")
        print("Received LANTERN. No tools or execution requested.")
        return
    print(registry.describe())
