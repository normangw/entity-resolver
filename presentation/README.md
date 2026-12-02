# Final presentation (Deliverable 3)

Group 4: Yuhua Pang, Ken Qin, Norman Wang, Hongjin Zeng.

| File | What it is |
|---|---|
| [slides.pptx](slides.pptx) | The 12-slide deck for PowerPoint or Keynote, with speaker notes (Say / Why) under each slide |
| [slides.pdf](slides.pdf) | The same deck as a PDF |
| [script.md](script.md) | Who presents what, and the Say / Why notes for every slide |

Slides 1, 4–5 and 11 are the team's Canva design. Slides 2, 3, 6–10 and 12 are editable PowerPoint
slides. Slides 8–10 (Hongjin) are deliberately simple, with the detail in the speaker notes; the others
carry more on-screen detail, so the presenter can read from them if needed:

- **Slide 2, the problem** (from Yuhua's Google Slides): the user, three spellings that should become
  one Wikidata ID, the two bad ways to join, and the principle — a confident wrong match is the worst
  outcome, so the service says “not sure” before it says something wrong.
- **Slide 3, what it does** (from Yuhua's Google Slides): input, matching and output of `POST /resolve`,
  and the four outcomes — resolved, needs_review, unresolved, and 503 to retry.

- **Slide 6, what testers found:** four findings numbered 01–04 (same-name companies, junk input,
  non-companies, silent partial spreadsheets), each with what the tester typed, what we returned,
  why it was bad and the issue number.
- **Slide 7, what we changed:** one fix per finding, in the same 01–04 order, with how it works,
  its pull requests and what the tester's input gives now; then the 209-query evaluation results.
- **Slides 8–10** (from Hongjin's draft): one command to ship and one to roll back (22 s); four
  protections and the SLO; and the fresh-install postmortem in three steps.
- **Slide 12, live demo:** the four demo inputs with their expected answers, a before-class and
  network-failure checklist, and Q&A.

The deck follows the rubric's presentation points in order:

| Rubric point | Slides |
|---|---|
| The user and their problem | 1–3 |
| Architecture, at the level the audience needs | 4 |
| Baseline, improvements, how we measured success | 5, 7 |
| Homework 3 tester findings and what we did | 6–7 |
| Decisions, failures and lessons | 2, 10, 11 |
| Live demo on the Jetstream2 instance | 12 |

Every number on the slides comes from `docs/` and `eval/README.md` at release v0.2.0. The four demo
inputs were confirmed on v0.2.0 in [the deployment report](../deployment-report/) (Figures 10–13).
The live demo needs <https://team-4-final.cis240466.projects.jetstream-cloud.org/> to be up on the day;
the fallback is the recorded `curl` answer in the top-level README.
