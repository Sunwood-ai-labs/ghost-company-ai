"""The optional upstream route belongs only to the local executable."""

import contextlib
import io
import sys
import unittest
from unittest.mock import patch

from ghostco import cli


class GhostCommand(unittest.TestCase):
    def test_management_aliases_pass_exact_arguments(self):
        for executable, command in (("ghostco", "ghost"), ("nekoshift", "agent")):
            words = ["about", "--identity", "sora", "--json"]
            with (
                self.subTest(executable=executable),
                patch.object(sys, "argv", [executable, command, *words]),
                patch("ghostco.upstream.main", return_value=4) as run,
            ):
                self.assertEqual(cli.main(), 4)
                run.assert_called_once_with(words)

    def test_refuse_unlisted_chat_without_starting_child(self):
        with (
            patch.object(sys, "argv", ["ghostco", "ghost", "chat", "send"]),
            patch("subprocess.run") as start,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(cli.main(), 2)
            start.assert_not_called()
