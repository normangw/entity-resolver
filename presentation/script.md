# Final presentation script

Speaker assignments are suggestions; reassign as the team prefers. Target: ~13–15 minutes at a relaxed pace.


## Slide 1 — Ten spellings, one company.

[Suggested speaker: Yuhua — opening. Memorize these first two sentences.]
Raise your hand if you’ve ever tried to join two datasets on a company name. Here’s why that hurts: Wal-Mart Stores Inc., Walmart, 沃尔玛 and WMT are the same company, but to a computer they are four different strings.
We’re Group 4 — Yuhua, Ken, Norman and Hongjin — and we built Entity Resolver: a service that takes a messy company name, or a whole spreadsheet column of them, and returns one stable answer per company.
It is running right now on our Jetstream2 instance at the address on the screen, over HTTPS, release v0.2.0. In the next few minutes we’ll show you who it’s for, how it works, how we measured it, what our testers broke, and what we learned running it for real.
(Pause, then advance.)


## Slide 2 — A join on raw company names silently splits one supplier into many.

[Yuhua]
Our user is an analyst who joins vendor, contract or news data. The same company shows up written ten different ways — with and without “Inc.”, in capitals, in Chinese.
If you join on the raw text, one supplier silently becomes many rows. If you join with a loose fuzzy match, the opposite happens: different companies silently merge into one.
What the analyst actually needs is on the right: one stable answer — the English canonical name, the Wikidata id they can join on, the parent company and the headquarters. And they need it for a single name, or for a whole column of a spreadsheet at once.
Under the hood we match against a local index of about 14,000 listed companies with multilingual aliases, built from Wikidata, and we ask Wikidata live for brands and subsidiaries the index doesn’t know.


## Slide 3 — A confident wrong answer is worse than “I don’t know.”

[Yuhua]
If you remember one sentence from our talk, make it this one: for our user, a confident wrong answer is worse than “I don’t know.”
Think about it from the analyst’s side. If we return the wrong company with 100% confidence, it looks verified, nobody checks it, and it goes straight into their join. A blank, on the other hand, gets noticed and fixed.
So the service is designed to always say how sure it is. It either resolves the name; resolves it but flags it as needs_review — for example when two companies share a name; says unresolved when it really doesn’t know; or, when Wikidata is down, returns a 503 with a Retry-After header instead of guessing.
This one principle drove almost every trade-off you’ll see in the rest of the talk.


## Slide 4 — Four questions, one story.

[Yuhua]
Here’s where we’re going. We’ll answer four questions.
First: does it work? We’ll show you live, and then walk through the architecture.
Second: how do we know it gives the right answers? We’ll show our baseline, what we changed, and — honestly — what our Homework 3 testers broke.
Third: can we ship it and keep it running? One-command deploys and rollbacks, what happens when Wikidata fails, and a real postmortem from something that broke.
And fourth: what would we tell the next team who builds something like this?
Let’s start with the demo. (Hand over to the demo driver.)


## Slide 5 — Three names and one spreadsheet, live over HTTPS.

[Suggested demo driver: Ken. Switch to the browser; the page should already be open and showing “model ready”.]
Let’s see it live. This is our web page, served by the same FastAPI app, behind HTTPS. The badge in the corner says “model ready” — that’s our readiness check telling us the alias index has loaded.
First, a messy variant: “Wal-Mart Stores Inc.” — it comes back as Walmart, with Wikidata id Q483551, from our local index, confidence 1.0.
Second, a different language: 上海航空, with language set to Chinese. We still get one English canonical name — Shanghai Airlines — so the join key doesn’t change with the language.
Third, a brand that isn’t a listed company: YouTube. It’s not in our index, so the service asks Wikidata live and returns the parent: Google.
Finally, the analyst’s real workflow: upload a spreadsheet, pick the name column, watch the progress bar, and download the file with the answers appended as new columns.
(If the network fails: “Here’s the answer the live instance gave on November 27th” — show the README example.)
Now let’s look at what made that happen. (Hand over to Norman.)


## Slide 6 — Only one door is open: Caddy, on ports 80 and 443.

[Suggested speaker: Norman]
Here’s the system we actually built — not the one we proposed.
Everything runs on one Jetstream2 instance under Docker Compose. From the internet there is exactly one way in: Caddy, our reverse proxy, on ports 80 and 443. Caddy gets the Let’s Encrypt certificate, redirects HTTP to HTTPS, caps request sizes, and hides the /metrics endpoint from the outside.
Behind it is one FastAPI process. Its “model” is RapidFuzz fuzzy matching over an alias index of 14,127 listed companies. Scoring a name takes about 1.3 milliseconds, so we run it as a library inside the API rather than as a separate model server — a network hop would cost more than the model itself. Its port is not published.
State lives in Docker volumes: the alias index, uploads, and certificates. Prometheus and Grafana run on the internal network; Grafana only listens on loopback, so we reach it through an SSH tunnel.
On the right are the outside services: Wikidata, which we call for names the index doesn’t know, and GitHub Actions plus the GitHub Container Registry, which build and store our images.
The full process, execution, state and technical views are in docs/architecture.md.


## Slide 7 — Local matching takes 1.3 ms. Wikidata is the slow, fallible part, so every wait has a limit.

[Norman]
Let’s follow one name through the service.
Step one, we normalize it: accents, case, legal suffixes like “Inc.” or “GmbH”. Junk and placeholders — “N/A”, “TBD”, an emoji — stop right here as unresolved.
Step two, we score it against the local index with RapidFuzz, accepting only a score of 0.90 or more, with an optional region filter and a tie-break when two companies share a name.
Only if nothing local matches do we go to step three: Wikidata. That is the slow, fallible part, because it’s someone else’s service. So every wait there has a time limit we chose and can justify: 5 seconds per call, because a normal call is under 2; a 15-second deadline for the whole lookup including retries with exponential backoff and jitter; and a circuit breaker that, after five failures in a row, fails fast for 30 seconds instead of making every user wait.
All eighteen time limits in the system, and why each has its value, are documented in docs/time-limits.md.
Now — how do we know the answers are right? (Hand over.)


## Slide 8 — We gave up 1.4 points of accuracy to make wrong answers six times rarer.

[Suggested speaker: Ken]
To measure success we built a labeled evaluation set: messy variants, typos, legal suffixes, multilingual aliases, ambiguous names with a region, and private companies and gibberish that must stay unresolved.
Our baseline was exact match on the normalized name: 79.9% accurate, very few wrong answers, but it misses anything with a typo or a variant.
Our first improvement, RapidFuzz’s WRatio scorer, looked like the winner: 95.8% accuracy. But look at the last column. It left only 9.4% of unlisted names unresolved — almost everything matched something. “instagram” resolved to Norfolk Southern Railway. That’s exactly the confident wrong answer we said is the worst outcome.
So we switched to plain ratio at a 0.90 threshold. We gave up 1.4 points of accuracy, and in exchange wrong answers dropped from 4.2% to 0.7% — six times rarer — and every unlisted name now stays unresolved.
The cost we accepted is that about 4.9% of true matches, mostly typos, are missed. But they come back as “unresolved”, which an analyst notices, not as a wrong company, which they don’t.


## Slide 9 — Testers found, in an afternoon, wrong answers our evaluation never tried.

[Ken]
Then we handed the service to real users in Homework 3 — and within an afternoon they found dozens of wrong answers that our 0.7% error rate said shouldn’t exist. Our evaluation was honest; it just never tried the inputs real people type.
Four findings stand out, and they’re all the same failure: confident wrong answers.
Same-name companies: “Tesco PLC” and “Meta” returned a different company with the same name at 100%. Now ties go to the top-level company and are flagged needs_review.
Junk: an emoji resolved to Bitcoin, the letter “T” to AT&T, and when we re-checked our own fix, “N/A” resolved to an electrical substation. Placeholders now stay unresolved, and short names must match exactly.
Non-companies: “Georgetown University” — yes, our own school — resolved to Georgetown University Press. We now skip non-company classes and don’t let a related entity stand in for one.
And a silent failure: a spreadsheet job showed a green “Done” when most rows had never been looked up. Those rows are now marked “retry”, and a re-run only redoes them.
In total our testers filed 55 issues, and every single one has a response — a fix linked to a pull request, an answer, or a documented decision not to fix. I owned that tracking issue, number 104.


## Slide 10 — Their inputs became permanent test categories.

[Ken]
The real lesson from the testers wasn’t any single bug — it was that our test set had blind spots. So we added their inputs to the evaluation as permanent categories: junk placeholders, same-name companies, and non-companies. That way those regressions are measured on every run, forever.
And we started scoring the real service path — sending each query through POST /resolve itself, so every guard we built is included.
Across all 209 queries: 94.8% accurate, only 0.6% wrong, and 98.1% of names that should not match are correctly left unresolved.
The hardest category is non-companies with live Wikidata, because Wikidata has an entry for everything. That went from 1 out of 10 left unresolved to 7 out of 10 after our last round of fixes. It’s not perfect, and we’d rather tell you that than round it up.
Next — getting this onto a server and keeping it there. (Hand over to Norman.)


## Slide 11 — We ship — and roll back — with one command.

[Suggested speaker: Norman]
Shipping is scripted end to end.
Every push and pull request runs CI: a frozen uv install, ruff, mypy, our 290 tests, the gitleaks secret scanner, and an image build that is smoke-tested against fixed answers before we trust it.
Commits on main are published to the GitHub Container Registry under their commit SHA, and pushing a v-tag — like v0.2.0 — marks that image as the release. The version lives in one place, pyproject.toml, and the CHANGELOG says what changed for users.
On the instance, one command deploys: deploy.sh 0.2.0 pulls the release, records its digest, starts it, waits for health, runs a fixed set of known answers, and writes a line to the deploy log. Rolling back is the same script with --previous.
That known-answer check is the important part: if a release starts answering wrongly — say, Walmart stops being Walmart — the deploy fails, even though every status code is still 200.
Every routine task — fresh install, deploy, rollback, backup, restore, reboot — has exact commands and expected output in our runbook. (Hand over to Hongjin.)


## Slide 12 — When something breaks, the service says so.

[Suggested speaker: Hongjin]
A production service is judged by what happens when things break, so we tested that on purpose.
Our riskiest dependency is Wikidata. When it’s down or throttling us, local answers keep working; lookups get a 503 with a Retry-After header instead of hanging; and in a spreadsheet the affected rows are marked “retry”. Retries use exponential backoff with jitter, and the browser has its own time limits, so no page ever looks stuck.
We also rebooted the instance with sudo reboot. Everything came back on its own, and the known-answer check over HTTPS ran with a median of 134 milliseconds and a 95th percentile of 226.
To see all this, we write structured JSON logs with Loguru. Every line from one request shares a request id, which we also return in a response header, so a user’s bug report can be matched to our logs. We never log the user’s text. Prometheus scrapes our /metrics endpoint and Grafana shows request rates, errors, latency, resolution outcomes and Wikidata call time.
Our service level objective: at least 95% of POST /resolve requests finish within one second over 30 days. We plot it next to the error rate, because a fast error would otherwise count as a success.


## Slide 13 — Running the runbook found a bug that 290 tests had missed.

[Suggested speaker: Ken — or whoever ran the drill]
Here’s something that actually broke.
Our old instance’s 20-gigabyte disk hit 95%, so we did a real fresh install on a new instance, following our own runbook. Restoring the alias index failed with “Permission denied”.
The cause was one missing line. When Docker creates a brand-new named volume, it copies ownership from the image. Our Dockerfile created the uploads folder for the non-root app user, but not /data/index. So the new volume was owned by root, and our non-root user couldn’t write to it. It never showed up before because the old volume and every CI run either already existed or never wrote there. Our first workaround — chown as root — also failed, and for a good reason: our compose file drops all Linux capabilities. That was our hardening working.
We fixed it in the image that afternoon, in pull request 126, and CI now tests that the app user can write to a fresh volume.
What went well: users saw nothing, because the old instance kept serving until the new one passed every check. The api refused to start on the tiny seed index instead of quietly serving bad answers. And the index backup already lived off the instance — so this incident doubled as our restore drill.


## Slide 14 — Open to strangers, run only by us.

[Hongjin]
Two quick points on security and scale.
The service is public — any stranger can resolve a name — but only we can run it. Routes that aren’t for everyone check who is calling: the batch endpoint and /metrics need an API key and answer 401 without it, and each user can only see their own upload jobs; anyone else gets a 404. Expensive routes are rate-limited with a 429 and a Retry-After header, and uploads have size, row and type limits, each with its own clear status code. Secrets stay out of the repository, the image and the logs; we run gitleaks over our history; and every dependency, base image and GitHub Action is pinned. We also discussed the prompt-injection risk as a team: our application has no language model, so untrusted text in an upload has no way to make anything send data out.
On scale — we didn’t build Kubernetes, but we asked: what would break with two copies behind one address? Upload jobs live in one process’s memory, so the other copy would answer 404. Rate limits would double, and each copy would have its own cache and circuit breaker. The fix is to move that state out: Redis for the small counters, cache and breaker; a shared store for job state and files; and then the API can run as a Kubernetes Deployment.


## Slide 15 — Three lessons we learned the hard way.

[Suggested speaker: Yuhua — closing section]
If we had to boil the semester down to three lessons, they’d be these.
One: say “I don’t know.” Every accuracy decision we made traded a little recall for fewer confident errors — ratio over WRatio, unresolved over a weak match, needs_review on ties, and a 503 when Wikidata is down instead of a stale or partial answer.
Two: test the inputs users actually type. Our evaluation said 0.7% wrong, and our testers still found dozens of wrong answers in an afternoon. The fix wasn’t just patching bugs; it was adding their inputs to our evaluation so they’re measured forever.
Three: run the procedures, not just the tests. 290 tests and a green CI didn’t catch the volume-ownership bug. Actually doing a fresh install, a restore, a rollback and a reboot did.
(A fourth, if time allows: know your dependency — four deploys in a minute made Wikidata throttle us, so we now space deploys out and read a WARN before calling it a regression.)


## Slide 16 — One stable answer per company — or an honest “not sure.”

[Yuhua — memorize this closing.]
So, to tell you what we told you: our analyst had one company written ten ways. Entity Resolver turns those into one stable answer — the Wikidata id they can join on — and when it isn’t sure, it says so honestly instead of guessing.
It runs live on Jetstream2 over HTTPS, we can ship it and roll it back with one command, and it keeps working, or says clearly what went wrong, when Wikidata doesn’t.
Thank you. We’d be happy to take your questions.
(Q&A tips: if you don’t know, say so — don’t equivocate. Likely questions: Why not an LLM or embeddings? — fuzzy matching takes 1.3 ms, is explainable, and the hard part was saying “no,” not recall. Why Wikidata? — free, multilingual, has parents and HQs. What about typos you miss? — 4.9% come back unresolved by design; a GLEIF tiebreak exists behind a setting.)
