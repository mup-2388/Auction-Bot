# AuctionBot · Matchday

A fresh, Discord-connected football auction prototype for one community: the auction and match centre run on the website; Discord provides registration, team draw, lookup and competition commands. It uses the prior [football-auction-bot](https://github.com/mup-2388/football-auction-bot) as a reference and does not connect to or migrate its database.

> **Status: functional first implementation, not yet ready for a real event.** It has not been tested against a real Discord application, a hosted PostgreSQL instance, Indian networks, real phones or a full event. The experimental match engine adapts open-source Better Ball and is not FL26. See [Known gaps](#known-gaps-and-event-readiness) before relying on it.

## Included

- One event, up to 32 Discord-registered managers, one club per manager from the old 32-club draw; slash-command or reaction registration and draw-next/draw-all.
- A website auction: 25M opening, 20 seconds reset after each accepted bid, +1/+5/+10M or at 80M +5/+10/+20M, whole-million custom totals, server-side balance and two-goalkeeper slot reserves. The 80M threshold and whole-million rule were proposed defaults. Amounts are stored in **millions**; 1,000M = 1 billion.
- Atomic sale, replay-safe bid request IDs, server-authoritative deadlines, serialized updates, pause/resume including multi-day breaks, unsold/re-auction, queue, sale undo, and preview/confirm/undo for low-OVR force-fill. After a lot closes, queued players start first; when the queue is empty, the server selects the next eligible unoffered player from the catalog after a 3-second transition. Sold and unsold players are not repeated automatically; an organizer can explicitly re-auction an unsold player. The auction stops with a reason when nobody can legally buy an eligible player or the pool is exhausted. A full squad alone does not stop other managers from bidding. Existing idle events need an organizer to press RESUME once to start auto-advance. The organizer can pause either a live lot or the transition between queued lots. Force-fill currently uses available players rated 70 or below at 25M, and only works between lots. This policy is a provisional default.
- Discord login, server-side organizer ID allowlist, current guild membership check (cached up to five minutes), anonymous read-only viewing, server-side sessions/CSRF checks and a shared-secret bot bridge.
- Mobile-friendly web screens for auction, player search/details, squad and fixed formation/tactics selections, teams, fixtures, standings and match centre. New matches use a server-authoritative 2D spatial simulation; the pitch interpolates buffered world snapshots. Older in-progress matches continue with their original engine and renderer. The squad editor uses fixed formation slots on a pitch: tap a player, then another slot or bench player to swap (desktop drag-and-drop also works). The goalkeeper slot must contain a goalkeeper.
- League, double league, knockout, groups → knockout and league → playoffs. Matches run sequentially. Knockout currently requires a power-of-two team count; groups currently support 4, 8, 16 or 32 teams. Standings tiebreakers are points, goal difference, goals scored, then club name. Penalty shootouts use a simple random winner, not kick-by-kick simulation.
- Incremental seeded matches (around 3–4 minutes at 1× in a small local sample, including staged stoppages; longer matches are possible), team attributes, position fit, selected tactics, shots/saves/goals, simple possession/restarts, and up to 3 manager-requested substitutions at stoppages. The matchday XI/bench editor also supports starter position swaps without using a substitution; both types of change apply at the next stoppage, with formation and tactics locked. Substituted-off players cannot return. Organizers can pause/resume/change speed; no match-skip button. Completed event logs and scores are stored for match reports. Fatigue and chemistry are off.
- Bot commands `/register_manager`, `/signup_reactions`, `/draw`, `/balance`, `/squad`, `/player`, `/fixtures`, `/table`, `/auction_pause`, `/auction_resume`, `/watch`, `/trade`, `/trades`, `/accepttrade`, `/rejecttrade`. Trading is disabled by default; an organizer can enable it on the website. Bot squad, fixture and table graphics use mplsoccer/Matplotlib or Pillow.

## Local setup

Requires Python 3.11+. SQLite is used **only for local development**. Commands below run from the repository root.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# Edit .env, at minimum set SESSION_SECRET and COOKIE_SECURE=false for local HTTP.
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

The website starts without Discord configured, but login and manager actions require a Discord application. For the **main local demo**, use the same `preview.db` as the previous four-team setup. Stop the old server first. The `--reset` option replaces a recognized old or current demo with 32 fictional managers, full 16-player squads, and 496 fixtures:

```sh
# Run from the repository root after stopping the old local server.
DEMO_MODE=true DATABASE_URL=sqlite:///./preview.db python -m scripts.seed_demo --reset
DEMO_MODE=true COOKIE_SECURE=false ADMIN_IDS=1 DATABASE_URL=sqlite:///./preview.db \
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Open `http://localhost:8000`, hard-refresh, and use **Demo Login → Fixtures → Play**. The manager switcher can change between demo managers; Demo 1 has organizer controls. The demo is a local test, not Discord authentication. If the old demo used a different SQLite file, specify the *same* path in both `DATABASE_URL` settings above.

**Reset deletes that demo's event data.** The script refuses existing databases without the recognizable old/new demo marker and fictional manager identities, refuses non-SQLite databases and production mode, and requires `--reset` before replacing an existing demo. If recognition fails, do not point it at real event data; create a new local file instead. Never enable demo mode on a public or production server. Assignments and prices are synthetic; a full squad cannot bid in the auction.

To create a separate demo without replacing anything, use `DEMO_MODE=true python -m scripts.seed_full_demo --db ./demo-32.db` and start the server using `DATABASE_URL=sqlite:///./demo-32.db`. That command refuses to overwrite any existing file.

To explore all tactical options, create a **new, isolated** varied demo (the command refuses to overwrite an existing file):

```bash
DEMO_MODE=true python -m scripts.seed_tactical_demo --db ./tactics-demo.db
DEMO_MODE=true COOKIE_SECURE=false ADMIN_IDS=1 DATABASE_URL=sqlite:///./tactics-demo.db \
  uvicorn app.main:app --host 0.0.0.0 --port 8000
```

It has 32 distinct fictional tactic presets covering every available choice and slider value, and all 14 supported formations (there are not 32 distinct formations, so they repeat). From **Squads**, open a club to see its demo-only tactics and formation; use Demo Login as manager 1 to start a fixture. The profiles are illustrative, not real club tactics. Active participants' tactics remain hidden. Existing real or demo databases are not changed by the seed command.


## If the layout looks broken after updating

A browser or proxy can sometimes combine an older CSS/JavaScript file with newer HTML. Restart the web server after pulling changes and hard-refresh the page (Ctrl+Shift+R on Windows/Linux, or Cmd+Shift+R on macOS). The site now serves fingerprinted asset URLs and prevents HTML from being cached to reduce this problem. A hard refresh or server restart does **not** reset your event or require changing `.env`. Resetting the demo is separate and deletes its demo data.

## Discord configuration

1. Create a Discord application and bot. Add the bot to the event guild with the required application-command and messaging permissions. Enable the privileged **Server Members Intent** for reaction registration and membership features in the Discord developer portal.
2. Add the exact website callback URL to the application's OAuth2 redirect list. Set `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`, `DISCORD_GUILD_ID`, `DISCORD_TOKEN`, and comma-separated `ADMIN_IDS` in the website's private environment. The token is needed for current membership verification; roles do not grant organizer access. Never commit tokens or share them in chat.
3. Set independent random `SESSION_SECRET` and `INTERNAL_SECRET` values (at least 32 characters each). Use HTTPS and `COOKIE_SECURE=true` outside local development. Production startup requires these values and durable PostgreSQL.
4. Run the bot separately with `pip install -r requirements-bot.txt`, then `python bot.py`. Set the same `DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `ADMIN_IDS` and `INTERNAL_SECRET`, plus `API_BASE_URL` pointing to the **public HTTPS URL of the backend**, not localhost if deployed separately. Optionally set `DISCORD_ANNOUNCEMENT_CHANNEL_ID`. The bridge secret is server-side only.
5. Use `/register_manager` or `/signup_reactions`, then `/draw`. Managers log in on the website, nominate through organizer controls, bid, and save an XI before matches. Player IDs for trades/watchlists are shown on the player detail page and `/player`.

The bot's announcement polling is **best effort**; it does not yet have a durable delivery outbox, so events missed while it is offline may not be announced. Website state does not rely on a successful Discord announcement.

## Deployment and backups

- Run **one web worker / one application instance**, for example the included Procfile. WebSocket broadcasts are process-local; multiple workers are not supported. PostgreSQL row locks serialize writes, but do not make broadcasts cross-process.
- Set `ENVIRONMENT=production`, a durable PostgreSQL `DATABASE_URL`, all Discord values, HTTPS cookies and strong secrets. Production refuses SQLite, demo mode and missing/weak session configuration. Voroa Mumbai is a candidate, **not a verified deployment**. Confirm its current free capacity and terms. Its free website and database share 750 running hours/month, so running both continuously can exhaust the quota halfway through a month. Render free can also sleep. Review [hosting research](planning/Hosting-and-Data.md); no always-on promise or paid service is assumed.
- The entire event is currently stored as a versioned JSON snapshot in one database row. Back up and restore the database externally, practice restoration before an event, and check disk/bandwidth quotas. Local SQLite files on a free host are not durable. A planned pause preserves the clock; storage recovery pauses if the process observes a storage interruption, but process death during a database outage has not been fully validated.
- Use one fresh database for the event. Do not expose the internal secret or use a development database for a live event. Request, membership, backup, rollback and hosting policies should be reviewed before public use.

## Tests

```sh
python -m pytest -q
node --check static/app.js
```

The tests cover queued auto-advance and pauses, face-proxy allowlisting/fallback, auction reserve/idempotency/pause/undo, simultaneous same-price bids, goalkeeper slots, 32-team fixture counts, visual match lineup swaps, substitutions and repeatability, the non-destructive 32-team demo, player filters, force-fill undo, CSRF/authorization basics, spatial persistence, defensive positioning, goal coordinates and shot accuracy, aerial contacts, set-piece positioning, motion, staged restarts and kickoff variants, goal/halftime transitions, substitutions, penalties and score/stat consistency. A **local-only**, demo-data-mutating WebSocket/bid smoke test is available with `python -m scripts.load_test` after starting the demo on `127.0.0.1:8000`. One run in the development sandbox connected 42 local sockets and sent 32 concurrent bids with 0 HTTP server errors; p95 was about 1.0s. This is **not** an India latency, hosted-capacity or endurance test and does not prove event readiness.

## Player data and sources

The catalog and badges are copied from the old reference project at commit `08da030e2c5d1ead406f179181af57648aaa0bc9`; the owner confirmed permission to use those assets. The catalog is a historical FL26 snapshot, **not a verified current-transfer feed**. As in the reference site, player photos are retrieved through an allowlisted server-side SoFIFA image proxy with a bounded memory cache and a silhouette fallback. The server must be able to reach `cdn.sofifa.net`; upstream outages, host restrictions or missing images produce the fallback. No new image source has been added. Club names, ratings and face mappings may be stale or unavailable. Data from new sources has not been imported; check source permissions, freshness and identity matches before adding it. See [research](planning/Hosting-and-Data.md).

## Known gaps and event readiness

This is not the complete planned platform yet. In particular:

- New matches use an **experimental, uncalibrated 2D spatial model**, adapted from [The Better Ball](https://github.com/shanbhag003/the-better-ball) at commit `bb34bf217d9b894f62b5cd269a808fb3179a864c` (MIT; see `app/vendor/betterball/LICENSE` and `NOTICE.md`). The server advances 22 players and the ball at 10 Hz, with formation/press/width/style and a subset of attributes affecting decisions and movement. Passing, interceptions, tackles, basic fouls and restarts use that world; attacking decisions favor forward progression and shots within range; shots use trajectories and proximity to defenders/keepers rather than a preselected result. Defenders close down the carrier, provide cover and mark nearby attackers instead of all swarming or all standing off. Shot aim is sampled at the goal line, with accuracy affected by range, finishing and pressure; the rendered posts match the physical goal width. Offside, fouls and goalkeeper behavior are simplified. Heuristic yellow cards, second-yellow dismissals and direct red cards remove outfield players for the rest of the match; a sent-off player cannot be replaced. Suspensions across matches, goalkeeper dismissals and abandonment below seven players are not implemented. There are no injuries; dribbling and aerial movement are approximations. New-match halftime and goal restarts teleport directly to kickoff positions; older live matches retain their own behavior. This is not a complete football physics model, a real-football calibration, or FL26. Older live matches keep their original engine.
- Match time is intentionally compressed: in new `spatial-8` matches, 90 displayed minutes represent 7.2 model minutes, with physical play running at three model seconds per real second at 1×. The clock stops for goal, halftime and staged restart presentations, which add variable time. In a small six-seed varied-team demo the mean was about 3m 44s (range 3m 22s–4m 13s); real network/server delays can add more. Kickoffs protect the possessing team for two completed passes, until a turnover, or for at most 36 model seconds to avoid a stall. Throws, corners and goal kicks show the ball outside before resetting; the designated taker approaches the ball. For corners, goal kicks, wide free kicks and throw-ins, both sides move to context-specific support and marking positions before the restart; central attacking free kicks can form a wall. Crosses can be met by a defender or headed at goal through physical contact, not a preselected outcome. Kickoffs vary between short, wide, goalkeeper and occasional through-ball build-ups. A finite setup timeout avoids stalled restarts, so not every player is guaranteed to reach a target. Goals wait for the buffered action before the card, followed by an immediate kickoff reset. At full time the pitch remains visible behind the result card, then the viewer returns to Fixtures. Existing spatial-1/2/3/4/5/6/7 matches retain their respective behavior and pacing. Thus match volumes may be much lower than real football. The renderer buffers roughly one update interval and interpolates a handful of snapshots, so action can lag the scoreboard and paths between samples are approximate. Live updates no longer rebuild the pitch canvas on every message; network, device, server and snapshot-buffer delays can still cause stutter. Possession is time on the ball; xG is an unvalidated position-based estimate that can substantially understate the current model’s conversion rate, and xA attributes shot xG to a completed teammate pass within 12 model seconds unless a logged turnover or restart intervenes. These are game estimates, not real match statistics. Fatigue, chemistry, audio and kick-by-kick shootouts are not implemented. Speeding up reduces the time to submit a substitution. A foul in the area can award a penalty, but penalties, corners and cards are not forced to occur in every match. Full-match recordings, broader statistical validation, full law coverage and deployment performance remain to be checked. See [simulation research](planning/Football-Simulation-Research.md).
- Live Discord/OAuth, hosted Postgres, network partitions, provider quotas, backup restoration, full-season workflows, real-device accessibility and production security need verification. The local concurrency smoke test is not a 32-manager production load test.
- Notifications/watchlist alerts are not durable and watchlist notifications are not yet delivered. Trading is a basic player swap, not the old project's full trade suite. Fixture/bracket/player-card bot functionality and event administration are not yet at legacy parity; no advanced matchday statistics or media library is provided.
- The complete legacy FL26 tactics panel is available before a match (two attacking and two defensive advanced slots). Existing three-control squads are mapped to the closest new settings; values cannot be changed during that team's live match. Sliders use the legacy 1–10 values; defensive line is displayed as 10–100. The spatial engine uses deliberately simplified positioning and pass preferences for each option, not FL26/PES code. Advanced player roles are assigned automatically, duplicate instructions do not stack, combinations can offset each other, and an instruction may have no effect without a relevant position/situation. There is no individual player instruction selector, fatigue, or full recreation of PES behaviour. See the [tactical model notes](planning/Football-Simulation-Research.md#tactics-goal-kicks-offside-and-time-spatial-7).
- New matches show added time as 45+1 / 90+1 and announce a minimum. A heuristic allowance reflects goals, cards, substitutions and unusually long set-piece setups, with a one-minute model minimum; it is not a stopwatch or complete IFAB implementation. At the minimum a current attack in the opposition half, and an already awarded free kick or corner, can continue until the attack breaks down; a penalty is allowed to resolve. Long attacks can extend the match. High lines may periodically step forward; kick-time offside positions are judged on a subsequent touch. Direct goal kicks, corners and throw-ins are exempt. The model does not cover every offside interference, deflection or goal-kick encroachment scenario.
- Multi-stage formats have the constraints above, no arbitrary byes/extra-time configuration, and playoff/group progression currently requires an organizer to advance after all scheduled fixtures finish. Historical tactics and lineups are not fully isolated from every possible administrative change.
- The UI is vanilla JavaScript/CSS and Canvas 2D. The requested shadcn/ui and Three.js libraries are not integrated; Three.js is not required for this 2D renderer. The requested design guidance is included under `.agents/skills/`, and mplsoccer is used by the bot; this is not a claim that every requested skill workflow or real-device visual audit has been completed.

Do not hold a real event until these gaps have been addressed and rehearsed. The more comprehensive product intent remains in [Project.md](Project.md).
