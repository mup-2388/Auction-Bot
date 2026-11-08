# AuctionBot · Matchday

A fresh, Discord-connected football auction prototype for one community: the auction and match centre run on the website; Discord provides registration, team draw, lookup and competition commands. It uses the prior [football-auction-bot](https://github.com/mup-2388/football-auction-bot) as a reference and does not connect to or migrate its database.

> **Status: functional first implementation, not yet ready for a real event.** It has not been tested against a real Discord application, a hosted PostgreSQL instance, Indian networks, real phones or a full event. The experimental match engine adapts open-source Better Ball and is not FL26. See [Known gaps](#known-gaps-and-event-readiness) before relying on it.

## Included

- One event, up to 32 Discord-registered managers, one club per manager from the old 32-club draw; slash-command or reaction registration and draw-next/draw-all.
- A website auction: 25M opening, 20 seconds reset after each accepted bid, +1/+5/+10M or at 80M +5/+10/+20M, whole-million custom totals, server-side balance and two-goalkeeper slot reserves. The 80M threshold and whole-million rule were proposed defaults. Amounts are stored in **millions**; 1,000M = 1 billion.
- Atomic sale, replay-safe bid request IDs, server-authoritative deadlines, serialized updates, pause/resume including multi-day breaks, unsold/re-auction, queue, sale undo, and preview/confirm/undo for low-OVR force-fill. After a lot closes, queued players start first; when the queue is empty, the server selects the next eligible unoffered player from the catalog after a 3-second transition. Sold and unsold players are not repeated automatically; an organizer can explicitly re-auction an unsold player. The auction stops with a reason when nobody can legally buy an eligible player or the pool is exhausted. A full squad alone does not stop other managers from bidding. Existing idle events need an organizer to press RESUME once to start auto-advance. The organizer can pause either a live lot or the transition between queued lots. Force-fill currently uses available players rated 70 or below at 25M, and only works between lots. This policy is a provisional default.
- Discord login, server-side organizer ID allowlist, current guild membership check (cached up to five minutes), anonymous read-only viewing, server-side sessions/CSRF checks and a shared-secret bot bridge.
- Mobile-friendly web screens for auction, player search/details, squad and fixed formation/tactics selections, teams, fixtures, standings and match centre. New matches use a server-authoritative 2D spatial simulation; the pitch interpolates buffered world snapshots. Older in-progress matches continue with their original engine and renderer. The squad editor uses fixed formation slots on a pitch: tap a player, then another slot or bench player to swap (desktop drag-and-drop also works). The goalkeeper slot must contain a goalkeeper.
- League, double league, knockout, groups → knockout and league → playoffs. Matches run sequentially. Knockout currently requires a power-of-two team count; groups currently support 4, 8, 16 or 32 teams. Standings tiebreakers are points, goal difference, goals scored, then club name; sortable columns cycle ascending, descending and official order without changing qualification. The competition view adapts to the selected format and stage. Goals and assists leaderboards use recorded completed-match contributions; tackles show successful recorded challenges and saves use recorded keeper counters. Older match records can be incomplete and are flagged; shootout winners do not create individual kick records. Penalty shootouts use a simple random winner, not kick-by-kick simulation.
- Incremental seeded matches (around 3–4 minutes at 1× in a small local sample, including staged stoppages; longer matches are possible), team attributes, position fit, selected tactics, shots/saves/goals, simple possession/restarts, and up to 3 manager-requested substitutions at stoppages. The matchday XI/bench editor supports mouse or touch dragging and keyboard/tap selection for position swaps and substitutions; both types of change apply at the next stoppage, with formation and tactics locked. The compact editor fits the lineup, bench and action on typical screens, with scrolling retained as an accessibility fallback on very short screens or at large text zoom. Its action stays visible, and provisional live ratings and recorded incidents are shown for participants. Actual substitutions from both teams at one stoppage appear together in a match-event card. The stadium uses simplified club-inspired home, away and third kit colours with automatic contrast selection; these are approximations, not replica kits. Substituted-off players cannot return. Each fixture opens its lineups or saved report; organizers can choose Play, Sim to End, Sim to Goal or Sim to Half-Time from the upcoming match preview. Live Match Centre controls also offer these jump targets alongside pause/resume/speed. The match view is replaced by a calculating screen while the normal engine runs in background batches; a goal or half-time target pauses at the real event, while full time opens the usual result screen; it is not instant and cannot be undone. Participants cannot submit new changes while it runs, and queued changes apply only at an actual stoppage. Completed event logs and scores are stored for match reports. Fatigue and chemistry are off.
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


### Groups → knockout demo (Windows PowerShell)

Use an updated checkout of this branch, open PowerShell in the repository root, and stop the old local server with Ctrl+C first. With the project's `.venv` and dependencies already installed:

```powershell
$env:DEMO_MODE = 'true'
$env:ENVIRONMENT = 'development'
.\.venv\Scripts\python.exe -m scripts.seed_groups_demo --db .\groups-demo.db
# Run these only if the creation above succeeded:
$env:DATABASE_URL = 'sqlite:///./groups-demo.db'
$env:COOKIE_SECURE = 'false'
$env:ADMIN_IDS = '1'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

The seed command only creates a new file and **refuses to overwrite any existing file**. If `groups-demo.db` already exists, choose a new filename and use it in both commands; don't point it at an existing event. Open localhost:8000, hard-refresh, and use **Demo Login**. The manager switcher lets you play either side. There are 32 fictional teams, unique 16-player squads/lineups and 32 distinct tactic presets across all 14 available formations (formations repeat). **Squads → select a club** shows its fictional preset. There are eight groups of four, with 48 scheduled group matches over three matchdays. Once all group matches are finished, the organizer uses **Event Control → Advance knockout round** to draw the 16-team knockout. After that, winners appear in the bracket immediately and each next knockout round is scheduled automatically once the previous round finishes. Results and knockout qualifiers are not fabricated in advance.

The knockout view follows the compact mirrored legacy bracket: select a real match to open its lineup preview or report. Each recorded winner appears immediately in the next slot; any undecided opponent remains TBD. The next full round is created once the current one finishes, and matchdays still run in order. Scroll sideways on narrow screens.

### Knockout extra time and shootouts

New knockout fixtures tied after regulation continue for two complete 15-minute extra-time periods (including the model’s added time). If still level, players take alternating shootout kicks; early clinches and sudden death are supported. Eligible on-field players are used, sides are equalised after dismissals, and everyone takes a kick before repeating. The Match Centre shows the run-up, ball and keeper positions and each recorded result; the report keeps the shootout score separate from the 120-minute score and normal match statistics. Each shot uses the spatial model, not a real-world prediction. The simplified 2D model does not simulate shootout retakes, infringements, injuries, player-selected taker order or keeper replacement, and its conversion rate is not calibrated.

Extra time adds about 48 seconds of physical play at 1× before breaks and stoppages; shootouts add several seconds per kick. Quick Sim still runs the same underlying match and shootout, but does not show each kick live. Matches already started with an older engine retain that engine’s historical behavior, and old results are never silently changed or replayed.

### Removing an old local demo safely

You do **not** need to delete the old demo to run the new one. After stopping its server, first identify exactly which SQLite file that server used: check the old launch command, `$env:DATABASE_URL` in that same PowerShell session, and, if present, the `DATABASE_URL` line in `.env`. Environment variables take precedence over `.env`; relative SQLite paths are relative to the server's working directory. Do not share `.env` or credentials. The default with no `DATABASE_URL` is `auction.db`, but that might hold real data, so never assume it is disposable. Do not apply these instructions to PostgreSQL or an unidentified database.

Only after confirming the file contains the old disposable demo, back it up and delete that *one* file. For example, **only if you confirmed the old demo really is `preview.db` in this folder**:

```powershell
# This copy refuses to overwrite an existing backup; choose a new name if needed.
[System.IO.File]::Copy((Resolve-Path -LiteralPath .\preview.db).Path, (Join-Path (Get-Location) 'preview-demo-backup.db'), $false)
# Confirm the copy succeeded and the backup exists before running the next command separately:
Remove-Item -LiteralPath .\preview.db
```

Deleting the file permanently removes that demo's auction, fixtures and match history. The new `groups-demo.db`, other databases and face packs are separate. This sandbox preview and your Windows localhost use different files; deleting one does not delete the other.


## If the layout looks broken after updating

A browser or proxy can sometimes combine an older CSS/JavaScript file with newer HTML. Restart the web server after pulling changes and hard-refresh the page (Ctrl+Shift+R on Windows/Linux, or Cmd+Shift+R on macOS). The site now serves fingerprinted asset URLs and prevents HTML from being cached to reduce this problem. A hard refresh or server restart does **not** reset your event or require changing `.env`. Resetting the demo is separate and deletes its demo data.

## Auction while browsing

A compact auction card stays available across the website during a live or paused lot, including inside dialogs. It shows the player, current price, leader and countdown, with quick and custom bids for eligible connected managers. Use the close button to hide it for that player in the current browser tab; it returns for the next lot. Paused or disconnected cards cannot submit bids, and the server still checks every bid, balance and deadline.

## Website watchlist alerts

A signed-in, registered manager can add players from the Players page or a player profile. When adding one, a supported browser that has not yet decided its notification permission is asked directly from that click. Managers can also enable alerts from the Watchlist page; a denied permission must be changed in browser settings. The private watchlist is loaded only for the current manager and is not in public snapshots.

While the website is open and connected, a watchlisted player nominated for a live auction produces a dismissible in-site alert and, if permission was granted, a system notification. Clicking either leads back to the auction. An already-active lot is shown in the website when opening/reconnecting without generating another system notification. Browser notifications need a secure context and browser/device support; multiple tabs are deduplicated where supported. The site uses no background Web Push: closed, disconnected or suspended pages may miss an alert, and notification delivery is not guaranteed. On iPhone/iPad, browser notification support can require opening the site as a Home Screen web app. Existing watchlists do not need to be recreated.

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
- Matchday touchline figures are illustrative: managers can sit, gesture and react to the score and recorded incidents. New matches can generate occasional independently seeded dissent cautions after a foul or offside decision; a second caution removes the manager from the touchline for that match. These are game events, not actual manager behavior, and they do not change tactics or apply competition-wide suspensions. Previously started matches do not gain the new manager-discipline model.
- Full-time and fixture reports share LINEUPS, STATS and COMMENTARY views. New matches save their original XI and bench and the players entering and leaving at each substitution, so their starting formations and recorded substitution times survive later swaps. For older matches, original starter slots can be recovered when the saved ordered performance ledger and rating rows agree; an exact, unambiguous substitution commentary can also identify the players entering and leaving. These are display-only recoveries; if records are incomplete or contradictory, unknown positions and substitution times are not guessed. Match ratings can be opened for recorded individual event counts, and player profiles list recorded completed-match appearances with the same breakdown. New matches record additional individual shots on target, xG/xA, challenges and penalty goals. Minutes played, distances and other untracked statistics are not invented; older reports display only their available recorded data. Profile goal and assist totals include recorded contributions from incomplete appearances and show complete-match coverage; partial totals may be higher. Team offsides use recorded decisions, and penalty goals are marked (P) when the recorded shot identifies one.
- Quick Sim and jump targets are organizer-only and require the same valid squads and matchday progression as a live match. Sim to Goal stops at the next recorded goal; if there is no further goal, the match finishes and the normal report opens. Sim to Half-Time stops at the half-time whistle (including added time in engines that support it), and is unavailable after it has passed. The older minute-based engine stops at 45 minutes because it does not model a separate whistle. The organizer can resume or jump again after a partial sim. A running job saves progress in bounded transactions; if the server restarts or the job fails, the match pauses at its last committed state so the organizer can resume normally or retry Quick Sim. Users see the final report after completion; server performance determines how long the background work takes.
- The entire event is currently stored as a versioned JSON snapshot in one database row. Back up and restore the database externally, practice restoration before an event, and check disk/bandwidth quotas. Local SQLite files on a free host are not durable. A planned pause preserves the clock; storage recovery pauses if the process observes a storage interruption, but process death during a database outage has not been fully validated.
- Use one fresh database for the event. Do not expose the internal secret or use a development database for a live event. Request, membership, backup, rollback and hosting policies should be reviewed before public use.

## Tests

```sh
python -m pytest -q
node --check static/app.js
```

The tests cover queued auto-advance and pauses, public face mapping and silhouette fallback, auction reserve/idempotency/pause/undo, simultaneous same-price bids, goalkeeper slots, 32-team fixture counts, visual match lineup swaps, substitutions and repeatability, the non-destructive 32-team demo, player filters, force-fill undo, CSRF/authorization basics, spatial persistence, defensive positioning, goal coordinates and shot accuracy, aerial contacts, set-piece positioning, motion, staged restarts and kickoff variants, goal/halftime transitions, substitutions, penalties and score/stat consistency. A **local-only**, demo-data-mutating WebSocket/bid smoke test is available with `python -m scripts.load_test` after starting the demo on `127.0.0.1:8000`. One run in the development sandbox connected 42 local sockets and sent 32 concurrent bids with 0 HTTP server errors; p95 was about 1.0s. This is **not** an India latency, hosted-capacity or endurance test and does not prove event readiness.

## Player data and sources

The catalog and badges are copied from the old reference project at commit `08da030e2c5d1ead406f179181af57648aaa0bc9`; the owner confirmed permission to use those assets. The catalog is a historical FL26 snapshot, **not a verified current-transfer feed**. Player faces use a public image-host URL and an explicit stable catalog-key manifest, not SoFIFA name slugs. The default public base is `https://ik.imagekit.io/Mumu/auction-bot-cutouts`; set `FACE_PUBLIC_BASE_URL` to override it, or `off` for silhouettes. During the cutout upload, the website falls back to the original ImageKit portrait when available, then a silhouette; `FACE_FALLBACK_BASE_URL=off` disables the original fallback. Icons use a separate `ICON_FACE_PUBLIC_BASE_URL` and an independent LOTBG manifest: 215 of 399 icon portraits are enabled after the user reported uploading the 258-candidate batch. These 215 have sequence and visual-plausibility evidence, not individually verified identities; 43 uploaded candidates remain inactive for review. Remote delivery has not been independently verified. Discord receives the cutout URL and may show no thumbnail if that file is unavailable. Configured environment values override the defaults; update any older `FACE_PUBLIC_BASE_URL` pointing at the original folder. The 7,179 first-batch identities are heuristic and **not visually verified**. Confirm both identity and permission for public hosting before publishing. See [ImageKit setup](planning/ImageKit-Faces-Setup.md), [R2 setup](planning/R2-Faces-Setup.md) and [research](planning/Hosting-and-Data.md).

For the optional, non-destructive local transparent-copy workflow, see [transparent face setup](planning/Transparent-Faces.md). The currently hosted originals are not deleted or switched automatically.

## TheSportsDB image-candidate pilot

A **separate, opt-in** lookup script can help review another potential face source. It does not download images, modify either catalogue or database, change the website/bot, or approve anyone's image. It requires Python 3.11+ and uses only the standard library. Get this version of the repository on your computer, open a terminal in its root, and on Windows run:

```powershell
py -3 --version
py -3 scripts\thesportsdb_pilot.py
```

On macOS/Linux, use `python3 scripts/thesportsdb_pilot.py`. The default pilot selects the 50 highest-rated current players and 50 highest-rated icons, deterministically. It uses TheSportsDB's public v1 key `123`, searches each name, then looks up the returned player ID for image fields and the provider's Creative Commons flag. The official [API guide](https://www.thesportsdb.com/docs_api_guide) documents a 30-requests-per-minute free limit and only one free player search result. This script defaults to **24 requests per minute**, waits on rate limits, and persists its request timing and completed records. If every name is found, 100 searches plus 100 detail lookups take at least about 8 minutes; outages, retries or other uses of the shared service may make it longer. Run only one copy at a time, and do not run another script against the same API quota simultaneously.

- Progress is saved under `output/thesportsdb-pilot/`. `results.jsonl` is the resumable checkpoint; `candidates.csv` is the spreadsheet-friendly report. `run.json` and `request-times.json` track catalogue identity and rate-limit history. No image binaries are stored. These local outputs are ignored by Git.
- **Ctrl+C** stops the run; execute the same command again to resume without repeating completed players. A network/API error stops safely and can be retried the same way. Keep all four files together. If the catalogue changes, choose a new `--output-dir` instead of mixing old and new results.
- `candidates.csv` is regenerated when the script runs. **Save a separate copy before making review edits.** It may be opened in Excel; UTF-8 with BOM is used for names. You can share `candidates.csv` and `results.jsonl` for review; they contain public player metadata and URLs, not a private API key.
- Results marked `needs_review` are **candidates, not verified mappings**. Even an exact name/nationality may be the wrong person because the free search can omit other results. Names, nationality, clubs and ages can be stale; icons' catalogue ages may represent a historical game card, not their current age. `not_found` and `no_image` are expected possibilities. The report flags obvious mismatches, but lack of a warning is not proof of identity.
- TheSportsDB's [`strCreativeCommons` flag and terms](https://www.thesportsdb.com/docs_terms_of_use.php) do **not** establish the licence for every individual image. A `Yes` still needs image-specific source, creator, licence/version and attribution verification; `No`, missing or unknown is not clearance. Its terms prohibit public use of unknown artwork until rights are confirmed. Do not publish candidate images or assume the shared key grants image rights. Missing evidence requires a cleared alternative or a silhouette.

To test fewer or eventually process the entire catalogue, respectively:

```powershell
py -3 scripts\thesportsdb_pilot.py --per-era 5
py -3 scripts\thesportsdb_pilot.py --all
```

The full run is optional and can take many hours; the existing pilot checkpoint will be reused. See `--help` for `--output-dir` and a lower `--requests-per-minute`. A reviewed, rights-cleared mapping and app/Discord integration are **future work**, not the output of this pilot.

## Known gaps and event readiness

This is not the complete planned platform yet. In particular:

- New matches use an **experimental, uncalibrated 2D spatial model**, adapted from [The Better Ball](https://github.com/shanbhag003/the-better-ball) at commit `bb34bf217d9b894f62b5cd269a808fb3179a864c` (MIT; see `app/vendor/betterball/LICENSE` and `NOTICE.md`). The server advances 22 players and the ball at 10 Hz, with formation/press/width/style and a subset of attributes affecting decisions and movement. Passing, interceptions, tackles, basic fouls and restarts use that world; attacking decisions favor forward progression and shots within range; shots use trajectories and proximity to defenders/keepers rather than a preselected result. Defenders close down the carrier, provide cover and mark nearby attackers instead of all swarming or all standing off. Shot aim is sampled at the goal line, with accuracy affected by range, finishing and pressure; the rendered posts match the physical goal width. Offside, fouls and goalkeeper behavior are simplified. Heuristic yellow cards, second-yellow dismissals and direct red cards remove outfield players for the rest of the match; a sent-off player cannot be replaced. Suspensions across matches, goalkeeper dismissals and abandonment below seven players are not implemented. There are no injuries; dribbling and aerial movement are approximations. New-match halftime and goal restarts teleport directly to kickoff positions; older live matches retain their own behavior. This is not a complete football physics model, a real-football calibration, or FL26. Older live matches keep their original engine.
- Match time is intentionally compressed: in new `spatial-17` matches, 90 displayed minutes represent 7.2 model minutes, with physical play running at three model seconds per real second at 1×. The clock stops for goal, halftime and staged restart presentations, which add variable time. In a small six-seed spatial-8 varied-team demo the mean was about 3m 44s (range 3m 22s–4m 13s); real network/server delays can add more. Kickoffs protect the possessing team for two completed passes, until a turnover, or for at most 36 model seconds to avoid a stall. Throws, corners and goal kicks show the ball outside before resetting; the designated taker approaches the ball. For corners, goal kicks, wide free kicks and throw-ins, both sides move to context-specific support and marking positions before the restart; central attacking free kicks can form a wall. Crosses can be met by a defender or headed at goal through physical contact, not a preselected outcome. Kickoffs vary between short, wide, goalkeeper and occasional through-ball build-ups. A setup timeout limits waiting for exact positions, but legal-position and taker checks can still delay a restart; a reported goal-kick stall has not yet been reproduced or diagnosed. Goals wait for the buffered action before the card, followed by an immediate kickoff reset. At full time a persistent report shows the score, recorded scorers and assists, team statistics, starting lineups, substitutes and individual ratings; Next Match returns to Fixtures, and reports can be reopened from fixtures. If a protected kickoff pass runs past its target, its intended receiver follows the rolling ball; if it becomes loose, the nearest eligible outfield teammate pursues it physically. Possession is still decided by contact, and opponents can contest it when protection ends. Existing spatial-1 through spatial-16 matches retain their respective engines and historical knockout behavior; completed results are not rewritten. New open play supports tactical wide overlaps, midfield runs, carries and contestable crosses/cutbacks; their occurrence depends on shape, player attributes and the actual ball and defenders, not a guaranteed outcome. Thus match volumes may be much lower than real football. The renderer buffers roughly one update interval and interpolates sampled physical snapshots, so action can lag the scoreboard and paths between samples are approximate. Live updates no longer rebuild the pitch canvas on every message; network, device, server and snapshot-buffer delays can still cause stutter. Possession is time on the ball; xG is an unvalidated position-based estimate that can substantially understate the current model’s conversion rate, and xA attributes shot xG to a completed teammate pass within 12 model seconds unless a logged turnover or restart intervenes. These are game estimates, not real match statistics. Fatigue, chemistry and audio are not implemented. Speeding up reduces the time to submit a substitution. A foul in the area can award a penalty, but penalties, corners and cards are not forced to occur in every match. Full-match recordings, broader statistical validation, full law coverage and deployment performance remain to be checked. Ground and lofted passes travel at a bounded steady pace towards their noisy aim, then slow under friction if not reached; inaccurate aim and physical interceptions remain possible. Match lineups mark recorded missed penalties and confirmed keeper penalty saves, with times only when recorded. Goalkeeper profiles and match breakdowns prioritize recorded goalkeeping attributes and saves; historical penalty-save records can be incomplete. See [simulation research](planning/Football-Simulation-Research.md).
- Live Discord/OAuth, hosted Postgres, network partitions, provider quotas, backup restoration, full-season workflows, real-device accessibility and production security need verification. The local concurrency smoke test is not a 32-manager production load test.
- Watchlist alerts appear while a logged-in manager has the website open and connected; browser notifications can be enabled per device. They do not use background Web Push and are not delivered after the site closes or while the browser suspends it. Delivery and cross-tab deduplication depend on browser support and are not guaranteed. Trading is a basic player swap, not the old project's full trade suite. Fixture/bracket/player-card bot functionality and event administration are not yet at legacy parity; no advanced matchday statistics or media library is provided.
- The complete legacy FL26 tactics panel is available before a match (two attacking and two defensive advanced slots). Existing three-control squads are mapped to the closest new settings; values cannot be changed during that team's live match. Sliders use the legacy 1–10 values; defensive line is displayed as 10–100. The spatial engine uses deliberately simplified positioning and pass preferences for each option, not FL26/PES code. Anchoring, Defensive and Counter Target each take one selected starting outfield player per slot; Centering Targets takes one to three selected runners. Pick players on the lineup popup before saving. An assignment follows the player through position swaps, pauses when that player leaves the pitch, and does not automatically transfer to a substitute. Existing tactics without assignments retain the previous automatic role selection until edited. Other instructions remain team-based; identical instructions do not stack on the same player, combinations may offset each other, and an instruction may have no effect without a relevant situation. There is no fatigue or full recreation of PES behaviour. See the [tactical model notes](planning/Football-Simulation-Research.md#tactics-goal-kicks-offside-and-time-spatial-7).
- Throw-in releases in spatial-9 and later matches start inside the boundary and target an in-bounds point rather than inheriting the open-play touchline-error rule. Pass accuracy, interceptions and later balls out remain possible. Commentary identifies the throw and subsequent out-of-play restarts separately. Already-running spatial-1–8 matches keep their original physics.
- Spatial-10 improves goal-line accuracy for high-finishing players, especially close and without nearby outfield defenders. Distance, skill, pressure and heading still influence spread; misses, blocks and saves remain possible. The goalkeeper is resolved as a physical opponent, not a guaranteed goal or miss. A goalkeeper interception of an effort aimed wide is still a save but is not counted as a shot on target. The on-target metric remains simplified (for example, goal-line clearances by outfield players are not separately classified). Existing spatial-1–9 matches keep their old shot physics. The goal card shows a recorded assister when available.
- Player match ratings are **game estimates**, not real-world or FC ratings. New matches start actual participants at 6.4 and add 0.55 for a regulation-time win; goals and assists add 1.2 each, with further adjustments for recorded completed passes, won tackles, interceptions, blocks, saves, unsuccessful passes, missed shots/penalties, fouls, bookings and offsides. Draws and shootouts do not receive a win bonus. Ratings can fall below 6.0 and are clipped to 3–10; no clean-sheet, minutes-played or attribute-based adjustment is inferred. The larger baseline accounts for compressed simulations recording fewer actions; it is a heuristic, not a calibrated real-world rating. Already-active and completed matches keep their original rating method and saved ratings. The matchday bench includes unused substitutes when that original bench was saved. Historical or already-running matches without the full player-event ledger show ratings as unavailable, rather than fabricated. A credited assist is the recorded final completed pass within 12 model seconds, without a logged interruption; some real-life assist scenarios are not modelled.
- The match centre has decorative, compact rectangular stands (three home sides and one away side) and team-coloured substitute benches and two centrally positioned illustrative managers around the existing 2D pitch. The benches and managers sit on a green apron outside the touchline, in front of the connected stands. Each of the 32 draw clubs has a stable fictional visual persona with its own outfit and personality label; these are not real people or simulated tactics. Bench figures show the number of available substitutes (up to five) and update with the match. The playing field keeps its 105:68 proportions, and player markers show lineup-slot numbers at all screen sizes (these are not shirt numbers). The desktop layout stays compact, with independently scrollable feed and stats when needed. Supporters react to the score and buffered goal presentation; this atmosphere does not affect the simulation. Motion pauses with the match and respects reduced-motion preferences.
- The two-team pitch opens by default. Substitute lists follow the same home/away order as the lineup pitch for every viewer. Select a player for their recorded match statistics. On narrow screens the report pitch uses a vertical layout without horizontal scrolling. After a live match, the report stays open until **Next Match** is pressed. Reports opened from Fixtures instead close back to the same fixture view, and scheduled fixtures offer a read-only preview of the current saved lineups. Coach cards show the registered manager names and, when configured and reachable, Discord avatars; unavailable avatars use a silhouette.
- New matches show added time as 45+1 / 90+1 and announce a minimum. A heuristic allowance reflects goals, cards, substitutions and unusually long set-piece setups, with a one-minute model minimum; it is not a stopwatch or complete IFAB implementation. At the minimum a current attack in the opposition half, and an already awarded free kick or corner, can continue until the attack breaks down; a penalty is allowed to resolve. Long attacks can extend the match. High lines may periodically step forward; kick-time offside positions are judged on a subsequent touch. Direct goal kicks, corners and throw-ins are exempt. The model does not cover every offside interference, deflection or goal-kick encroachment scenario.
- Multi-stage formats have the constraints above, no arbitrary byes/extra-time configuration, and playoff/group progression currently requires an organizer to advance after all scheduled fixtures finish. Historical tactics and lineups are not fully isolated from every possible administrative change.
- The UI is vanilla JavaScript/CSS and Canvas 2D. The requested shadcn/ui and Three.js libraries are not integrated; Three.js is not required for this 2D renderer. The requested design guidance is included under `.agents/skills/`, and mplsoccer is used by the bot; this is not a claim that every requested skill workflow or real-device visual audit has been completed.

Do not hold a real event until these gaps have been addressed and rehearsed. The more comprehensive product intent remains in [Project.md](Project.md).

UI DOM regression tests: `npm ci --prefix tests/ui && npm test --prefix tests/ui` (Node.js required). These tests do not replace real-device testing.

### Local DF11 face matching and extraction

This optional **offline-after-inputs** workflow prepares a face subset without modifying the extracted pack or uploading anything. The first copied batch is mapped by the face-host integration; setup and upload are separate steps described in [ImageKit setup](planning/ImageKit-Faces-Setup.md). It uses the catalog's PES IDs for distinct output names, and Football Manager UIDs to find images; those are different ID namespaces. Python 3 is sufficient; no Python packages are required.

The sources are historical and a name, even with a matching nationality, is not proof of identity. Review the candidates **and the actual image**, particularly icons (a current manager photo may not be the playing-era photo you want). Confirm your permission covers the intended public website, Discord display, and R2 hosting before uploading; DF11's published terms and third-party image rights may require explicit permission. This workflow neither checks those rights nor publishes files.

**1. Download inputs and run an initial scan.** In PowerShell, from the repository root:

```powershell
# Keep the metadata download and megapack outside the repository.
py -3 scripts/prepare_df11_faces.py fetch-data --out "C:\DF11-work\github-players.zip"
py -3 scripts/prepare_df11_faces.py scan --github "C:\DF11-work\github-players.zip" --out "C:\DF11-work\report-before-pack"
```

`fetch-data` uses a pinned GitHub archive and verifies its SHA-256. It creates parent directories but refuses to replace an existing file. The GitHub dataset comes from [football-manager-data-scraping](https://github.com/siddhraj1412/football-manager-data-scraping). You may instead supply its CSV directly. A small, separately sourced set of priority IDs in `data/fm_priority_ids.csv` is included in each scan, with reference links in `candidates.csv`; this is metadata, not images, and is not an automatic approval of icons. When candidates otherwise score equally, a sourced priority record ranks first, but it remains subject to conflicts and manual review. The combined 2026 metadata-only scan and its limitations are recorded in `planning/DF11-Matching.md`.

For additional coverage, download the [provided Google Drive dataset](https://drive.google.com/file/d/1hykPEZ_7FJnlPshFgxYEbLHQtCYi60nu/view) yourself, then add `--drive "C:\DF11-work\drive-players.txt"` to the `scan` command. The supported Drive format is the original UTF-8 pipe-separated `ID|Nombre Completo|...|Nacionalidad|...` text, or a ZIP containing one CSV/TXT. Do not use the GitHub page's preview as a downloaded file. Only a sample of the Drive export was inspected during development, not the full file; actual coverage will vary. The files may be large and scanning them takes time and memory.

By default, the entire 12,337-player catalog is scanned and `review.csv` is sorted by descending OVR. `--top 800` restricts to the top 800 **combined current players and icons by OVR**, not necessarily the auction's first 800. The `auction_order` column records the catalog order used by the default automatic queue; nominations, skips and other auction actions can change the actual order. For maximum flexibility, scan the full catalog and sort/filter this column or OVR in the report. Never interpret a candidate count as confirmed images.

**2. Once the megapack is fully extracted**, run a fresh scan into a **new** report directory, optionally including the downloaded Drive file:

```powershell
py -3 scripts/prepare_df11_faces.py scan --github "C:\DF11-work\github-players.zip" --drive "C:\DF11-work\drive-players.txt" --faces "D:\DF11 Megapack" --out "C:\DF11-work\report-with-pack"
```

Omit `--drive` and its path if you did not download that dataset. Point `--faces` at the extracted folder containing the images, not the ZIP/torrent. The script reads numeric PNG/JPG/JPEG/WEBP filenames and Football Manager `config.xml` person/portrait mappings recursively. It skips symlinks and won't choose between duplicate image files. The exact downloaded pack layout has not yet been tested; a `missing_file` result could reflect a layout or ID mismatch. `image_status` in the report applies to the suggested ID only; if you later choose another ID, `copy` checks again.

**3. Review before copying.** Open `review.csv` as UTF-8 CSV in a spreadsheet/editor, preserving text values and saving as UTF-8 CSV. Keep `scan.json` and `suggestions.json` beside it unchanged. Examine `candidates.csv` (up to ten ranked candidates per player) for the candidate FM IDs, names, clubs, nationalities, date evidence, reference links and file paths. You can sort and filter the rows, but do not change `catalog_key`, `status` or `suggested_uid`; use these columns instead:

- `decision`: enter `approve` to copy a verified candidate, `reject` to exclude, or leave blank to leave it pending. `likely` is only a heuristic, not an approval. All icons, single-name matches, aliases, fuzzy names, conflicts and ambiguities need review.
- `chosen_uid`: leave blank to use the suggested FM UID, or enter the verified numeric FM UID with `approve` to choose a different candidate, including for a missing suggestion. Cross-check the player's identity, not just the name. The original suggested ID is never silently changed.
- `chosen_file`: normally blank. If several files match one UID, first run `copy`, then use a relative path listed in `skipped.csv` here with `approve`, after inspecting it. It must be one of the files indexed for that UID; no arbitrary paths or symlinks are accepted.

The report warns on unknown/conflicting nationalities and large birth-year differences. Catalog ages/clubs may be stale, so lack of a conflict is not confirmation. The catalog fingerprint ignores Windows CRLF versus Unix LF line endings, but still rejects genuinely different catalog data; never bypass this check. If you reviewed a pre-pack report, a fresh scan creates a fresh review file; transfer decisions deliberately by `catalog_key`, not by row position.

**Optional: check remaining review candidates against the pack without copying photos.** This works with an existing scan report and avoids redownloading the metadata:

```powershell
py -3 scripts/prepare_df11_faces.py check-candidates --review "C:\DF11-work\report-with-pack\review.csv" --candidates "C:\DF11-work\report-with-pack\candidates.csv" --faces "D:\DF11 Megapack" --out "C:\DF11-work\candidate-check"
```

This creates `candidates_checked.csv` and `summary.json` in a new folder. It reports file availability for up to ten already-ranked candidates per `review` player, including icons; it does not include the previously copied `likely` rows, copy photos, approve identities or prove an image belongs to a player. It does not find IDs that were absent from the original report. `image_paths` are relative to the pack; inspect candidates and photos before choosing an ID.

**4. Copy only your approved images** to a separate, new folder:

```powershell
py -3 scripts/prepare_df11_faces.py copy --review "C:\DF11-work\report-with-pack\review.csv" --faces "D:\DF11 Megapack" --out "C:\DF11-work\ready-1"
```

`ready-1\images\` is the upload-ready image subset; `mapping.csv`, `skipped.csv` and `manifest.json` are local audit files outside that folder. Keep those reports private: the manifest contains local paths and source hashes. Check skipped rows, photos and permissions before any upload. Use a new output directory for each retry; neither an existing output nor the original pack is overwritten. The generated filenames are `current-<PES-ID>.<ext>` / `icon-<PES-ID>.<ext>`, avoiding duplicate-name collisions; `mapping.csv` records both catalog and FM IDs. A future app change is needed to use these keys and URLs.

If you explicitly want a larger **unverified** batch for visual review, add `--include-likely` to `copy`: it includes unmarked `likely` rows as well as manual approvals, but not rejected or review/missing rows. `mapping.csv` marks them `likely_unverified`. Do not publish them without checking. Missing and duplicate files are skipped, not guessed. This script does not upload to R2 or alter application data; publishing is a separate step.
