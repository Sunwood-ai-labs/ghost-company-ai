"""GC-05 OS checks for a clean, disposable Ubuntu runner only."""

import argparse
import asyncio
import multiprocessing
import os
import platform
import signal
import socket
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ghostco.browser import Browser, BrowserError, Selection, broker
from ghostco.browser.engine import Engine


def check(ok: bool, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def child(identity, operation, args, unused):
    unused.close()
    signal.alarm(20)
    os.setgroups([])
    os.setgid(identity.pw_gid)
    os.setuid(identity.pw_uid)
    check(os.getresuid() == (identity.pw_uid,) * 3 and not os.getgroups(), "UID drop failed")
    operation(*args)


@contextmanager
def running(identity, unused, operation, *args):
    process = multiprocessing.get_context("fork").Process(
        target=child, args=(identity, operation, args, unused)
    )
    process.start()
    try:
        yield
        process.join(5)
        check(process.exitcode == 0, f"{operation.__name__} failed or timed out")
    finally:
        if process.is_alive():
            process.kill()
            process.join(2)
        process.close()


def files(home: Path):
    return home / "browser/work.json", home / "browser/work/synthetic.txt"


def server(home: Path, research_uid: int, control: socket.socket):
    async def run():
        engine = Engine(home)
        engine.root.mkdir(mode=0o700)
        _, marker = files(home)
        marker.parent.mkdir(mode=0o700)
        marker.write_text("synthetic", encoding="ascii")
        control.setblocking(False)
        loop = asyncio.get_running_loop()
        async with asyncio.TaskGroup() as group:
            task = group.create_task(broker.serve(engine, research_uid))
            for _ in range(100):
                if engine.research_uid == research_uid:
                    break
                await asyncio.sleep(0.01)
            check(engine.isolated(), "broker did not establish isolation")
            engine.root.chmod(0o750)
            try:
                engine.save("work", "synthetic", True)
            except BrowserError:
                check(not engine.isolated(), "unsafe profile permissions accepted")
            else:
                raise RuntimeError("sharing enabled with unsafe profile permissions")
            finally:
                engine.root.chmod(0o700)
            for share in (True, False, True):
                engine.save("work", "synthetic", share)
                for path in files(home):
                    check(bool(path.read_bytes()), "missing synthetic fixture")
                revision = engine.policy("work").revision.encode("ascii")
                await loop.sock_sendall(control, revision)
                check(await loop.sock_recv(control, 1) == b"+", "missing phase acknowledgement")
            task.cancel()

    asyncio.run(run())


def denied_files(home: Path):
    for path in files(home):
        try:
            path.read_bytes()
        except PermissionError:
            continue
        raise RuntimeError("cross-UID profile read succeeded")


def outsider(home: Path, uid: int):
    denied_files(home)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        client.connect(broker.address(uid))
        broker.authenticate(client, uid)
        try:
            client.sendall(b'["select","work",""]\n')
            check(client.recv(1) == b"", "broker returned data to unauthorized UID")
        except (ConnectionResetError, BrokenPipeError):
            pass


def research(home: Path, uid: int, revision: str, previous: str, share: bool):
    denied_files(home)
    os.environ["GHOSTCO_BROWSER_UID"] = str(uid)
    browser = Browser(home.parent / "research")
    current = browser.select("work")
    check(current == Selection("work", revision), "unexpected selection")
    if share:
        check(broker.request(uid, "validate", current) == "", "validation failed")
    for stale in [previous] if share else [previous, revision]:
        if not stale:
            continue
        try:
            broker.request(uid, "validate", Selection("work", stale))
        except BrowserError:
            continue
        raise RuntimeError("revoked or stale selection accepted")
    check(browser.select("work") == current, "broker unavailable after validation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-ubuntu", action="store_true", required=True)
    parser.parse_args()
    if sys.platform != "linux" or platform.freedesktop_os_release()["ID"] != "ubuntu":
        parser.error("requires disposable Ubuntu")
    if os.geteuid() != 0:
        parser.error("requires root to drop to three different UIDs")
    import pwd

    os.environ.clear()
    os.umask(0o077)
    owner, reader, other = identities = [pwd.getpwnam(n) for n in ("nobody", "daemon", "www-data")]
    check(len({p.pw_uid for p in identities}) == 3, "need distinct UIDs")
    check(all(min(p.pw_uid, p.pw_gid) > 0 for p in identities), "root identity")
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="gc05-") as tmp:
        root = Path(tmp)
        home = root / "owner"
        home.mkdir(mode=0o700)
        os.chown(home, owner.pw_uid, owner.pw_gid)
        root.chmod(0o711)
        parent, service = socket.socketpair(type=socket.SOCK_SEQPACKET)
        with parent, service:
            parent.settimeout(4)
            with running(owner, parent, server, home, reader.pw_uid, service):
                service.close()
                initial = ""
                for phase, share in (("grant", True), ("revoke", False), ("renew", True)):
                    revision = parent.recv(128).decode("ascii")
                    check(bool(revision) and revision != initial, "missing revision change")
                    if phase == "grant":
                        with running(other, parent, outsider, home, owner.pw_uid):
                            pass
                        print("unauthorized UID denied by broker and filesystem", flush=True)
                    with running(
                        reader, parent, research, home, owner.pw_uid, revision, initial, share
                    ):
                        pass
                    initial = initial or revision
                    print(f"{phase}: selection, validation and file permissions OK", flush=True)
                    parent.sendall(b"+")
    check(not root.exists(), "temporary directory remains")
    print("GC-05 broker OS checks passed, temporary files removed")


if __name__ == "__main__":
    main()
