"""Compare public GitHub milestone counters with issues (including pull requests).

Read at most 100 pages of 100 rows per collection. Exit 0 for agreement,
1 for differing counters, 2 for unavailable, incomplete or invalid data.
"""

import json
import re
from collections import Counter
from http.client import HTTPException, HTTPSConnection

SIZE = 100
MAX_PAGES = 100
REPO = "/repos/Sunwood-ai-labs/ghost-company-ai"
STATES = ("open", "closed")


class InvalidResponse(ValueError):
    """A required field or page was missing or inconsistent."""


def _integer(value, minimum=1):
    if type(value) is not int or value < minimum:
        raise InvalidResponse("invalid integer")
    return value


def _indexed(rows):
    if not isinstance(rows, list):
        raise InvalidResponse("invalid collection")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("state") not in STATES:
            raise InvalidResponse("invalid row")
        number = _integer(row.get("number"))
        if number in result:
            raise InvalidResponse("duplicate number")
        result[number] = row
    return result


def check(milestones, issues):
    """Return count differences, raising ValueError for inconsistent input."""
    targets = _indexed(milestones)
    actual = Counter()
    for issue in _indexed(issues).values():
        if "milestone" not in issue:
            raise InvalidResponse("missing membership")
        member = issue["milestone"]
        if member is None:
            continue
        if not isinstance(member, dict):
            raise InvalidResponse("invalid membership")
        number = _integer(member.get("number"))
        if number not in targets:
            raise InvalidResponse("unknown milestone")
        actual[number, issue["state"]] += 1

    differences = []
    for number, target in targets.items():
        for state in STATES:
            reported = _integer(target.get(f"{state}_issues"), 0)
            counted = actual[number, state]
            if reported != counted:
                differences.append(f"#{number} {state} reported={reported} counted={counted}")
    return differences


def _get(resource, page):
    # Construct every request locally. Never follow links or redirects.
    path = f"{REPO}/{resource}?state=all&per_page={SIZE}&page={page}"
    client = HTTPSConnection("api.github.com", timeout=15)
    try:
        client.request(
            "GET",
            path,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "ghost-company-ai-milestones",
            },
        )
        response = client.getresponse()
        if response.status != 200:
            raise InvalidResponse("unexpected HTTP status")
        links = response.getheader("Link", "")
        relations = re.findall(r'<[^>]+>;\s*rel="(next|last|first|prev)"', links)
        if links and (
            not relations
            or links.count("<") != len(relations)
            or len(set(relations)) != len(relations)
            or ("last" in relations and "next" not in relations)
        ):
            raise InvalidResponse("invalid pagination")
        return json.loads(response.read().decode("utf-8")), "next" in relations
    finally:
        client.close()


def _all(resource):
    rows = []
    for page in range(1, MAX_PAGES + 1):
        batch, more = _get(resource, page)
        if not isinstance(batch, list) or len(batch) > SIZE:
            raise InvalidResponse("invalid page")
        if (more and len(batch) != SIZE) or (page > 1 and not batch):
            raise InvalidResponse("incomplete page")
        rows.extend(batch)
        if not more:
            if len(batch) == SIZE and (
                page == MAX_PAGES or _get(resource, page + 1) != ([], False)
            ):
                raise InvalidResponse("missing next link or page limit")
            return rows
    raise InvalidResponse("page limit")


def main():
    try:
        milestones = _all("milestones")
        issues = _all("issues")
        differences = check(milestones, issues)
    except (OSError, HTTPException):
        print("request failed")
        return 2
    except (ValueError, RecursionError):
        print("invalid or incomplete response")
        return 2
    print(f"milestones={len(milestones)} issues+PRs={len(issues)} differences={len(differences)}")
    for difference in differences:
        print(difference)
    return int(bool(differences))


if __name__ == "__main__":
    raise SystemExit(main())
