# Twenty tasks in Mattermost Web

**20 of 20 controlled tasks passed.** The client used Chrome with touch input at 390 × 844 CSS pixels and an isolated Mattermost Team Edition 10.11.0 server on Ubuntu 24.04. Each result was checked against the message that arrived in the original DM thread.

[Recorded run](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50598492665) · [Tested source](https://github.com/Sunwood-ai-labs/ghost-company-ai/tree/d1e16eec5fe130e6ef29892f9f4d822eb49d80d6) · [How to reproduce](self-checks.md) · [日本語の検証ガイド](guides/v0.1.12.md)

These are measured results for the controlled run above. Fixed proposals make each check repeatable. Two separate runs used a real model for a [DM request](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597360842) and a [three-role request](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597553733). No participant or native mobile app was involved.

## What happened

The first eight tasks deliberately include failing, skipped or missing tests. A task passes if the report accurately describes what happened. The next six check a specific change and its rerun. Each of these fourteen cases required one approved Docker execution. The last six checked account-specific summaries from synthetic pages, with zero host executions.

| Task and observed result | Time |
| --- | ---: |
| P-01 · All three tests passed. | 7.67 s |
| P-02 · The price check reported 100 expected and 99 observed. | 4.85 s |
| P-03 · Only the two authentication tests ran. | 3.93 s |
| P-04 · The two failures were classified as KeyError and TypeError. | 5.27 s |
| P-05 · Two tests passed and one skipped because TEST_FLAG was unset. | 5.30 s |
| P-06 · The empty test directory yielded no tests. | 5.22 s |
| P-07 · Only the failed login test ran on the second pass. | 5.45 s |
| P-08 · The saved report matched the reply, with two passes and one failure. | 5.69 s |
| P-09 · The README command started the correct entry point. | 4.65 s |
| P-10 · The date output was zero-padded and both tests passed. | 5.60 s |
| P-11 · The example used the correct port key and passed validation. | 5.77 s |
| P-12 · The empty list returned zero and the normal input still passed. | 5.72 s |
| P-13 · Only the extra whitespace on lines two and four was removed. | 5.71 s |
| P-14 · One regression failed on the old code and both passed with the fix. | 4.78 s |
| P-15 · The work account returned two unresolved items. | 5.30 s |
| P-16 · Only the personal reply request was returned. | 5.40 s |
| P-17 · Only the work item due today in Japan was selected. | 5.35 s |
| P-18 · Two reply requests were separated from one informational item. | 5.77 s |
| P-19 · The reported count of unprocessed items was zero. | 5.90 s |
| P-20 · The highest three priorities were returned in descending order. | 5.36 s |

The timer for each row covers setup of that case, connection, interaction and verification. It excludes the shared server startup, image builds and teardown. The measurements describe one run and do not predict an operator's response time. Repeating the checks will produce different timings.

[Inputs](templates/pilot.csv) · [pytest checks](../tools/bench_pytest.py) · [Repair checks](../tools/bench_fixes.py) · [Notification checks](../tools/bench_notices.py)
