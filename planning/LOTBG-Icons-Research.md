# LOTBG FM24 icons — initial research

User has `D:\FacePack\icons\FM24\graphics\00_DF11 FM24 LOTBG\Players`,
with files in a custom-looking `2002042189`–`2002043433` range. This is a
separate pack from the already hosted current-player DF11 batch. No files or
image contents have yet been read from the user's computer.

DF11 identifies Legends of the Beautiful Game (LOTBG) as Azzam Alafgani's
custom database paired with a dedicated facepack, distributed with `editor data`
and `graphics`, and optionally `shortlists`:
https://www.df11faces.com/post/lotbg
The FM24 author's Steam Workshop page says to use the 24.4.0 database and not
other custom databases that add new people:
https://steamcommunity.com/sharedfiles/filedetails/comments/3225008553
Another FM24 custom database assigns 2002042189 to Yahya Idrissi-Regragui:
https://sortitoutsi.net/content/67825/fm24-the-ultimate-new-wonderkid-database
A different custom database associates the same number with Răzvan Raț:
https://community.sports-interactive.com/forums/topic/590971-fm24-championship-manager-legends-db/
These IDs are therefore **not globally reliable identity keys**. Do not join
them to the current-player FM IDs, apply offsets, or assume sequences match
between versions, databases, or user saves.

A third-party document https://www.scribd.com/document/804837126/LEGEND-DATA-ALL-TIME
lists consecutive numbers in the same range with legends' names (for example
2002042199 Maradona and 2002042203 Zidane), but it is not identified as LOTBG,
may be a different creation, and has no established connection to this exact
pack. It must **not** be used for mapping unless corroborated against the
specific local pack and relevant primary database. Sample images are useful for
rejecting an incompatible candidate mapping, but agreeing on a few pictures
alone cannot establish the entire sequence. XML `config.xml` often only links
image filenames to IDs; it may have no names. An accompanying `.fmf` database,
shortlist or structured name/ID export may be more useful, depending on format.
FM24's editor or game may be needed to export it; do not assume user has it.

Planned safe approach: inspect small user-supplied sample and pack-local
metadata, identify a trustworthy mapping for this *specific pack version*,
match to the 399 icon catalog records using names plus relevant corroboration,
retain ambiguity for collision cases, and keep icon output/manifests/uploads
separate from current players. Do not publish or activate guessed mappings.
