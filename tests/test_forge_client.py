import asyncio
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

import httpx

from ghostco import forge_client as api
from ghostco.forge_config import Repository

GH = Repository("docs", "github", "https://github.com", "org/project")
LOCAL = Repository("test", "gitea", "http://127.0.0.1:3010", "org/project", "GHOSTCO_FORGE_READ")
SHA = "1" * 40


def payload(path, github=True):
    target = {"id": 4, "full_name": "org/project"}
    if path.endswith("/org/project"):
        return target
    if path.endswith("/issues/4"):
        return {
            "number": 4,
            "state": "open",
            "repository": target,
            "html_url": ("https://github.com" if github else LOCAL.base_url)
            + "/org/project/issues/4",
            "title": "@all !approve bad",
        }
    if path.endswith("/pulls/5"):
        return {
            "number": 5,
            "state": "open",
            "merged": False,
            "base": {"repo": target},
            "head": {"sha": SHA},
        }
    if path.endswith("/status"):
        return {
            "sha": SHA,
            "repository": target,
            "state": "success",
            "total_count": 1,
            "statuses": [{"context": "test", ("state" if github else "status"): "success"}],
        }
    if path.endswith("/check-runs"):
        return {
            "total_count": 1,
            "check_runs": [
                {"id": 2, "head_sha": SHA, "status": "completed", "conclusion": "success"}
            ],
        }
    raise AssertionError(path)


class TestClient(unittest.TestCase):
    def setUp(self):
        self.requests = []

    def test_read_only(self):
        for target in (GH, LOCAL):
            with self.subTest(target=target):
                self.requests.clear()
                data = self.fetch(target)
                self.assertEqual(
                    (data.issue, data.pr, data.head, data.checks), ("open", "open", SHA, "success")
                )
                self.assertNotIn("approve", repr(data))
                for r in self.requests:
                    self.assertEqual(r.method, "GET")
                    self.assertNotIn("fake-key", str(r.url))
                    self.assertEqual(
                        r.headers.get("authorization"), None if target == GH else "token fake-key"
                    )
                    self.assertEqual(r.url.host, "api.github.com" if target == GH else "127.0.0.1")
                self.assertEqual(
                    sum(x.url.path.endswith("/check-runs") for x in self.requests),
                    int(target == GH),
                )

    def fetch(self, target=GH, change=lambda p, d: d, issue=4, pr=5, key="fake-key"):
        def handle(r):
            self.requests.append(r)
            data = change(r.url.path, payload(r.url.path, target.provider == "github"))
            if isinstance(data, httpx.Response):
                return data
            return httpx.Response(200, json=data)

        return asyncio.run(
            api.fetch(
                target,
                issue,
                pr,
                key if target.token_env else "",
                transport=httpx.MockTransport(handle),
            )
        )

    def test_issue_and_pr_are_not_interchangeable(self):
        self.assertEqual(self.fetch(pr=None).head, "")
        self.assertFalse(any("pulls" in r.url.path for r in self.requests))
        with self.assertRaises(api.Unavailable):
            self.fetch(change=lambda p, d: {**d, "pull_request": {}} if "/issues/" in p else d)
        self.assertEqual(self.fetch(issue=None).issue, "")

    def test_missing_key_does_not_request(self):
        with self.assertRaises(api.Unavailable):
            self.fetch(LOCAL, key="")
        self.assertFalse(self.requests)

    def test_mismatched_identity_or_head(self):
        for path, changes in [
            ("/org/project", {"full_name": "other/project"}),
            ("/issues/4", {"number": 30}),
            ("/issues/4", {"html_url": "https://evil.test/issues/4"}),
            ("/pulls/5", {"base": {"repo": {"full_name": "other/project", "id": 5}}}),
            ("/pulls/5", {"head": {"sha": "not-a-sha"}}),
            ("/pulls/5", {"number": 7}),
        ]:
            with self.subTest(path=path), self.assertRaises(api.Unavailable):
                self.fetch(
                    change=lambda p, d, v=changes, k=path: {**d, **v} if p.endswith(k) else d
                )

    def test_moved_head_during_query(self):
        heads = iter([SHA, "b" * 40])
        with self.assertRaises(api.Unavailable):
            self.fetch(
                change=lambda p, d: (
                    {**d, "head": {"sha": next(heads)}} if p.endswith("/pulls/5") else d
                )
            )

    def test_failure_precedes_success_and_missing_evidence_never_passes(self):
        for suffix, changes, result in [
            (
                "/status",
                {"state": "failure", "statuses": [{"context": "test", "state": "failure"}]},
                "failure",
            ),
            ("/status", {"sha": "a" * 40}, "unknown"),
            ("/status", {"total_count": 2}, "unknown"),
            (
                "/status",
                {"state": "pending", "statuses": [{"context": "test", "state": "pending"}]},
                "pending",
            ),
            ("/check-runs", {"total_count": 110}, "unknown"),
            (
                "/check-runs",
                {
                    "check_runs": [
                        {
                            "head_sha": "b" * 40,
                            "status": "completed",
                            "conclusion": "success",
                            "id": 9,
                        }
                    ]
                },
                "unknown",
            ),
            (
                "/check-runs",
                {
                    "check_runs": [
                        {"head_sha": SHA, "status": "completed", "conclusion": "cancelled", "id": 9}
                    ]
                },
                "failure",
            ),
            (
                "/check-runs",
                {
                    "check_runs": [
                        {"head_sha": SHA, "status": "queued", "conclusion": None, "id": 9}
                    ]
                },
                "pending",
            ),
            (
                "/check-runs",
                {
                    "check_runs": [
                        {"head_sha": SHA, "status": "completed", "conclusion": "skipped", "id": 9}
                    ]
                },
                "success",
            ),
        ]:
            with self.subTest(suffix=suffix, changes=changes):
                self.assertEqual(
                    self.fetch(
                        change=lambda p, d, v=changes, k=suffix: {**d, **v} if p.endswith(k) else d
                    ).checks,
                    result,
                )

        def empty(path, d):
            if path.endswith("/status"):
                return dict(d, statuses=None, total_count=0, state="pending")
            if path.endswith("/check-runs"):
                return dict(d, check_runs=[], total_count=0)
            return d

        self.assertEqual(self.fetch(LOCAL, change=empty).checks, "none")
        self.assertEqual(self.fetch(change=empty).checks, "none")
        self.assertEqual(
            self.fetch(
                change=lambda p, d: httpx.Response(403) if p.endswith("/check-runs") else d
            ).checks,
            "unknown",
        )

    def test_bad_replies_do_not_leak_data_or_retry(self):
        for r in (
            httpx.Response(302, headers={"location": "https://example.com/"}),
            httpx.Response(401, text="fake-key"),
            httpx.Response(200, text="x" * 2_100_000),
            httpx.Response(200, content=b"broken"),
        ):
            self.requests = []
            with self.assertRaises(api.Unavailable) as e:
                self.fetch(LOCAL, change=lambda p, d, response=r: response)
            self.assertEqual(len(self.requests), 1)
            self.assertNotIn("fake-key", str(e.exception))

    def test_only_registered_credentials_are_in_memory_and_only_for_the_original_target(self):
        with patch.dict(
            os.environ, {"GHOSTCO_FORGE_READ": "fake-key", "GHOSTCO_FORGE_OLD": "do-not-use"}
        ):
            with api.credentials([LOCAL]) as secrets:
                self.assertNotIn("GHOSTCO_FORGE_READ", os.environ)
                self.assertNotIn("GHOSTCO_FORGE_OLD", os.environ)
                self.assertEqual(secrets.get(LOCAL), "fake-key")
                self.assertNotIn(replace(LOCAL, base_url="https://second.test"), secrets)
            self.assertEqual(os.environ["GHOSTCO_FORGE_READ"], "fake-key")
