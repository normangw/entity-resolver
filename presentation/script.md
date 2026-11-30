# Final presentation script

Group 4. Twelve slides, about 14 minutes plus Q&A. Each slide has two paragraphs: **Say** is what the speaker tells the audience; **Why** explains the reasoning, so the speaker can answer questions and adapt instead of reading.

## Who does what

| Who | Slides | Speaking time | Also responsible for |
|---|---|---|---|
| Yuhua Pang | 1–3 (title, problem, what it does) and 11 (lessons) | about 4 min | Opening and closing lines memorized; keeps time |
| Norman Wang | 4–5 (architecture, baseline vs. improvements) | about 3 min | Instance up and the index loaded on the day; answers architecture and accuracy questions |
| Ken Qin | 6–7 (what testers found, what we changed) and 12 (live demo) | about 3 min + 2 min demo | Demo browser open on “model ready”; backup curl answer ready; runs the Q&A handoffs |
| Hongjin Zeng | 8–10 (ship and roll back, secure and observable, a real failure) | about 4 min | Grafana tunnel open in case someone asks to see the dashboard |

Before the day: one full dry run together in the room, slow pace, hard parts first (slides 4–5 and 9).



## Slide 1: Entity Resolver: one company, one answer

*(Yuhua, about 30 seconds)*

**Say:** Raise your hand if you’ve ever tried to join two datasets on a company name. Wal-Mart Stores Inc., Walmart, 沃尔玛 and WMT are the same company, but to a computer they are four different strings. We’re Group 4 — Yuhua, Ken, Norman and Hongjin — and we built Entity Resolver: one company, one answer. It’s running right now on our Jetstream2 instance at the address on the screen, over HTTPS. We’ll show you the problem, how the system works, what our testers broke, how we ship and run it, and then you’ll see it live.

**Why:** The lecture says to start strong with a question and a concrete example rather than an outline, and to memorize the first sentence so nerves don’t get in the way. The four spellings on the slide make the problem obvious in five seconds, before any technical words. The last sentence is a short “tell them what you’ll tell them”, which helps the audience follow a four-speaker talk, and saying the live address up front shows the grader that the app is running on the instance, which the rubric requires on presentation day.


## Slide 2: A join on raw company names splits one supplier into many.

*(Yuhua, about 1 minute)*

**Say:** Our user is an analyst who joins vendor, contract or news data. The same company shows up written many ways. If you join on the raw text, one supplier silently becomes many rows. If you use a loose fuzzy match, the opposite happens: different companies silently merge into one. So here is the principle behind almost every decision we made: a confident wrong match is the worst outcome. A wrong company at 100% looks verified, nobody checks it, and it goes straight into the join. A blank gets noticed and fixed. Keep that in mind — you’ll hear it again.

**Why:** The rubric’s first presentation point is “Start with your user and their problem.” Naming a real person with a real task makes the audience care before we show any architecture. Stating the principle early gives the whole talk one thread, and the lecture notes that audiences remember stories and the beginning of a talk best. Every later trade-off — the scorer choice, the tester fixes, the 503s — then sounds like a consistent decision rather than a list of features.


## Slide 3: A name or a spreadsheet in; a stable company record out.

*(Yuhua, about 1 minute)*

**Say:** Here’s what the service does. You give it one messy name, or upload a spreadsheet and pick the column, and for each company you get back one record: the English canonical name, the Wikidata id to join on, the parent and the headquarters. Wal-Mart Stores Inc. becomes Walmart, Q483551, Bentonville. And every answer says how sure it is: resolved, needs_review when there’s a tie or a close call, unresolved when it honestly doesn’t know, and a 503 — or a “retry” row in a spreadsheet — when Wikidata is down, instead of a guess. Norman will show you how it works underneath.

**Why:** Before the architecture, the audience needs to know what goes in and what comes out; otherwise the boxes on the next slide mean nothing. The four answer types turn our principle into something concrete the user sees. The README’s demo section shows the same Walmart record, so the grader can check the claim against the repository. The last line is a clean hand-off: the lecture warns that if a team’s first time presenting together is showtime, it has already lost, and named hand-offs make transitions feel rehearsed.


## Slide 4: Only one door is open: Caddy, on ports 80 and 443.

*(Norman, about 1.5 minutes)*

**Say:** Here’s the system we actually built. Everything runs on one Jetstream2 instance under Docker Compose. From the internet there is one way in: Caddy, our reverse proxy, on ports 80 and 443. It handles HTTPS, caps request sizes and hides /metrics. Behind it, one FastAPI process matches names with RapidFuzz against the aliases of 14,127 listed companies. That takes about 1.3 milliseconds, so the matcher runs inside the API — a separate model server would cost more in network time than the model itself. When a name isn’t in our index, like YouTube, we ask the Wikidata API, and every call there has a time limit we chose: 5 seconds per call and 15 seconds per lookup, with retries and a circuit breaker. An optional GLEIF tiebreak is off by default. Prometheus and Grafana run internally, and GitHub Actions builds the image that deploy.sh puts on the instance.

**Why:** The rubric asks us to walk through the architecture diagram “keeping the technical detail at the level your audience needs: enough to understand your choices without going deep into a rabbit hole.” So the slide has one diagram, and the script explains choices — why one door, why the model lives in the API, why Wikidata calls have limits — rather than listing every component. The 1.3 ms figure is from docs/discussion.md and the time limits from docs/time-limits.md; if someone asks for more, point them to docs/architecture.md instead of going deeper on stage.


## Slide 5: We gave up about 5% recall, mostly typos, for far fewer confident errors.

*(Norman, about 1.5 minutes)*

**Say:** How do we know the answers are right? We built a labeled set of 176 queries: messy variants, typos, suffixes, other languages, and names that must stay unresolved. Our baseline, exact match, was 79.9% accurate — safe, but it misses every typo. Our first improvement, WRatio, looked better at 95.8%. But look at the right-hand group: it left only 9.4% of unlisted names unresolved. It matched almost everything to something — “instagram” came back as Norfolk Southern Railway. So we chose plain ratio at 0.90. Wrong answers fell from 4.2% to 0.7%, and every unlisted name stays unresolved. The price is about 5% of true matches, mostly typos, which now come back unresolved instead of matched. Then we gave it to real users — Ken?

**Why:** The rubric asks us to “discuss your baseline, your improvements, and how you measured success.” This slide does all three, and the lecture says a chart should answer a single question — here, “which scorer makes fewer confident mistakes?” The instagram example makes a percentage memorable. Saying the cost out loud (about 5% recall) shows critical thinking: the grader wants to see that we chose a trade-off on purpose. Every number is in eval/README.md, so the professor can reproduce it.


## Slide 6: Testers found, in an afternoon, wrong answers our evaluation never tried.

*(Ken, about 1.5 minutes)*

**Say:** Then our Homework 3 testers used it — and in one afternoon they found wrong answers our evaluation had never tried, because it never used the inputs real people type. Four kinds stood out, all the same failure: confident wrong answers. Same-name companies: “Tesco PLC” and “Meta” returned a different company with the same name at 100%. Junk input: an emoji became Bitcoin, the letter T became AT&T, and N/A became an electrical substation. Non-companies: “Georgetown University” came back as Georgetown University Press. And silent failures: a spreadsheet showed a green “Done” when most rows were never looked up. In total our testers filed 55 issues; every one has a response, and 34 led to a fix, fully or in part.

**Why:** The rubric asks us to “share a few findings from your Homework 3 testers and what you did about each.” Choosing four findings, not all 55, follows the lecture’s advice not to overload slides; the full list is in docs/tester-responses.md. The Georgetown example usually gets a laugh, which keeps attention in the middle of the talk, where the lecture says memory is weakest. Admitting our own evaluation missed these shows honesty, and saying “34 led to a fix, fully or in part” matches the wording in our discussion.pdf exactly.


## Slide 7: We fixed the confident wrong answers, then made them permanent tests.

*(Ken, about 1.5 minutes)*

**Say:** Here’s what we changed. Junk stays unresolved: placeholders, symbols and single letters never match, and short names must match exactly. When companies share a name, the top-level company wins and the answer is flagged needs_review. In spreadsheets, rows we couldn’t look up are marked “retry”, and a re-run redoes only those rows. But the bigger fix was to our tests: we added the testers’ inputs to our evaluation as permanent categories, and we now score the real /resolve path with every guard switched on. Across 209 queries, that’s 94.8% accurate, 0.6% wrong, and 98.1% of the names that shouldn’t match correctly left unresolved. Now, how do we ship this and keep it running? Hongjin.

**Why:** This slide completes the “what you did about each” part of the rubric and closes the loop with the baseline slide: the same kind of measurement, now including real user inputs. The big numbers are the evidence that the fixes worked, and the lecture prefers a few large figures over a dense table. The 209-query results are from eval/README.md and the discussion. Use “we” throughout — the lecture says success is “we”, never “I”.


## Slide 8: We ship — and roll back — with one command.

*(Hongjin, about 1 minute)*

**Say:** Shipping is scripted end to end. Every push and pull request runs CI: lint, type checks, 294 tests, a secret scan, and an image build that’s smoke-tested before we trust it. Each commit on main is published to the GitHub Container Registry, and a version tag like v0.2.0 marks the release. On the instance, one command deploys: deploy.sh 0.2.0 pulls the release, records its digest, starts it, checks health, runs a fixed set of known answers and writes a line to a log. Rolling back is the same script with --previous; in our drill it took 22 seconds. The known-answer check is the key part: if Walmart ever stops being Walmart, the deploy fails — even when every status code is 200.

**Why:** The rubric’s summary says the team must be able to “ship and roll back with one command,” and asks us to discuss deployment lessons. One command and one number — 22 seconds, from the drill recorded in docs/runbook.md — are easier to remember than a pipeline diagram. The known-answer check is worth stressing because it connects deployment back to our principle about wrong answers. 294 is the current test count on main; if anyone asks, the older 290 in discussion.pdf was the count before the last pull request.


## Slide 9: Strangers can use it, only we can run it, and we can see it working.

*(Hongjin, about 1.5 minutes)*

**Say:** The service is public — anyone can resolve a name — but only we can run it. It’s HTTPS only, and from outside only ports 80 and 443 answer. Routes that aren’t for everyone check who is calling: batch and /metrics answer 401 without our key, and each user sees only their own uploads. Expensive routes are rate-limited with a 429 and a Retry-After, and uploads have size and row limits. To see what’s happening, every log line and every error carries a request id, so a user’s report can be matched to our logs, and we never log the user’s text. Prometheus and Grafana show requests, errors and latency. Our objective: at least 95% of POST /resolve requests finish under one second over 30 days — shown next to the error rate, because a fast error would otherwise look like a success.

**Why:** The rubric expects HTTPS, protected routes, rate limits, structured logs with a request id, metrics with Grafana, and one service level objective. Four short tiles cover all of them in one slide, so the grader can tick them off without us reading a checklist aloud. The SLO sentence shows we thought about what “good” means, not just that dashboards exist. If asked about Kubernetes: two copies would break in-memory state — uploads, rate limits, cache, circuit breaker — and we’d move it to Redis and shared storage (docs/scaling.md). The application uses no language model, so untrusted uploads can’t make it send data out.


## Slide 10: Running the runbook found a bug our whole test suite had missed.

*(Hongjin, about 1.5 minutes)*

**Say:** Here’s something that actually broke. Our old instance’s disk hit 95%, so we did a real fresh install on a new one, following our runbook. Restoring the company index failed with “Permission denied.” The cause was one missing line: a brand-new Docker volume takes its owner from the image, and our Dockerfile never created the index folder, so the volume belonged to root and our non-root app couldn’t write to it. None of our tests touched that path. We fixed it the same day in pull request 126, and CI now checks it. What went well: users saw nothing, because the old instance kept serving until the new one passed every check; the app refused to start on the small seed index instead of serving bad answers; and our backup lived off the instance, so this doubled as our restore drill. Yuhua will close.

**Why:** The rubric asks for a postmortem of “something that actually broke” — what users saw, how we found out, why it happened, what went well and what we changed. This script follows that order, taken from docs/postmortem-fresh-install.md. A real failure told calmly is more convincing than claiming nothing went wrong, and the lecture says it is fine to admit mistakes. It also proves the point of the next slide: rehearsing the procedures finds bugs that tests miss.


## Slide 11: Four things we’d tell the next team.

*(Yuhua, about 1 minute)*

**Say:** If we boil the semester down, here’s what we’d tell the next team. One: say “I don’t know.” Every accuracy decision traded a little recall for fewer confident errors. Two: test what users type — our own set said 0.7% wrong, and our testers found dozens of mistakes in an afternoon. Three: rehearse the procedures, not just the tests — a real install, restore, rollback and reboot found what our tests did not. Four: know your dependency — when we ran four deploys in a minute, Wikidata throttled us, so we space deploys out and read a warning before calling it a bug. So: one company, one answer — or an honest “not sure.” Ken will show it to you live.

**Why:** The rubric’s last point asks for a story about decision-making “from selecting a problem … to the lessons learned along the way.” Each lesson points back to an earlier slide (scorer, testers, postmortem, deploys), so this is the “tell them what you told them” the lecture recommends. Yuhua opened the talk and now closes it, which makes the talk feel like one story, and the lecture says to memorize the last line. The final sentence repeats the title so the audience leaves with one idea.


## Slide 12: Try it with us.

*(Ken drives the demo, about 2 minutes, then everyone takes questions)*

**Say:** This is our page, served over HTTPS; the badge says “model ready”. First, Wal-Mart Stores Inc. — Walmart, Q483551. Second, 上海航空 in Chinese — we still get one English name, Shanghai Airlines. Third, YouTube: it isn’t in our index, so the service asks Wikidata live and returns its parent, Google. Fourth, the real workflow: upload a spreadsheet, pick the column, watch the progress bar, and download it with the answers added. Thank you — we’d be happy to take your questions.

**Why:** The rubric requires the app to be running on the instance on the final lecture day “so that you can deliver a live demo,” and the professor must be able to reproduce what we show — these four inputs are the same ones in the README. Ending with the demo means the audience’s last memory is the working product. Open the page before the talk; if the network fails, show the recorded curl answer from the README instead of improvising. In Q&A, whoever presented a topic answers it, and the lecture is clear: “I don’t know” is fine, equivocating is not. Likely questions: why not an LLM (fuzzy matching is fast and explainable, and the hard part was saying no), why Wikidata (free, multilingual, has parents), and what about missed typos (they come back unresolved on purpose).
