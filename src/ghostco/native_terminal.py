"""Keep a suspended TUI parent from consuming a nested picker's Escape key."""

import asyncio
import runpy
import sys
from functools import wraps


def install():
    if sys.platform == "win32":
        return
    from harness.tui.chat import Chat

    original = Chat._view

    @wraps(original)
    async def view(chat, coroutine):
        parent = chat.app
        stream = parent.input
        # prompt_toolkit 3.0.52 detaches the reader but leaves the previous
        # key's delayed VT flush alive. Both apps share the same input parser.
        flush = stream.flush_keys
        overridden = "flush_keys" in vars(stream)

        def active_flush():
            if parent._running_in_terminal and asyncio.current_task() in parent._background_tasks:
                return []
            return flush()

        stream.flush_keys = active_flush
        try:
            return await original(chat, coroutine)
        finally:
            if overridden:
                stream.flush_keys = flush
            else:
                del stream.flush_keys

    Chat._view = view


if __name__ == "__main__":
    install()
    sys.argv[0] = "harness"
    runpy.run_module("harness", run_name="__main__", alter_sys=True)
