# Final presentation script

Group 4. Twelve slides: the team's Canva design, with slides 2–3 from Yuhua's Google Slides and slides 6, 7 and 12 rebuilt with more on-screen detail (the findings on slide 6 and the fixes on slide 7 share the same 01–04 order). About 11–12 minutes of speaking plus the demo and Q&A.

Every slide has two paragraphs. **Say** is what the speaker tells the audience, in “we” language. **Why** explains why it is said that way, tied to a rubric point or a tip from the effective-presentations lecture, and names the repository document behind each number, so the speaker can answer questions instead of reading.

## Who does what

| Who | Slides | Speaking time | Also on the day |
|---|---|---|---|
| Yuhua Pang | 1–3 (title, problem, what it does) and 11 (lessons) | about 4 min | Memorizes the opening and closing lines; keeps time |
| Norman Wang | 4–5 (architecture, baseline vs. improvements) | about 3 min | Instance unshelved, index loaded, site checked before class |
| Ken Qin | 6–7 (what testers found, what we changed) and 12 (live demo) | about 3 min + 2 min demo | Demo page open on “model ready”; the four demo names were confirmed on v0.2.0, re-check them on the live site in the dry run; backup curl answer ready |
| Hongjin Zeng | 8–10 (ship and roll back, secure and observable, a real failure) | about 4 min | Grafana open over the SSH tunnel in case someone asks |


Before the day: one full dry run together in the room, slow pace, hard parts first (slides 4–5 and 9), with the demo run on the live site.





## Slide 1: Entity Resolver: one company, one answer

*Yuhua, about 30 seconds*

**Say:** Raise your hand if you’ve ever tried to join two datasets on a company name. Wal-Mart Stores Inc., Walmart and 沃尔玛 are the same company, but to a computer they are three different strings. We’re Group 4 — Yuhua, Ken, Norman and Hongjin — and we built Entity Resolver: one company, one answer. It’s running right now on our Jetstream2 instance at the address on the screen, release 0.2.0. We’ll show you the problem, how it works, what our testers broke, how we ship and run it, and then you’ll see it live.

**Why:** The lecture says to start strong with a question and a concrete example rather than an outline, and to memorize the first sentence for lift-off. Naming all four presenters once means later hand-offs feel natural. The last sentence is a short “tell them what you’ll tell them.” Pointing at the live address up front signals to the grader that the app is running on the instance, which the rubric requires on presentation day (the address and release are in the top of the README).


## Slide 2: The problem

*Yuhua, about 1 minute*

**Say:** Our user is an analyst joining vendor, contract or news data on company names. The same company arrives written many ways — Wal-Mart Stores Inc., Walmart, 沃尔玛 — and all of them should become one record: Walmart, Wikidata ID Q483551. That ID is a stable join key. Without it you have two bad options. Join on the raw text, and one supplier splits into many rows. Join with a loose fuzzy match, and different companies are incorrectly merged. So here is the principle behind almost every decision we made: a confident wrong match is the worst outcome. A wrong match with high confidence looks verified, nobody checks it, and it goes straight into the join. An unresolved result gets noticed, gets checked and gets fixed. So the service says “not sure” before it says something wrong — precision over recall.

**Why:** The rubric’s first presentation point is “Start with your user and their problem,” and the slide reads top to bottom in the order you speak: the user, the three spellings, the one ID, the two bad joins, the principle, and the two boxes that explain it. If you forget a line, read the next box. Stating one principle early gives a four-speaker talk a single thread, and the lecture notes that audiences remember the beginning and stories best; every later trade-off — the scorer, the tester fixes, the 503s — then sounds like a consistent decision. The user and principle are in section 1 of docs/discussion.md.


## Slide 3: What it does

*Yuhua, about 1.5 minutes*

**Say:** Here’s what the service does, left to right. Input: a company name, plus an optional language and region — six languages and six region options — or a whole spreadsheet column uploaded on the web page. Matching: we clean and normalize the name, try it as typed and then cleaned variants, and match it against the local aliases of 14,127 companies with RapidFuzz, accepting only a similarity of 0.90 or more. If nothing local matches and the region is “world”, we fall back to Wikidata. An optional GLEIF cross-check for close matches is off by default. Output: one structured record — the English canonical name for consistent joins, the Wikidata ID, headquarters, country, the alias it matched, a confidence and the source. Confidence measures name similarity, not the probability of being correct. And every answer has one of four outcomes: resolved; resolved but flagged needs_review when it is ambiguous, borderline between 0.90 and 0.95, or a known merger or split; unresolved when nothing meets the bar; or a 503 to retry when Wikidata is temporarily down. No reliable match, no forced answer. Norman will show you how it works underneath.

**Why:** Before the architecture, the audience needs to know what goes in and what comes out, or the boxes on the next slide mean nothing. The slide is laid out as input, matching, output, then the four outcomes, so you can walk it left to right and top to bottom and read any box if you lose your place. The details are checkable in the code: the languages and regions are in src/entity_resolver/models.py, the 0.95 review line is in main.py, and README.md explains why confidence is similarity, not probability — a likely question. The last line repeats the principle from slide 2, which is the “tell them what you told them” the lecture recommends. End with the named hand-off to Norman.


## Slide 4: Architecture

*Norman, about 1.5 minutes*

**Say:** Here’s the system we actually built. Everything runs on one Jetstream2 instance under Docker Compose. From the internet there is one way in: Caddy, our reverse proxy, on ports 80 and 443, with HTTPS. Behind it, one FastAPI process matches names with RapidFuzz against the aliases of 14,127 listed companies. That takes about 1.3 milliseconds, so the matcher runs inside the API — a separate model server would cost more in network time than the model itself. When a name isn’t in our index, like a brand, we ask the Wikidata API, and every call there has a time limit: 5 seconds per call, 15 per lookup, with retries and a circuit breaker. The GLEIF tiebreak for close calls is off by default. Prometheus and Grafana run internally only, and GitHub Actions builds the image that deploy.sh puts on the instance.

**Why:** The rubric says to walk through the architecture “keeping the technical detail at the level your audience needs … without going deep into a rabbit hole.” So the script explains choices — one door, the model inside the API, limits on Wikidata — rather than every component. The 1.3 ms figure is in docs/architecture.md (“Where the model lives”), the time limits are rows 9–13 of docs/time-limits.md, and the full process, execution and state diagrams are in docs/architecture.md. Point there if someone wants more detail.


## Slide 5: Baseline vs. improvements

*Norman, about 1.5 minutes*

**Say:** How do we know the answers are right? We built a labeled set of 176 queries: messy variants, typos, suffixes, other languages, and names that must stay unresolved. Our baseline, exact match, was 79.9% accurate — safe, but it misses every typo. Our first improvement, WRatio, looked better at 95.8%. But look at the light-grey bars: it left only 9.4% of unlisted names unresolved. It matched almost everything to something — “instagram” came back as Norfolk Southern Railway. So we chose plain ratio at 0.90. Wrong answers fell from 4.2% to 0.7%, and every unlisted name stays unresolved. The price is about 5% of true matches, mostly typos, which now come back unresolved instead. Then we gave it to real users — Ken?

**Why:** The rubric asks us to “discuss your baseline, your improvements, and how you measured success,” and the lecture says a chart should answer one question — here, “which scorer makes fewer confident mistakes?” Read the numbers aloud, because the chart has no data labels. The instagram example makes a percentage memorable, and naming the cost shows the trade-off was deliberate. Every number is in the Results table of eval/README.md and section 3 of docs/discussion.md, so the professor can reproduce it.


## Slide 6: 55 issues · all answered · 34 led to a fix

*Ken, about 1.5 minutes*

**Say:** Then we handed the service to our Homework 3 testers — and in one afternoon they found wrong answers that our own evaluation had never tried. They fell into four groups, and all four are the same failure: a confident wrong answer. One, same-name companies: “Tesco PLC” and “Meta” came back as a different company with the same name, at 100%. Two, junk input: an emoji became Bitcoin, the letter “T” became AT&T, and “N/A” became an electrical substation. Three, non-companies: “Georgetown University” — our own school — came back as Georgetown University Press. Four, silent partial spreadsheets: a job showed a green “Done” when most rows had never been looked up. In total our testers filed 55 issues. We answered every one — with a fix, an explanation, or a documented decision not to fix — and 34 led to a fix.

**Why:** The rubric asks us to “share a few findings from your Homework 3 testers and what you did about each.” Each card shows the tester’s input, the wrong answer we gave and why it is bad, so the audience can read along and you can fall back on the cards if you forget; point at each card as you say it rather than reading it word for word. The examples are what the audience will remember, and the Georgetown one usually gets a laugh in the middle of the talk, where the lecture says attention drops. Say “we answered,” not “I answered”: the lecture says success is “we.” The issue numbers are #33, #75/#85, #78 and #76; all 55 responses are in docs/tester-responses.md, tracked in issue #104, and “34 led to a fix” matches section 4 of docs/discussion.md.


## Slide 7: What we changed

*Ken, about 1.5 minutes*

**Say:** Here’s what we changed — one fix for each finding, in the same order. One, same-name companies: ties are now flagged for review. The top-level company wins and the answer says needs_review, so “Tesco PLC” gives Tesco, flagged for the analyst to check. Two, junk input: junk stays unresolved. Placeholders like N/A, symbols and single letters never match, and short names must match exactly. Three, non-companies are skipped: universities, cities and international bodies aren’t companies, so “Georgetown University” now stays unresolved. Four, silent spreadsheets: failed rows are marked retry, never hidden behind “Done”, and a re-run redoes only those rows. Then we made their inputs permanent tests. Across 209 queries through the real /resolve path: 94.8% accurate, 0.6% wrong, and 98.1% of names that shouldn’t match correctly left unresolved. Now, how do we ship this and keep it running? Hongjin.

**Why:** This slide finishes the “what you did about each” part of the rubric and closes the loop with Norman’s baseline slide: the same kind of measurement, now including real users’ inputs. Rows 01–04 match cards 01–04 on the previous slide exactly, so the audience can follow each finding to its fix; the first column repeats the finding, the last shows the tester’s own input now. If you lose your place, read the “What we changed” column aloud and point at the result. The pull request numbers are on the slide for the grader; the 209-query figures are from the “Service path” section of eval/README.md and section 3 of docs/discussion.md.


## Slide 8: Ship and roll back with one command

*Hongjin, about 1 minute*

**Say:** Shipping is scripted end to end. Every push runs CI: lint, type checks, 294 tests, a secret scan, and an image build that is smoke-tested before we trust it. Each commit on main is published to the GitHub Container Registry, and a version tag like v0.2.0 marks the release. On the instance, one command deploys: deploy.sh 0.2.0 pulls the release, records its digest, starts it, checks health, runs a fixed set of known answers and writes a line to a log. Rolling back is the same script with --previous — in our drill it took 22 seconds. And if Walmart ever stops being Walmart, the deploy fails, even when every status code is 200.

**Why:** The rubric’s summary says the team must “ship and roll back with one command,” and asks us to discuss deployment lessons. One command and one number are easier to remember than a pipeline. The 22 seconds comes from the 2026-11-27 drill log in section 3 of docs/runbook.md; the pipeline is .github/workflows/ci.yml and release.yml. The known-answer check is worth the last sentence because it ties shipping back to our principle about wrong answers. 294 is the test count on main today; discussion.pdf still says 290, the count before the last pull request.


## Slide 9: Secure and observable

*Hongjin, about 1.5 minutes*

**Say:** The service is public — anyone can resolve a name — but only we can run it. It’s HTTPS only, and from outside only ports 80 and 443 answer. Routes that aren’t for everyone check who is calling: the batch endpoint and /metrics answer 401 without our API key, and each user can see only their own uploads. Expensive routes have rate limits that answer 429 with a Retry-After. And we can see what’s happening: every log line and every error carries a request id, so a user’s report can be matched to our logs, and we never log what the user typed. Prometheus and Grafana show requests, errors and latency. Our objective: at least 95% of POST /resolve requests finish in under one second over a rolling 30 days.

**Why:** The rubric expects HTTPS, protected routes, rate limits, request-id logging, metrics in Grafana, and one service level objective. Four short tiles let the grader tick them off without us reading a checklist; the detail lives in the spoken words. Sources: docs/security.md for the protections and docs/slo.md for the objective. If asked about Kubernetes: two copies would break in-memory state — uploads, rate limits, cache, circuit breaker — and we’d move it to Redis and shared storage (docs/scaling.md). If asked about prompt injection: there is no language model, so untrusted uploads cannot make it send data out.


## Slide 10: A real failure

*Hongjin, about 1.5 minutes*

**Say:** Here’s something that actually broke. Our old instance’s disk hit 95%, so we did a real fresh install on a new one, following our runbook. Restoring the company index failed with “Permission denied.” The cause was one missing line: a brand-new Docker volume takes its owner from the image, and our Dockerfile never created the index folder, so the volume belonged to root and our non-root app couldn’t write to it. Our whole test suite never touched that path. We fixed it the same day, and CI now checks it. Users saw nothing, because the old instance kept serving until the new one passed every check — and since our backup lived off the instance, this doubled as our restore drill. Yuhua will close.

**Why:** The rubric asks for a postmortem of “something that actually broke”: what users saw, how we found out, why it happened, what went well and what we changed. This script follows that order, from docs/postmortem-fresh-install.md; the fix is PR #126. The slide has only one line on purpose, so the story is told, not read. Telling a real failure calmly is more convincing than claiming nothing went wrong, and it sets up the next slide’s lesson about rehearsing procedures.


## Slide 11: Lessons

*Yuhua, about 1 minute*

**Say:** If we boil the semester down, here is what we’d tell the next team. One: say “I don’t know.” Every accuracy decision traded a little recall for fewer confident errors. Two: test what users type — our own set said 0.7% wrong, and our testers found dozens of mistakes in an afternoon. Three: rehearse the procedures, not just the tests — a real install, restore, rollback and reboot found what our tests did not. Four: know your dependency — when we ran four deploys in a minute, Wikidata throttled us, so now we space deploys out. So: one company, one answer — or an honest “not sure.” Ken will show it to you live.

**Why:** The rubric’s last point asks for a story about decisions “from selecting a problem … to the lessons learned along the way.” Each lesson points back to an earlier slide — the scorer, the testers, the postmortem, the deploys — which is the “tell them what you told them” the lecture recommends. Yuhua opened the talk and now closes it, which makes it feel like one story, and the lecture says to memorize the last line. The lessons are section 5 of docs/discussion.md.


## Slide 12: Live demo + Q&A

*Ken, about 2 minutes, then everyone for Q&A*

**Say:** Let’s see it live. This is our page, served over HTTPS by the same app. First, a messy name: Wal-Mart Stores Inc. — Walmart, Q483551, straight from our local index. Second, a Chinese name, 丰田汽车 — one English answer, Toyota. Third, 腾讯 — Tencent; the Wikidata id is the same whatever the language, and that id is what an analyst joins on. Fourth, YouTube: it isn’t a listed company, so the service asks Wikidata live and returns its parent, Google — flagged for review, because more than one entity shares the name. That’s one company, one answer, whatever language the name is written in. Thank you — we’d be happy to take your questions.

**Why:** The rubric requires the app to be running on the final lecture day “so that you can deliver a live demo,” and says the professor should be able to reproduce what we show; Walmart and YouTube are the README’s demo examples. All four inputs were confirmed on release v0.2.0 on 1 December (deployment report, Figures 10–13): Toyota is Q53268 and Tencent Q860580. The right-hand box on the slide is your checklist: open the page before class, and if the network fails show the README’s recorded curl answer. Open the page before the talk; if the network fails, show the recorded curl answer in the README. In Q&A, whoever presented a topic answers it, and the lecture is clear that “I don’t know” is fine and equivocating is not.
