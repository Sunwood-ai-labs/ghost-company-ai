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
| Choose a previous version before asking for advice | After opening version one, the owner prepared a draft for that version. A saved draft was left untouched. English search and the Japanese labels worked in the same browser. | [Search and draft check](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50630651305/job/156228436437) |
| Ask for three different suggestions | The owner selected the first agenda even though the second was available. Research checked the room for twelve attendees, Dev covered projection, and QA checked remote audio. Only Research received the follow-up. A guest triggered no inference. | [Three employee accounts and four Qwen3 calls](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50635626827/job/156244094174) |
| Keep a customer message to one sentence | In the narrow Chrome view, the first reply named the shop and April 17. The same thread returned just the date. A separate conversation returned only its own room name. | [Three Qwen3 DM replies](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50634802117/job/156241501834) |
| Ask a follow-up in a DM | Qwen 2.5 3B answered three messages. Only the second request received the prior exchange. A new conversation received no prior history. No approval, program execution or code block appeared. | [Real model, three replies](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284902) |
| Refuse altered or stale approvals | The Linux suite passed 975 tests and 449 subtests. All 24 mapped development checks passed. Formal field acceptance is tracked separately. | [Runtime and recovery tests](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284849) |

The dialogue and meeting checks use `qwen3:4b-instruct-2507-q4_K_M`. Earlier trials caught extra sentences, missing venue names and suggestions that repeated the other roles. The revised checks require the original names, dates and role-specific details. They compare the relay input, generated text and messages received in Mattermost. They cover these examples only. Models can still misinterpret a request.

All [20 scripted tasks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50631756834/job/156233284796) ran at 390 × 844. Those tasks use fixed proposals. The DM conversation and the team exercise above used real inference.

The [scenario definitions](journey-results.md) identify the roles and limitations of the scripted interactions. An approval permits one execution. Recording a decision on a reviewed patch leaves publication and delivery separate.
