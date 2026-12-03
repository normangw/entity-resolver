# Final presentation (Deliverable 3)

Group 4: Yuhua Pang, Ken Qin, Norman Wang, Hongjin Zeng.

| File | What it is |
|---|---|
| [slides.pptx](slides.pptx) | The 11-slide deck for PowerPoint or Keynote, with the transcript in the speaker notes |
| [slides.pdf](slides.pdf) | The same deck as a PDF |
| [script.md](script.md) | The transcript on its own, to print for rehearsal |

The slides are simple, with little text, on the same navy and white backgrounds as the team's Canva design,
and each one shows its page number (1 / 11 … 11 / 11). What to say is in the transcript below and in the
speaker notes. Slides 6 and 7 share the same 01–04 order: each tester finding on slide 6 has its fix on
slide 7. `slides.pdf` is exported from `slides.pptx`, so the two match.

## Who does what

About 9 minutes of speaking, plus the live demo and Q&A.

| Who | Slides | Speaking time | Also on the day |
|---|---|---|---|
| Yuhua Pang | 1–3 (title, the problem, what it does) | about 3 min | Memorizes the opening lines; keeps time |
| Norman Wang | 4–5 (architecture, baseline vs. improvements) | about 2 min | Instance unshelved, index loaded, site checked before class |
| Ken Qin | 6–7 (what testers found, what we changed) and 11 (live demo + Q&A) | about 2 min + 2 min demo | Demo page open on “model ready”; re-checks the four demo names on the live site in the dry run; backup curl answer ready; memorizes the closing lines |
| Hongjin Zeng | 8–10 (ship and roll back, secure and observable, a real failure) | about 2 min | Grafana open over the SSH tunnel in case someone asks |

## How the deck covers the rubric

| Rubric point | Slides |
|---|---|
| The user and their problem | 1–3 |
| Architecture, at the level the audience needs | 4 |
| Baseline, improvements, how we measured success | 5, 7 |
| Homework 3 tester findings and what we did | 6–7 |
| Decisions, a real failure and the lesson from it | 2, 10 |
| Live demo on the Jetstream2 instance | 11 |

Every number on the slides comes from `docs/` and `eval/README.md` at release v0.2.0. The four demo inputs were
confirmed on v0.2.0 in the deployment report (Figures 10–13). The live demo needs
<https://team-4-final.cis240466.projects.jetstream-cloud.org/> to be up on the day; the fallback is the recorded
`curl` answer in the top-level README.

## Transcript

Every slide has two paragraphs. **Say** is what the speaker tells the audience, in “we” language. **Why** explains why it is said that way, tied to a rubric point or a tip from the effective-presentations lecture, and names the repository document behind each number, so the speaker can answer questions instead of reading. The same text is in the speaker notes under each slide.

### Slide 1 — Entity Resolver: one company, one answer

*Yuhua, about 30 seconds*

**Say:** Raise your hand if you’ve ever tried to join two datasets on a company name. Wal-Mart Stores Inc., Walmart and 沃尔玛 are the same company, but to a computer they are three different strings. We’re Group 4 — Yuhua, Ken, Norman and Hongjin — and we built Entity Resolver: one company, one answer. It’s running right now on our Jetstream2 instance at the address on the screen, release 0.2.0. We’ll show you the problem, how it works, what our testers broke, how we ship and run it, and then you’ll see it live.

**Why:** The lecture says to start strong with a question and a concrete example rather than an outline, and to memorize the first sentence for lift-off. Naming all four presenters once means later hand-offs feel natural. The last sentence is a short “tell them what you’ll tell them.” Pointing at the live address up front signals to the grader that the app is running on the instance, which the rubric requires on presentation day (the address and release are in the top of the README).

### Slide 2 — The problem

*Yuhua, about 1 minute*

**Say:** Our user is an analyst joining vendor, contract or news data on company names. The same company arrives written many ways — Wal-Mart Stores Inc., Walmart, 沃尔玛 — and all of them should become one record: Walmart, Wikidata ID Q483551. That ID is a stable join key. Without it you have two bad options. Join on the raw text, and one supplier splits into many rows. Join with a loose fuzzy match, and different companies are incorrectly merged. So here is the principle behind almost every decision we made: a confident wrong match is the worst outcome. A wrong match with high confidence looks verified, nobody checks it, and it goes straight into the join. An unresolved result gets noticed, gets checked and gets fixed. So the service says “not sure” before it says something wrong — precision over recall.

**Why:** The rubric’s first presentation point is “Start with your user and their problem,” and the slide shows only the picture you are describing: three spellings, one ID, one principle. The two bad joins and why a blank beats a wrong answer live in this transcript, not on the slide, so the audience listens instead of reading. Stating one principle early gives a four-speaker talk a single thread, and the lecture notes that audiences remember the beginning and stories best; every later trade-off — the scorer, the tester fixes, the 503s — then sounds like a consistent decision. The user and principle are in section 1 of docs/discussion.md.

### Slide 3 — What it does

*Yuhua, about 1.5 minutes*

**Say:** Here’s what the service does, left to right. Input: a company name, plus an optional language and region — six languages and six region options — or a whole spreadsheet column uploaded on the web page. Matching: we clean and normalize the name, try it as typed and then cleaned variants, and match it against the local aliases of 14,127 companies with RapidFuzz, accepting only a similarity of 0.90 or more. If nothing local matches and the region is “world”, we fall back to Wikidata. An optional GLEIF cross-check for close matches is off by default. Output: one structured record — the English canonical name for consistent joins, the Wikidata ID, headquarters, country, the alias it matched, a confidence and the source. Confidence measures name similarity, not the probability of being correct. And every answer has one of four outcomes: resolved; resolved but flagged needs_review when it is ambiguous, borderline between 0.90 and 0.95, or a known merger or split; unresolved when nothing meets the bar; or a 503 to retry when Wikidata is temporarily down. No reliable match, no forced answer. Norman will show you how it works underneath.

**Why:** Before the architecture, the audience needs to know what goes in and what comes out, or the boxes on the next slide mean nothing. The slide shows just input, matching and output, then the four outcomes as single words; the details — six languages, six regions, the 0.90 threshold, the record’s fields — are in this transcript, so say them rather than showing them. The details are checkable in the code: the languages and regions are in src/entity_resolver/models.py, the 0.95 review line is in main.py, and README.md explains why confidence is similarity, not probability — a likely question. The last line repeats the principle from slide 2, which is the “tell them what you told them” the lecture recommends. End with the named hand-off to Norman.

### Slide 4 — Architecture

*Norman, about 1.5 minutes*

**Say:** Here’s the system we actually built. Everything runs on one Jetstream2 instance under Docker Compose. From the internet there is one way in: Caddy, our reverse proxy, on ports 80 and 443, with HTTPS. Behind it, one FastAPI process matches names with RapidFuzz against the aliases of 14,127 listed companies. That takes about 1.3 milliseconds, so the matcher runs inside the API — a separate model server would cost more in network time than the model itself. When a name isn’t in our index, like a brand, we ask the Wikidata API, and every call there has a time limit: 5 seconds per call, 15 per lookup, with retries and a circuit breaker. The GLEIF tiebreak for close calls is off by default. Prometheus and Grafana run internally only, and GitHub Actions builds the image that deploy.sh puts on the instance.

**Why:** The rubric says to walk through the architecture “keeping the technical detail at the level your audience needs … without going deep into a rabbit hole.” So the script explains choices — one door, the model inside the API, limits on Wikidata — rather than every component. The 1.3 ms figure is in docs/architecture.md (“Where the model lives”), the time limits are rows 9–13 of docs/time-limits.md, and the full process, execution and state diagrams are in docs/architecture.md. Point there if someone wants more detail.

### Slide 5 — Baseline vs. improvements

*Norman, about 1.5 minutes*

**Say:** How do we know the answers are right? We built a labeled set of 176 queries: messy variants, typos, suffixes, other languages, and names that must stay unresolved. Our baseline, exact match, was 79.9% accurate — safe, but it misses every typo. Our first improvement, WRatio, looked better at 95.8%. But look at the light-grey bars: it left only 9.4% of unlisted names unresolved. It matched almost everything to something — “instagram” came back as Norfolk Southern Railway. So we chose plain ratio at 0.90. Wrong answers fell from 4.2% to 0.7%, and every unlisted name stays unresolved. The price is about 5% of true matches, mostly typos, which now come back unresolved instead. Then we gave it to real users — Ken?

**Why:** The rubric asks us to “discuss your baseline, your improvements, and how you measured success,” and the lecture says a chart should answer one question — here, “which scorer makes fewer confident mistakes?” The bars carry their values, so point at the two that matter — 4.2% wrong for WRatio, and its 9.4% unresolved — rather than reading every number. The instagram example makes a percentage memorable, and naming the cost shows the trade-off was deliberate. Every number is in the Results table of eval/README.md and section 3 of docs/discussion.md, so the professor can reproduce it.

### Slide 6 — 55 issues · all answered · 34 led to a fix

*Ken, about 1.5 minutes*

**Say:** Thanks, Norman. Our own evaluation said we were wrong only 0.7% of the time. Then, in Homework 3, we gave the live app to testers — students from other groups who used it like real users and reported every problem as a GitHub issue. In one afternoon, they found wrong answers our evaluation had never tried. They fell into four groups. First, same-name companies: “Tesco PLC” and “Meta” came back as a different company with the same name, at 100% confidence. Second, junk input: an emoji became Bitcoin, the letter “T” became AT&T, and “N/A” — which just means no answer — became an electrical substation. Third, non-companies: “Georgetown University”, our own school, came back as Georgetown University Press — a different organization, and a university isn’t a company at all. Fourth, silent spreadsheets: a job showed a green “Done” even though 91% of the rows had never been looked up. Look at what these four have in common: each one is a confident wrong answer — the one outcome our whole design was meant to prevent. In total, testers filed 55 issues. We answered every one, with a fix, an explanation, or a written reason not to fix it, and 34 led to a fix. Here’s what we changed.

**Why:** The rubric asks us to “share a few findings from your Homework 3 testers and what you did about each.” Each card shows only the finding and one example; the other examples (Meta, the emoji, the letter T) are in this transcript. Point at each card as you say it. The examples are what the audience will remember, and the Georgetown one usually gets a laugh in the middle of the talk, where the lecture says attention drops. Say “we answered,” not “I answered”: the lecture says success is “we.” The issue numbers are #33, #75/#85, #78 and #76; all 55 responses are in docs/tester-responses.md, tracked in issue #104, and “34 led to a fix” matches section 4 of docs/discussion.md.

### Slide 7 — What we changed

*Ken, about 1.5 minutes*

**Say:** Here’s what we changed — one fix for each problem, in the same order as the last slide. And every fix follows the same rule: if we’re not sure, we say so instead of guessing. First, same-name companies. “Tesco PLC” came back as a different company that shares the name, at 100%. Now, when several companies share a name, we return the top-level company and flag it needs review, so the analyst checks it instead of trusting it. Second, junk input. An emoji became Bitcoin, the letter “T” became AT&T, and “N/A” became an electrical substation. Now placeholders, symbols and single letters never match, and very short names must match exactly — junk stays unresolved. Third, non-companies. “Georgetown University”, our own school, came back as Georgetown University Press. Universities, cities and groups like the UN aren’t companies, so now we skip them and the answer stays unresolved. Fourth, silent spreadsheets. When Wikidata was slow, a job could finish with a green “Done” while 91% of the rows had never been looked up, so blank rows looked like “no match.” Now those rows are marked retry, the job ends amber, “Partly done”, with the count, and running it again looks up only the rows that are left. Then we turned the testers’ inputs into permanent tests, so these bugs can’t come back. Across 209 test queries, 94.8% of answers are correct, only 0.6% are wrong, and 98.1% of names that shouldn’t match are correctly left alone. Now, how do we ship this and keep it running? Hongjin.

**Why:** This slide finishes the “what you did about each” part of the rubric and closes the loop with Norman’s baseline slide: the same kind of measurement, now including real users’ inputs. Rows 01–04 match cards 01–04 on the previous slide exactly, so the audience can follow each finding to its fix; how each fix works is in this transcript, and the pull requests are #95, #67/#122, #124 and #68. The pull request numbers are on the slide for the grader; the 209-query figures are from the “Service path” section of eval/README.md and section 3 of docs/discussion.md.

### Slide 8 — Ship and roll back with one command

*Hongjin, about 1 minute*

**Say:** Shipping is one command. deploy.sh 0.2.0 pulls the release, starts it, checks its health, and then checks a fixed set of known answers — so if Walmart ever stops being Walmart, the deploy fails even when every status code is 200. Rolling back is the same script with --previous, and in our drill it took 22 seconds. And nothing reaches the server untested: every push runs lint, type checks, 294 tests, a secret scan, and an image build with a smoke test.

**Why:** The rubric’s summary says the team must “ship and roll back with one command,” so the slide shows exactly two commands and one number. Say the known-answer check out loud: it is the step that ties shipping back to our principle about wrong answers. The 22 seconds is from the 2026-11-27 drill log in section 3 of docs/runbook.md; the pipeline is .github/workflows/ci.yml and release.yml. If asked, the images are published to the GitHub Container Registry under the commit and the version tag — they are not signed.

### Slide 9 — Secure and observable

*Hongjin, about 1 minute*

**Say:** The service is public, but only we can run it. Four things protect it. HTTPS only: Caddy is the one way in, on ports 80 and 443. An API key: the batch endpoint and /metrics answer 401 without it, and each user sees only their own uploads. Rate limits: too many requests get a 429 with a Retry-After. And dashboards: every request has an id in the logs, and Prometheus and Grafana show requests, errors and latency. Our objective: at least 95% of POST /resolve requests finish in under one second, over a rolling 30 days.

**Why:** The rubric expects HTTPS, protected routes, rate limits, request-id logging, metrics in Grafana, and one service level objective; four tiles let the grader tick them off without a checklist on screen. Keep each tile to one sentence and let the SLO line close the slide. Sources: docs/security.md and docs/slo.md. If asked about Kubernetes: two copies would break in-memory state — uploads, rate limits, cache, circuit breaker — and we would move it to Redis and shared storage (docs/scaling.md). There is no language model, so an untrusted upload cannot make the service send data out.

### Slide 10 — A real failure

*Hongjin, about 1 minute, then hand over to Ken*

**Say:** Here’s something that actually broke. Our old instance’s disk was 95% full, so we did a real fresh install on a new one, following our runbook. Loading the company index failed with “Permission denied.” The cause: a brand-new Docker volume takes its owner from the image, and our Dockerfile never created the index folder — so the volume belonged to root, and our non-root app couldn’t write to it. We fixed it the same day: the image now creates the folder, and CI checks it. Users saw nothing, because the old instance kept serving until the new one passed every check. The lesson we took: rehearse the procedures, not just the tests — a real install found what our whole test suite did not. Ken will show you the service live.

**Why:** The rubric asks for a postmortem of “something that actually broke”: what users saw, why it happened, and what we changed. The slide gives the three beats in order — what happened, the cause, the fix — so you can tell it as a short story instead of reading it. The full write-up is docs/postmortem-fresh-install.md and the fix is PR #126. This is also where the talk states its lesson learned, which the rubric’s last point asks for. Be exact if asked: it was a Docker named volume, not a host folder, and it was loading the index that failed, not the app crashing; the app correctly refused to start until the index was there.

### Slide 11 — Live demo + Q&A

*Ken, about 2 minutes, then everyone for Q&A*

**Say:** Let’s see it live. This is our page, served over HTTPS by the same app. First, a messy name: Wal-Mart Stores Inc. — Walmart, Q483551, straight from our local index. Second, a Chinese name, 丰田汽车 — one English answer, Toyota. Third, 腾讯 — Tencent; the Wikidata id is the same whatever the language, and that id is what an analyst joins on. Fourth, YouTube: it isn’t a listed company, so the service asks Wikidata live and returns its parent, Google — flagged for review, because more than one entity shares the name. That’s one company, one answer, whatever language the name is written in. Thank you — we’d be happy to take your questions.

**Why:** The rubric requires the app to be running on the final lecture day “so that you can deliver a live demo,” and says the professor should be able to reproduce what we show; Walmart and YouTube are the README’s demo examples. All four inputs were confirmed on release v0.2.0 on 1 December (deployment report, Figures 10–13): Toyota is Q53268 and Tencent Q860580. Before class, open the page and wait for “model ready”; if the network fails, show the README’s recorded curl answer. This slide closes the talk, so memorize its last two sentences — the lecture says to memorize your closing line. In Q&A, whoever presented a topic answers it, and the lecture is clear that “I don’t know” is fine and equivocating is not.
