import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tools import check_milestones as cli

M = {"number": 1, "state": "closed", "open_issues": 0, "closed_issues": 1}
PR = {"number": 7, "state": "closed", "milestone": {"number": 1}, "pull_request": {}}
FREE = {"number": 8, "state": "open", "milestone": None}


class MilestoneTest(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(cli.check([M], [FREE, PR]), [])
        self.assertTrue(cli.check([M], []))
        self.assertTrue(cli.check([M], [dict(PR, state="open")]))
        self.assertTrue(cli.check([dict(M, open_issues=1)], [PR]))

    def test_invalid(self):
        for milestones, issues in [
            ([M, M], [PR]),
            ([M], [PR, FREE, FREE]),
            ([M], [dict(PR, milestone={"number": 2})]),
            ([M], [dict(PR, milestone={})]),
            ([M], [dict(PR, state="merged")]),
            ([M], [{"number": 8, "state": "open"}]),
            ([dict(M, open_issues=False)], [PR]),
            ([dict(M, closed_issues=-1)], [PR]),
            ([M], [dict(PR, number=True)]),
            ([M], [None]),
            ({}, []),
        ]:
            with self.subTest(milestones=milestones, issues=issues), self.assertRaises(ValueError):
                cli.check(milestones, issues)

    def run_cli(self, pages):
        output = io.StringIO()
        with patch.object(cli, "_get", side_effect=pages) as get, redirect_stdout(output):
            status = cli.main()
        self.assertNotIn("secret", output.getvalue())
        return status, get.call_args_list

    def test_pages(self):
        with patch.object(cli, "SIZE", 1):
            status, calls = self.run_cli(
                [
                    ([M], True),
                    ([dict(M, number=2, closed_issues=0)], False),
                    ([], False),
                    ([FREE], True),
                    ([PR], False),
                    ([], False),
                ]
            )
        self.assertEqual(status, 0)
        self.assertEqual(
            [c.args for c in calls],
            [
                ("milestones", 1),
                ("milestones", 2),
                ("milestones", 3),
                ("issues", 1),
                ("issues", 2),
                ("issues", 3),
            ],
        )

    def test_missing_link(self):
        with patch.object(cli, "SIZE", 1):
            self.assertEqual(self.run_cli([([M], False), ([M], False)])[0], 2)

    def test_failure(self):
        for pages in [
            [OSError("secret")],
            [([M], False), ([], False)],
            [([M], True), ([], False)],
            [({"message": "secret"}, False)],
            [([M], False), ([PR, PR], False)],
        ]:
            self.assertNotEqual(self.run_cli(pages)[0], 0)
        with patch.object(cli, "MAX_PAGES", 1), patch.object(cli, "SIZE", 1):
            self.assertNotEqual(self.run_cli([([M], True)])[0], 0)

    @patch.object(cli, "HTTPSConnection")
    def test_transport(self, connection):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps([M]).encode()
        response.getheader.return_value = '<https://example.invalid/>; rel="next"'
        self.assertEqual(cli._get("milestones", 1), ([M], True))
        self.assertEqual(connection.call_args.args, ("api.github.com",))
        self.assertEqual(
            client.request.call_args.args,
            (
                "GET",
                "/repos/Sunwood-ai-labs/ghost-company-ai/milestones?state=all&per_page=100&page=1",
            ),
        )
        self.assertNotIn("Authorization", client.request.call_args.kwargs["headers"])
        for status in (301, 403, 500):
            response.status = status
            with self.assertRaises(ValueError):
                cli._get("issues", 1)
        response.status = 200
        response.read.return_value = b"invalid"
        with self.assertRaises(ValueError):
            cli._get("issues", 1)
