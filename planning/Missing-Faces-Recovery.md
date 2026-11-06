# Missing current-player faces: investigation

The first ImageKit batch contains **7,179 of 11,938 current-player catalog
entries**. It was created from the matcher's conservative `likely` category,
not every player who has a photograph in the DF11 pack. The review category
and unresolved names were not copied. In catalog order, 29 of the first 100
and 242 of the first 800 current players have no key in the initial manifest.
These are coverage counts, not proof that the corresponding photos exist or
that all missing matches can be recovered.

The following player/FM identities were cross-checked against the linked FM
profile. The `present` values below mean the user's earlier candidate check
reported exactly one matching file for that FM ID; neither the image contents
nor the current Windows folder have been inspected here. The remaining three
correct filenames were later confirmed by the user; those confirmations are
not visual identity checks. In particular, the earlier review report capped candidates, so a missing correct
ID from that report does not prove the file is absent.

| Current catalog key | Player | FM UID | Earlier pack check | Identity source |
|---|---|---:|---|---|
| current:110815 | Rodri | 67217524 | present, 67217524.png | https://sortitoutsi.net/football-manager-2026/person/67217524/rodri |
| current:110626 | Ousmane Dembélé | 85140178 | present, 85140178.png | https://sortitoutsi.net/football-manager-2026/person/85140178/ousmane-dembele |
| current:110644 | Raphinha | 19242277 | present, 19242277.png | https://sortitoutsi.net/football-manager-2023/person/19242277/raphinha |
| current:111207 | Gabriel Magalhães (Arsenal) | 19242094 | user confirmed filename | https://sortitoutsi.net/football-manager-2021/person/19242094/gabriel-gabriel-dos-santos-magalhaes |
| current:57353 | Daniel Carvajal | 67139735 | user confirmed filename | https://sortitoutsi.net/football-manager-2024/person/67139735/dani-carvajal |
| current:133157 | Pedri | 67293495 | present, 67293495.png | https://sortitoutsi.net/football-manager-2024/person/67293495/pedri |
| current:135067 | Vitinha (PSG) | 83174762 | user confirmed filename | https://sortitoutsi.net/football-manager-2026/person/83174762/vitinha |
| current:57123 | Mohamed Salah | 98028755 | present, 98028755.png | https://sortitoutsi.net/football-manager-2026/person/98028755/mohamed-salah |

Name collisions, aliases, abbreviated or different names across the data
sources, and capped candidate lists all contributed to missing selections.
Different people can share a short name, nationality or even a full name;
for example the first Vitinha candidate in the review file was not the PSG
player. Keep identity validation separate from file-existence checks.

A supplemental workflow must preserve the existing ImageKit folder and
7,179-file upload ledger, use a separate selection/manifest/conversion folder
and upload ledger, never overwrite existing filenames, and validate every
new association. Do not assume the existing batch uploader accepts a smaller
batch: it explicitly requires the initial 7,179-file manifest. Avoid icons
until a separate icon pack is available. Do not delete old hosted portraits
until recovery is complete and the new uploads and website/bot are verified.

## Supplemental recovery prepared

The user subsequently confirmed that `19242094.png`, `67139735.png`, and
`83174762.png` exist in their local pack. All eight IDs above therefore have
reported filenames, although the image contents were not visually checked.

`data/df11_recovery_candidates.json` contains **227 current-player
candidates**, including those eight; 29 belong to the first 100 catalog
entries and 70 to the first 800. Actual additional files depend on the new
local pack scan. This is not a claim of 227 verified identities or 227 local
images. Twenty-three identity associations have a specific independent source;
the others are *metadata-corroborated but unverified* matches. Their original
candidate check reported one present candidate passing: compatible nationality,
no age or nationality conflict, birth year within one of 2026 minus catalog
age, and equal normalized club name. Only one such qualifying candidate per
player was retained from the previous report. That report listed at most ten
candidates: another identity might exist outside the list. Historic clubs,
name matching, and birth-year estimation can still be wrong. The snapshot
records candidate names, clubs, birth dates and metadata source when applicable.
Identities and actual pixels have not been visually verified.

The snapshot can be reproduced byte-for-byte using
`scripts/build_df11_recovery_candidates.py --checked <previous candidates_checked.csv> --original-mapping <original mapping.csv> --out <new file>`.
It does not require or bundle the raw external datasets. Original FM IDs were
checked against the 7,179 distinct FM IDs in the user's original mapping and
against each other. The selector repeats those checks against the actual
original mapping at runtime and refuses duplicate FM IDs or already mapped
catalog keys. A locally generated batch manifest represents exactly the files
found once as valid PNGs; missing, ambiguous and non-PNG files are skipped.

The application can consume a separate `data/df11_recovery_manifest.json`
without changing the initial manifest. It was initially empty until the user reported successful uploads and supplied
the actual batch manifest, avoiding URLs for absent or unuploaded images. The
website and bot use the existing shared `app.catalog`/API face logic.
The source pack, selection and output copies remain independent, and no tool
changes an existing hosted image. This does not address all 4,759 initially
unmapped players, nor does it promise perfect matching.

See `planning/Recovery-Faces-Windows.md` for Windows commands and safety rules.

## Recovery batch uploaded and activated

The user reported the supplemental upload completed and supplied its
`batch-manifest.json`. It contained all **227** candidate keys (29 in the first
100 current catalog entries; 70 in the first 800), including all eight named
players. The received manifest was checked for duplicate JSON keys, exact
allowed filenames, candidate membership, distinct FM IDs and no overlap with
the 7,179 original keys. It is now the separate
`data/df11_recovery_manifest.json`; the initial manifest remains unchanged.
The app and bot obtain face URLs through the existing catalog/API, so this
mapping is active when the updated backend is deployed/restarted. Upload
completion is based on the user's report; individual remote files, identity,
image content and live Discord/production rendering have not been independently
verified. The 204 metadata-corroborated entries in particular remain
unverified; other missing players still require further investigation.
