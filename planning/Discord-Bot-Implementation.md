# Discord companion implementation

## Boundaries and decisions

The website/backend remains the sole authority for the event, bids, clock, squads and simulation. The bot is a companion for one configured guild, not a second auction engine. Do not send Discord wishlist alerts or match highlights, invent match results, migrate the old event, or introduce finance/management cards. Trades remain disabled until the organizer enables the existing website switch.

## Delivery plan

1. Review the prior bot's command and graphics implementations for useful football-specific patterns, without copying its abandoned economy, destructive commands or old database. Check Discord's interaction, permission and message limits. Sync guild slash commands once per bot startup, not every reconnect; acknowledge interactions promptly.
2. Enforce the configured guild for every command, verify registration targets as current guild members, keep organizer authorization on the API's Discord-ID allowlist, constrain the internal bridge to the bot's necessary actions, and avoid exposing secrets or private watchlists. Use bounded I/O, safe error messages, escaped/disabled mentions, and non-destructive failure behavior.
3. Implement registration by slash command and reaction message, one/all club draw, balance, squad, player lookup and details, fixtures, standings, bracket, live/completed match information, relevant organizer auction controls, and the existing optional player-swap flow. Do not duplicate website bid controls or simulation. Keep paused/empty states, real scores and incomplete historical data honest. Offer website links where configuration permits.
4. Replace generic placeholder Discord graphics with original, legible dark/gold football graphics based on recorded state: player, actual formation/squad, fixtures, standings and knockout bracket. Use local club crests where present; do not make up results or football statistics. Use mplsoccer where appropriate and graceful fallbacks for missing assets. Keep image generation off the event loop and bounded.
5. Centralize emoji slots with readable defaults. The owner will provide actual custom Discord emoji codes after seeing the requested list; do not fabricate IDs or silently reuse IDs from a different server. Discord text/embeds may use configured custom codes; generated images remain readable without them.
6. Test the bot command payloads, authorization, error handling, registration, API bridge, restart behavior, emoji fallbacks, limits, actual football data and generated images. Exercise the bot against a disposable backend with mocked Discord interactions and inspect generated cards. Real Discord, hosting and physical device verification require the owner's deployment and must not be claimed from mock tests.

## Research and visual direction

The prior `football-auction-bot` source was reviewed for squad, fixture, standings, bracket and detailed player command behavior; its database and financial features are intentionally not ported. Discord requires an initial interaction response within three seconds and follow-up tokens have a limited lifetime; slash commands are registered per guild. The bot will acknowledge before network or graphics work. Static images follow the existing site's dark/gold football identity, using real logos and recorded data rather than generic dashboard decoration. Relevant guidance: `.agents/skills/canvas-design`, `taste-skill/references/app-screens.md`, and the legacy mplsoccer guidance where available.
