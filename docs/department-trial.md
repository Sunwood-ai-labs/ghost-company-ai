# One exhibition, four departments and a decision to wait

On 21 December 2026, five AI participants used the same disposable Mattermost team, **Komorebi Works**. The company was preparing a fictional exhibition called HINATA. The CEO had to decide whether to open at 10:00 on 18 January and announce it to visitors.

**They held the opening and the announcement.** The crew could not finish setup before 10:15. Inspection of four spare lamps could only *start* then. None of those four counted towards the required 24.

## How the five participants worked

A separate agent controlled each signed-in account through the live Web App. Each received a job, the audience they could address and a stopping condition. They chose their next steps from the screen. They shared one project thread. The department accounts did not receive the CEO’s private conversation or a list of expected answers.

These were five AI sessions, all using GPT-6.3 Astra with low reasoning effort. The four employee bots inside Ghost Company used a separate local Qwen3 4B Instruct model. The browser dimensions below are CSS pixels. The exercise did not involve physical mobile devices or human research participants.

| Participant | Web App view | Evidence used and action taken |
| --- | --- | --- |
| Haru, Sales | English, 820 × 1180 | Compared the revised attendance with 20 lamps in stock. Reported a shortage of four. |
| Haruka, Engineering | Japanese, 1440 × 900 | Found one faulty spare out of five. Reported a maximum of four available **after** inspection. |
| Aoi, Quality | Japanese, 1280 × 800 | Read Engineering’s reply, checked the inspection slot and reported that only 20 lamps were cleared. Used clicks to select the file and reply, then Enter to send. |
| Kanade, Operations and Engineering | English, 1366 × 768 | Switched between two departments, recovered an unsent draft and added 45 minutes of setup to a 09:30 load-in. Reported 10:15. |
| Mana, CEO | Japanese, 390 × 844 | Read all four replies and the current project brief, sought a second opinion in a private DM and posted the decision in the original thread. |

The first department sessions started around 15:02 JST. Three reports had arrived by 15:05. The fourth arrived by 15:07, and the CEO posted the decision around 15:09. The handoff took roughly seven minutes, including time spent opening the sessions. We observed one run.

## What made the task difficult

- **An earlier proposal still looked plausible.** The shared project brief changed from 16 visitors at Wakaba Hall to 24 at Kaede Hall. Each department also had a different file named `HINATA/Brief.md`. Participants checked the room and the version. The project’s second version governed the decision.
- **Rin gave the wrong advice.** In the CEO’s DM, the local model recommended proceeding despite the two 10:15 constraints. Mana rejected that advice. The correct decision came from the four department reports.
- **The first AI discussion blurred responsibilities.** A repeat with only a better instruction still produced suggestions about the lighting test from all three employees. The app now sends each employee only the shared request and their part of a recognized assignment list. In the same three-bot scenario, only Quality then proposed the lighting test. With the initial brief, Research returned 16 visitors and Engineering returned 16 lamps. Quality suggested testing at the planned opening time, leaving no allowance for a failure. We clarified that a deadline is not a test start time. With the same brief, Quality then proposed testing **before** opening and checking that every lamp lights up. This is a proposal, and no test had run. In a separate staff briefing, checking only for a word related to each role let overlapping answers pass. Reading the screenshot exposed that gap. The scripted check now rejects preparation advice from the wrong role, and requires both the requested venue and each employee’s own subject. Free-form answers can still overlap.
- **Switching had friction.** The same guide could appear twice in a channel introduction. The last department action could fall below the phone viewport. A separate browser check now requires one functioning guide per room and all four actions to be fully visible at 390 px. Department names and file contents remain in their authors’ language.

## What we verified

The server showed exactly five replies on the decision post, one from each participant. None contained a file attachment, a department-only marker or the unsent draft. We read back the stored versions in all five rooms. The four department files were unchanged and the project contained both versions. The running model handled three proposals and the CEO’s private question. No execution was approved or started, and no external announcement was sent.

After the trial we repeated the original DM and a second case with 18 required, 15 confirmed, a 14:00 opening and a 14:20 prerequisite. Both replies held the opening and the external announcement. The ledger recorded two successful single-agent calls with measured token usage and zero approvals or executions. For these explicit timing conflicts the application compares the times and the model chooses a follow-up check. The model cannot override the comparison with an optimistic answer.

This check covers explicit prerequisites and proposed start times in the same message. It cannot tell whether an inspection actually passed. It does not infer elapsed durations, reconcile multiple calendars or establish that an arbitrary proposal is safe. When dates or time zones are ambiguous, confirm them before relying on the clock comparison.

## Repeat the exercise

Use a [disposable installation](departments.md), synthetic accounts and the [lab workflow](../.github/workflows/verify.yml). On Linux with the lab dependencies, Chrome and the plugin server available, these commands exercise the product paths independently.

```sh
python -B -m tools.lab_company
python -B -m tools.lab_meeting
python -B -m tools.lab_readiness
```

The first command builds one team with a directory, announcements, informal chat, four private departments and a private joint project. It tests registration, membership, the schedule picker, private drafts and files with identical names. The second checks a versioned discussion and a follow-up. The third sends two private requests through the running local model.

To repeat the **unscripted handoff**, start the [company fixture](../tools/lab_company.py) with `current=False`. Register Sales, Engineering, Quality and Operations, then run the coordinator with the returned roster and bot credentials. Ask the three employees for proposals on the first version. Call `revise` to publish the new brief before inviting the five participants. Give the four departmental participants their own accounts and the common decision thread. Ask them to report only their contribution. Ask the CEO to decide once the reports arrive. Keep the correct answers out of the instructions. Compare the resulting thread, private DM, document versions and execution ledger.

The scripts check reproducible conditions. They do not make choices for the five participants. Original account sessions and screenshots remain private. The separate [persona study](live-personas.md) describes the earlier single-user exercises.

[Department guide](departments.md) · [日本語の部署ガイド](departments.ja.md) · [Handoff #75](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/75) · [Permissions #76](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/76) · [Scheduling advice #77](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/77)
