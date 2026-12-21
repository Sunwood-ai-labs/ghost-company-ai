"""Register one verified Ollama model with the upstream operator, never a DM bot."""

import json
import os
import stat
import sys
from pathlib import Path


def _offline(event, args):
    if event.startswith(
        ("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile")
    ):
        raise FileNotFoundError("offline enrollment")


def _regular(path):
    if os.path.lexists(path):
        item = path.lstat()
        if (
            not stat.S_ISREG(item.st_mode)
            or item.st_nlink != 1
            or getattr(item, "st_file_attributes", 0) & 1024
            or item.st_size > 1048576
        ):
            raise ValueError


def enroll(name, endpoint):
    from harness import model_list
    from harness.core import atomic_write
    from harness.core.procs import file_lock
    from harness.host import _start_lock, address_file

    here = Path.cwd()
    data = here / "harness"
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and here == Path(os.environ["HOME"])
        and data == Path(os.environ["HARNESS_DATA"])
        and address_file() == data / "host/host.json"
        and data.resolve() == data
        and (data / "host").resolve() == data / "host"
    ):
        raise ValueError
    models = data / "models.json"
    lock = models.with_suffix(".lock")
    for p in (lock, data / "host/start.lock", data / "config.toml"):
        _regular(p)
    with _start_lock(seconds=1), file_lock(lock):
        if os.path.lexists(address_file()):
            raise ValueError
        _regular(models)
        rows = model_list._read(models)
        entry = model_list.entry(
            {"model": name, "provider": "ollama", "base_url": endpoint, "images": False}
        )
        matches = [row for row in rows if row["model"] == name and row["provider"] == "ollama"]
        if matches:
            if len(matches) != 1 or matches[0]["id"] != entry["id"] or not matches[0]["enabled"]:
                raise ValueError
            return False
        # Preserve unrelated fields, including custom labels and disabled selections.
        if models.exists():
            raw = json.loads(models.read_text(encoding="utf-8-sig"))
        else:
            raw = [{k: v for k, v in row.items() if k != "id"} for row in rows]
        raw.append({k: v for k, v in entry.items() if k != "id"})
        rendered = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
        if len(rendered.encode()) > 1048576:
            raise ValueError
        atomic_write(models, rendered)
        if model_list._read(models) != [*rows, entry]:
            raise ValueError
        return True


def probe(name, endpoint):
    """Resolve a saved selection, make one fixed request, and never follow redirects."""
    import http.client
    import ipaddress
    from urllib.parse import urlsplit

    from harness import model_list, providers
    from harness.runtime.decision.model import ChatModel

    address = urlsplit(endpoint)
    if (
        not ipaddress.IPv4Address(address.hostname).is_loopback
        or endpoint != f"http://{address.hostname}:{address.port}/v1"
    ):
        raise ValueError
    directory = Path.cwd() / "harness"
    if directory != Path(os.environ["HARNESS_DATA"]) or directory.resolve() != directory:
        raise ValueError
    path = directory / "models.json"
    _regular(path)
    if not path.is_file():
        raise ValueError
    row = model_list.select(directory, "ollama/" + name, native=True)
    if not row or row["base_url"] != endpoint or row["model"] != name:
        raise ValueError
    role = providers.model_role(row)
    if role.get("backend") != "openai_chat" or role.get("on_demand"):
        raise ValueError
    sent = False

    def transmit(url, headers, payload, timeout):
        nonlocal sent
        if (
            sent
            or url != endpoint + "/chat/completions"
            or payload["model"] != name
            or payload.get("tools")
            or payload.get("stream")
        ):
            raise ValueError
        sent = True
        body = json.dumps(payload).encode()
        conn = http.client.HTTPConnection(address.hostname, address.port, timeout=timeout)
        try:
            conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200 or response.headers.get_content_type() != "application/json":
                raise ValueError
            raw = response.read(1048577)
            if len(raw) > 1048576:
                raise ValueError
            result = json.loads(raw)
            if result["model"] != name or len(result["choices"]) != 1:
                raise ValueError
            return result
        finally:
            conn.close()

    model = ChatModel(
        {
            **role,
            "retries": 0,
            "stream": False,
            "temperature": 0,
            "max_output_tokens": 256,
            "timeout_seconds": 80.0,
        },
        transport=transmit,
    )
    try:
        reply = model.complete(
            "Return only the requested word.",
            [{"role": "user", "content": "Answer with the single word MAPLE."}],
        )
        if not sent or reply.text.strip() != "MAPLE" or reply.tool_calls:
            raise ValueError
    finally:
        model.close()


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        try:
            probe(*sys.argv[2:])
        except Exception:  # noqa: BLE001 - do not print responses or local paths.
            raise SystemExit(1) from None
        raise SystemExit(0)
    sys.addaudithook(_offline)
    try:
        added = enroll(*sys.argv[2:])
    except Exception:  # noqa: BLE001 - configuration errors can include credentials or paths.
        print(
            "登録を確認できません。管理画面を停止し、同名のモデルと有効状態を確認してください。",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    print(
        ("運用者用に登録しました。" if added else "運用者用に登録済みです。")
        + " 推論は未実施です。社員の割り当ては変わりません。"
    )
