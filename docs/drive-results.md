# Shared files and private decisions

Use [the drive setup guide](drive.md) or [the Japanese instructions](drive.ja.md) to install the receiver and the Linux amd64 plugin together. A room has one shared library. A bot DM has its own separate library. Members can read earlier revisions in a room they have joined. A folder name alone does not make a document private.

### What the disposable environment verified

The test accounts and meeting details are synthetic. The server is Mattermost Team Edition 10.11.0. Desktop and narrow-screen interactions use Chrome on Ubuntu. These results are development checks. No phone owner or personal data was involved.

| Action | Observed result | Evidence |
| --- | --- | --- |
| Save a document and let a colleague update it | Both authors and versions survived a restart. A stale update was rejected. A former member could no longer list, read or write. No chat attachment was created. | [Storage and access test](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284976) |
| Find an older revision | Folder and filename searches, English labels and returning to Japanese worked. At a width of 390 pixels, the browser displayed v1 and downloaded the exact 77 bytes of v2. | [Browser checks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284976) |
| Read code before approving | The owner opened the referenced version in the matching private conversation. Dev and QA received separate execution approvals. The original project did not change. | [Real Docker and Chrome](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233285010) |
| Inspect and decide | The lead reviewed a resubmission, checked a two-page diff, rejected two incorrect references and recorded one adoption using a short code tied to that review. | [Lead and CEO scenarios](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284913) |
| Ask a follow-up in a DM | Qwen 2.5 3B answered three messages. Only the second request received the prior exchange. A new conversation received no prior history. No approval, program execution or code block appeared. | [Real model, three replies](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284902) |
| Refuse altered or stale approvals | The Linux suite passed 975 tests and 449 subtests. All 24 mapped development checks passed. Formal field acceptance is tracked separately. | [Runtime and recovery tests](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284849) |

All [20 scripted tasks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284796) ran at 390 × 844. Those tasks use fixed proposals. The DM conversation and the team exercise above used real inference.

The [scenario definitions](journey-results.md) identify the roles and limitations of the scripted interactions. An approval permits one execution. Recording a decision on a reviewed patch leaves publication and delivery separate.
