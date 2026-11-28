# Room player pool sources and limitations

Research cutoff: 2026-11-01 UTC. The bundled FL26 catalog is the owner-permitted historical reference snapshot; its club names and ratings are not a current transfer feed.

The five historical-league options are an explicit intersection of the catalog's recorded club names and 2025–26 league teams from [openfootball/football.json](https://github.com/openfootball/football.json/tree/e6744429ee395bc86f247348c6184bb08d4eb361/2025-26), commit `e6744429ee395bc86f247348c6184bb08d4eb361`. The source describes its match data as CC0. See `data/historical_league_clubs.json` for the preserved competition-to-club names and the hand-reviewed aliases to catalog club names. These are historical selections, not verified 2025–26 registration lists or current rosters. For example, Brazil's Athletic Club is not Athletic Bilbao.

The following leads do **not** establish a usable comprehensive current UCL appearance or current league roster feed:

- [UEFA club listings](https://www.uefa.com/uefachampionsleague/clubs/) identify clubs, not individual appearances. A roster is also not proof that an individual appeared.
- [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase-Data) describes Wikipedia-derived squad data as CC BY-SA 4.0 (its MIT licence applies to code). Its available GitHub history/release inspected during this work was after the cutoff. It describes seasonal unions, missing squads and loans; even a usable dated roster would not itself prove UCL appearances.
- [FPL Core Insights](https://github.com/olbauday/FPL-Core-Insights) contains dated English FPL and competition match files, but it covers an FPL subset, contains zero-minute entries and combines external providers; reuse of a repository does not automatically establish underlying provider rights. Name-only matching to the catalog would be unreliable.
- [open-matchday](https://github.com/oladeeayo/open-matchday) explicitly limits its compilation to informational, non-commercial use and says underlying provider terms still apply. It does not provide comprehensive player appearances.

A limited UCL selection and dated domestic squad snapshots are available as described below; neither is a comprehensive verified feed. No performance-based rating changes were made.

## UCL selection added (research cutoff 1 November 2026)

`data/ucl_2026_27_selection.json` is a small, manually reviewed selection of catalog IDs, source lineup names, and the team each represented. It matches the 20–21 October matchday 3 **published starting XIs** in [UEFA's starting-lineups article](https://www.uefa.com/uefachampionsleague/news/02aa-21dd60778d8f-1ea14fd92256-1000--champions-league-starting-and-predicted-line-ups-matchday-3-/), plus selected scorers in [SportsDigest's 25 October matchday-3 leaderboard](https://sportsdigest.in/uefa-champions-league-2026-27-top-scorers-and-most-assists/227354/). Only the few additional scorers are tagged `scorers`; all other rows are from the lineups. UEFA's [matchday 3 team of the week](https://www.uefa.com/uefachampionsleague/news/02aa-21e38594afda-73b10435e813-1000--champions-league-team-of-the-week-matchday-3/) also supports several performer selections. The dataset records factual identities and short team/name references, not article text, statistics or images; upstream articles are copyright of their publishers. Any further redistribution/automated data use needs its own rights review.

This is **not** an exhaustive season appearances dataset, full player roster, ranking, or independently verified minutes. It excludes non-starters except selected goalscorers, many unmatched names, and players absent that matchday, including notable UCL participants. Published starters could differ from actual minutes. Matchday evidence, not just employment at a qualifying club, is the basis for selection. Matches use names, club context, and research on transfers; identity remains approximate, especially across transfers and common names. Ambiguous names were omitted rather than force-matched. All ratings, faces, and displayed clubs still come from the existing FL26 snapshot and may be old; no current performance rating is claimed. There are 299 matched players, including 27 keepers, so at most 13 complete 16-player/two-keeper squads are possible even before auction losses, manager budgets or the force-fill rating cap. Pool readiness displays counts; it does not guarantee successful squad completion. Source coverage is static and does not update live. The previously mentioned UEFA leaderboard is a rolling article now updated beyond the research cutoff; later information was not used.

Historical league options above remain explicitly labelled and are not 2026/27 squad membership; the separate dated squad pools are described below. The FBref-derived five-league dataset investigated was used only as a research cross-check; no upstream statistics or dataset were redistributed, and its redistribution rights were not established.


## Expanded UCL pool — partial evidence, not complete registrations

A separate option (`ucl_extended`) preserves the existing 299-player selection and adds named matchday 3 substitutes from 20–21 October and published league-phase squad lists from Arsenal, Inter, Napoli, Manchester United, Barcelona, Roma and Manchester City. It has **564 matched catalog players including 64 goalkeepers**. It is not a full UEFA registration dataset: the other 29 clubs have no comprehensive squad list collected here, youth List B can change, and many names cannot be matched to the older catalog. Seven squad reports and 36 matchday bench observations cover different things and should not be added as unique-player totals. The City report says 23 but its classification is not independently verified; we use only its named list. Inclusion on a matchday bench or a published squad is not proof of playing minutes. Dated club labels indicate the evidence's UCL club, not a live transfer assertion. FL26 ratings, positions and other attributes are old.

The inputs `data/ucl_2026_27_md3_benches.txt`, `data/ucl_2026_27_md3_starters.txt`, and `data/ucl_2026_27_published_squads.json` contain transcribed names and source links; the generated `data/ucl_2026_27_extended.json` preserves individual evidence and excluded observations. Run `PYTHONPATH=. python scripts/build_ucl_squad_selection.py` to regenerate from the committed inputs. Each linked matchday page shows its named bench; the original 299-player dataset remains the baseline for starters and selected scorers. For newly added names, the matcher uses a uniquely matched FootballSquads club-and-name identity, or a unique exact normalized multiword catalog name at the historical club, with matching goalkeeper status; a few explicit aliases are recorded in the script. Name and club matches are approximate and not independently validated, especially for transfers and homonyms. Later observations conflicting with an already matched source-club assignment and unmatched observations are excluded rather than inferred; the original baseline is not independently revalidated by the new matching pass. Exclusion counts are *observations*, so a name appearing in more than one source may be counted more than once. The organizer can inspect matchday and published-list coverage and excluded observations; the list is not a denominator for all UCL registrations.

UEFA and club/publisher pages are copyright of their respective owners; source links and factual names do not establish automated-use or redistribution permission. The identity matching also uses the FootballSquads-derived dataset, so its non-commercial-only terms and attribution below apply to this pool as well. Do not deploy commercially without permission or a suitably licensed replacement, and review UEFA and other publisher rights before redistribution.

## Domestic squad pools — 2026/27

The available league-squad pools are explicit player identity matches, **not** inferred from FL26 clubs or the historical club draw. The dated source is FootballSquads squad pages, captured 25 October 2026 at 12:49 UTC in [last-whistle commit 25e2cd2f54d77652a463da5a4ad38d028257afbc](https://github.com/GeKa121111/last-whistle/tree/25e2cd2f54d77652a463da5a4ad38d028257afbc). This third-party snapshot is not an official registration list, not live, and can contain stale transfers, loans, reserve/youth players or other errors. For official comparison see [LaLiga clubs](https://www.laliga.com/en-GB/laliga-easports/clubs), [Real Madrid squad](https://www.laliga.com/en-GB/clubs/real-madrid/squad), [LaLiga transfer news](https://www.laliga.com/en-GB/news/repasa-el-mercado-de-fichajes-de-laliga-ea-sports-2026-27), and the [Premier League 2026/27 squad numbers](https://www.premierleague.com/en/news/4725682/all-20-premier-league-clubs-squad-numbers-for-202627-season). These references are checks, not the dataset's roster source.

Source of Material is http://www.footballsquads.com/. Material: © FootballSquads.com, 1999 -, All Rights Reserved. [FootballSquads terms](https://www.footballsquads.co.uk/tou.htm) permit non-commercial use with this credit; commercial use requires express permission. The downstream repository's license does not override these terms. Do not deploy commercially without permission or replace the data with a suitably licensed alternative.

`data/league_squads_2026_27.json` holds each source club/page, listed counts, matched IDs, and excluded names/reasons; the organizer's pool setup exposes the coverage and goalkeeper counts. Matches require an exact normalized multiword name, matching nationality, compatible goalkeeper status, an age within two years, and a unique catalog candidate; a small explicit alias list is separately reviewed. Nationality/age can change or be inaccurate, names may collide, and even these matches can be wrong. Duplicate identity matches across different source squad listings are excluded from all pools because the current destination is uncertain. Short names, youngsters missing from FL26, mismatches and loans are not silently guessed. Some may be legitimate players; report and review them before refreshing. The original club is retained as catalog metadata while the snapshot's club is separate and used for league-pool search/display. Existing FL26 ages, ratings, positions and portraits are not refreshed. A pool's capacity counts do not guarantee that the fill algorithm can complete every roster under its budget and rating rules.

To reproduce the matching, obtain `football-world-rosters.js` from the pinned commit into a local file, install `pycountry==26.2.16` in a maintenance environment, and run `python scripts/build_league_squads.py path/to/football-world-rosters.js`. The pinned source SHA-256 is `d006981a588e2ff6c319f850ce8897b0439169bf0d4ea3c2a65fc97f39436e56`. Review source, conflicts, transfers, aliases and rights before using an updated snapshot; update the pinned metadata and tests. Do not assume a new scrape has the same season or license.

Coverage at the pinned snapshot (matched / listed, including goalkeepers):

| League | Clubs | Matched | GKs | Excluded |
| --- | ---: | ---: | ---: | ---: |
| Premier League | 20 | 477 / 1057 | 63 | 580 |
| Championship | 24 | 435 / 730 | 45 | 295 |
| La Liga | 20 | 402 / 641 | 40 | 239 |
| Segunda División | 22 | 297 / 673 | 27 | 376 |
| Bundesliga | 18 | 287 / 528 | 31 | 241 |
| 2. Bundesliga | 18 | 75 / 521 | 6 | 446 |
| Serie A | 20 | 429 / 626 | 45 | 197 |
| Serie B | 20 | 290 / 642 | 30 | 352 |
| Ligue 1 | 18 | 292 / 504 | 31 | 212 |
| Ligue 2 | 18 | 185 / 521 | 25 | 336 |
| Primeira Liga | 18 | 241 / 526 | 29 | 285 |
| Süper Lig | 18 | 250 / 504 | 20 | 254 |
| Eredivisie | 18 | 249 / 539 | 29 | 290 |
| Belgian Pro League | 18 | 210 / 523 | 21 | 313 |
| Super League Greece | 14 | 126 / 452 | 11 | 326 |
| Scottish Premiership | 12 | 166 / 363 | 16 | 197 |
