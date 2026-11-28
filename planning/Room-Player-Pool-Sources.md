# Room player pool sources and limitations

Research cutoff: 2026-11-01 UTC. The bundled FL26 catalog is the owner-permitted historical reference snapshot; its club names and ratings are not a current transfer feed.

The five historical-league options are an explicit intersection of the catalog's recorded club names and 2025–26 league teams from [openfootball/football.json](https://github.com/openfootball/football.json/tree/e6744429ee395bc86f247348c6184bb08d4eb361/2025-26), commit `e6744429ee395bc86f247348c6184bb08d4eb361`. The source describes its match data as CC0. See `data/historical_league_clubs.json` for the preserved competition-to-club names and the hand-reviewed aliases to catalog club names. These are historical selections, not verified 2025–26 registration lists or current rosters. For example, Brazil's Athletic Club is not Athletic Bilbao.

The following leads do **not** establish a usable comprehensive current UCL appearance or current league roster feed:

- [UEFA club listings](https://www.uefa.com/uefachampionsleague/clubs/) identify clubs, not individual appearances. A roster is also not proof that an individual appeared.
- [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase-Data) describes Wikipedia-derived squad data as CC BY-SA 4.0 (its MIT licence applies to code). Its available GitHub history/release inspected during this work was after the cutoff. It describes seasonal unions, missing squads and loans; even a usable dated roster would not itself prove UCL appearances.
- [FPL Core Insights](https://github.com/olbauday/FPL-Core-Insights) contains dated English FPL and competition match files, but it covers an FPL subset, contains zero-minute entries and combines external providers; reuse of a repository does not automatically establish underlying provider rights. Name-only matching to the catalog would be unreliable.
- [open-matchday](https://github.com/oladeeayo/open-matchday) explicitly limits its compilation to informational, non-commercial use and says underlying provider terms still apply. It does not provide comprehensive player appearances.

Current league and UCL pools are therefore unavailable rather than mislabeled or guessed. No performance-based rating changes were made. Before adding them, obtain rights-cleared dated coverage, define what qualifies as an appearance/top performance, match player identities using stronger evidence than names alone, report unmatched players and dataset coverage, and expose the source and snapshot date.
