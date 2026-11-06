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

## Pack sample and author list

User supplied a ZIP containing twelve portraits and two pack XML configs. The
config files contain no player names. The `Players/config.xml` records only
150 IDs (2002043284–2002043433); `Managers/config.xml` records four groups of
15, 2002042489–2503, 2804–2818, 3119–3133, and 3434–3448. It is therefore
not safe to treat all IDs as one uninterrupted player sequence.

The creator announced a names list here:
https://steamcommunity.com/sharedfiles/filedetails/?l=turkish&id=3225008553&tscn=1728223747
https://pastebin.com/FBpmy9vt (raw: https://pastebin.com/raw/FBpmy9vt).
It contains a separate `NEW PLAYERS` section and a `PLAYERS` section, not an
explicit name-to-ID table. The first 300 names in the `PLAYERS` section, paired
in order with 2002042189–2002042488, give plausible matches against the 12
supplied samples from that block; examples include the sample at 2002042418
paired with Marius Trésor, 2002042438 with José Antonio Camacho, and
2002042459 with George Weah. These are **sequence inferences**, not direct
assertions in the source, and were visually compared as a sanity check only.
The unrelated Scribd list in the section above is inconsistent with the local
portraits and must not be used.

The creator's October 2024 list and this pack may not be the same revision.
Further blocks need checks against pack images and version boundaries, and a
few matching pictures do not prove every mapping. Matching by normalized name
alone is unsafe: the first 300 list contains Brazilian attacking player Pepe,
whereas the icon catalog's Pepe is the Portuguese centre-back. Disambiguation
using country, role and identity evidence is required. Do not activate any
mapping yet; no icons have been copied, converted or uploaded.

## User clarification on folders

The user clarified they did **not** merge across FM versions. They merged
subfolders within FM24, and report another copy with the original player-range
folders (e.g. `Players 0001-0150` through `Players 1050-1200`) under
`D:\FacePack\icons\graphics\00_DF11 FM24 LOTBG`. The earlier sample came from
the merged `icons\FM24\graphics` path; that sample does not establish what is
in the separate original-layout copy. A redownload is unnecessary if that copy
is intact. Inspect its folder/file inventory, per-folder configs and samples
across ranges before concluding that the author list's inferred ordering
applies to the whole pack. Never modify either copy.

## Original-layout evidence and review-only report

The supplied `LOTBG-original-check.zip` (SHA-256
`bd0c6aacee08c35bc94e6fe959e5b291736d35cbdacdb08ac79316e6a3368a7c`)
contains eight player configs, each with 150 distinct player IDs. Together
they cover 1,200 IDs in four 300-player ranges: 2002042189–2488,
2002042504–2803, 2002042819–3118, and 2002043134–3433. The gaps and
following range are manager IDs. The creator list's `PLAYERS` section has
1,200 names; its separate later `NEW PLAYERS` section has 150. Pairing the
1,200 PLAYERS names with sorted player IDs produces plausible matches in sample
portraits across all ranges, including Pelé, Maradona, Zidane, Bergkamp,
Mbappé, Haaland, and Verratti. This is **evidence of an ordering, not an
explicit name-to-ID mapping or verification of every portrait**; count and
sparse visual checks cannot rule out individual shifts or namesakes.

`scripts/report_lotbg_candidates.py` reconstructs the inference directly from
the diagnostic ZIP, validating all player-config IDs and section counts. It
compares all 399 icons using normalized exact names plus 13 narrow curated
aliases. It excludes the known false match for Portuguese centre-back Pepe:
the creator's Pepe is a different Brazilian player. It reports 258 unverified
candidates (245 exact-name and 13 alias), 140 unmatched, and one excluded.
This is a review list, not an image manifest or an upload/activation list.
Additional namesakes and misaligned individual portraits may exist; unmatched
means only no match with these rules and evidence. Any later workflow needs
independent identity corroboration, review for shifts and duplicates, and a
separate icon output path, upload ledger and manifest. Neither pack was
modified; no icons were uploaded or enabled. The report ZIP was shared via
Drive ID `16CaVBsJ4PPWHetSigv8z6369-bIojF82`.

## Local cutout tests — not approved for bulk use

Four test portraits were cropped to `(20, 20, 240, 290)` from the 260×310
framed images. `rembg` u2netp and silueta both removed almost all of Pelé's
white shirt. `isnet-general-use` retained more of the shirt, but left it
partially transparent; other three examples looked more promising. This is a
small sample, not a quality guarantee. Do not blindly bulk-convert these
portraits or publish the damaged result. The original assets were untouched.
The isnet preview is on Drive ID `1YcVTB0r_i6gXWHtKJTSixM8UY4l1EQc4`.

For the local isnet test, the model was obtained from npm package
`isnet-background-removal@1.0.2`; its extracted ONNX MD5
`fc16ebd8b0c10d971d3513d564d01e29` matches the checksum in rembg's
`isnet-general-use` session. Model research points to upstream IS-Net / DIS,
Apache-2.0: https://github.com/xuebinqin/DIS . Model weights were not added to
the repository. A different, smaller npm general model was explored but does
not match the official rembg checksum; it is not proposed for the pipeline.

## MODNet trial and review collection

The user rejected the previous cutout quality because shirts disappeared. Do
not use u2netp, silueta, or the prior isnet results for bulk icon conversion.
A new local trial used the MODNet photographic portrait matting ONNX model,
with RGB normalized to [-1,1], 512×512 inference, a resized alpha mask, and
the same `(20,20,240,290)` crop. Pelé's shirt was retained in this trial.
All 23 supplied images were tested and inspected together; some edges still
have halos, and this small sample does not prove acceptable quality for every
portrait. The 23-portrait preview includes portraits not in the FL26 icon
catalog and makes no identity claims. No bulk conversion, upload or activation
has been performed, and neither source pack was modified.

The trial ONNX file was assembled from the three shards of
`@rmbg/model-modnet@0.0.1` on npm, SHA-256
`07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9`.
That hash matches independently published references for the photographic
portrait matting ONNX, including https://huggingface.co/DavG25/modnet-pretrained-models
and the https://github.com/Zeyi-Lin/HivisionIDPhotos release referenced by
https://aur.archlinux.org/cgit/aur.git/tree/PKGBUILD?h=hivision-id-photos-modnet .
Upstream MODNet states its code, models and demos are Apache-2.0:
https://github.com/ZHKKKe/MODNet . No model weights are committed. The
quantized `sts-rmbg-modnet@1.0.0` variant produced severe holes in several
black-and-white samples and must not be substituted for the tested model.

`scripts/collect_lotbg_review.py` packages only the candidate source PNGs in a
new ZIP for identity and quality investigation. It validates the exact CSV
hash, all eight original config ranges and unique ID keys, skips absent or
invalid-size PNGs, disallows paths outside the pack via image symlinks, will
not write within the pack or overwrite an existing file, and records hashes and
skips. It performs no conversion and no upload. The CSV is an unverified
review list, not a deployment manifest. The collector has been tested with
synthetic files and with the 23 provided sample images in a temporary copy;
Windows execution and the complete original pack have not been verified here.

Drive artifacts: four-sample preview ID `17HyoiOEr05ykL3dKDaQZDXRc216zhIYj`,
23-sample preview ID `1hJXt9gLVf5E2aArbzTgBGpKS8-lkgmTI`, four trial PNGs ZIP
ID `1krY_VCayBpcgWc_Q5XG02r-kZRhkTd6_`, and candidate review toolkit ZIP ID
`19syd6NITopdsH1DgFQMwhE04P__gU6u5`. Review ZIP collection is optional and
requires the user's local execution and upload; do not assume it exists.

## 258-image review from Windows

The user supplied `LOTBG-icon-review-images.zip` via Drive, ID
`1B9maYSqdkepQUgFhI_aijXIA7vYQi621`, 22,714,656 bytes, SHA-256
`566aab8b9a7183a212299da21b05e2f10b022b74f13e7ea523d05502171d6f9d`.
It contains all 258 candidate source PNGs, with no skipped files. The manifest
and all 258 PNG hashes matched the toolkit's exact candidate CSV; all images
are 260×310. No unrelated Drive files were inspected.

The original and MODNet output for each of the 258 candidates were inspected
in nine side-by-side contact sheets. Many portraits are consistent with the
inferred names and relevant kits; for example Pelé, Maradona, Cruijff,
Ronaldinho, Zidane and Bergkamp appear consistent. This broader review gives
more support to the sequence inference but **is not an independent identity
verification for all 258**. In particular, it is still possible for a few
namesakes, individual sequence shifts or unfamiliar portraits to be wrong.
No wholesale activation or claim that all 258 identities are verified is
warranted. A couple of ambiguous-looking examples were checked against
independently labelled photos: young Ricardo Carvalho at Porto and young Fabien
Barthez (with hair). These checks are sanity checks, not bulk verification.

All 258 samples were processed locally with the exact full-precision MODNet
model from the earlier trial; the same script output byte-for-byte matched the
exploratory run. No original was modified and no icon uploaded or activated.
The shirt, central face and top-border alpha heuristics raised zero flags, but
are **not** a guarantee of image quality: threshold checks can miss partial
shirt loss, halos and other edge failures. Contact sheets show some halos and
were visually reviewed at thumbnail size; finer artifacts may remain. A
review-only report with all nine sheets was uploaded to Drive, ID
`1VO-tdf5hJ1gVCvfj4_x0Y5_RkI5AhyWM`. The report is optional for the user;
there is no expectation that they manually check all images.

`scripts/preview_lotbg_cutouts.py` reproduces the local trial from the
candidate CSV, collection ZIP, and separately obtained pinned model. It checks
all source hashes and exact member names, model SHA-256, source dimensions and
output isolation; writes only to a new review directory; and never makes an
upload or activation manifest. Its simple alpha flags are warnings only. The
actual Windows command has not yet been tested on the user's machine. Its
outputs and the full source ZIP are not stored in Git.

A preliminary unmatched-name review suggests another ten *possible* aliases:
Jimmy Hasselbaink → Jimmy Floyd Hasselbaink (`2002043380`), Júlio César (Brazil
GK) → Júlio César Soares (`2002042956`), Kakhaber Kaladze → Kakha Kaladze
(`2002043404`), Andrey Arshavin → Andrei Arshavin (`2002043415`), K. Huntelaar
→ Klaas-Jan Huntelaar (`2002043423`), Matt Le Tissier → Matthew Le Tissier
(`2002043208`), Freddie Ljungberg → Fredrik Ljungberg (`2002043400`), Nuno
Maniche → Maniche (`2002043408`), Dida (Brazil GK) → Nélson Dida
(`2002043386`), and Eidur Gudjohnsen → Eiður Guðjohnsen (`2002043234`). These
are new name/sequence hypotheses only: their portraits were not in the
258-image ZIP and have not been inspected. Do not quietly join them, confuse
Nélson Dida with Edivaldo Dida, or interpret this as ten additional hosted or
verified faces. Other fuzzy matches can be entirely different people.

## Local staging and separate integration prepared

A reproducible offline processing and staging workflow is now prepared (see
`planning/LOTBG-Cutouts-Windows.md`). It obtains the same pinned MODNet model
from an integrity-checked npm archive, rechecks the complete source ZIP against
the pinned report, creates review cutouts in a new directory, then stages
unflagged candidate copies under catalog-specific `icon-*.png` names in another
new directory. Source and converted image hashes, existing output protection,
separate paths, and simple warning flags are validated. It is non-destructive
and never automatically uploads. All 258 were successfully staged and a
separate icon uploader dry run passed in the isolated agent environment;
Windows execution and real ImageKit upload remain unverified.

The uploader now has an explicit `--icons` mode locked to
`/auction-bot-icons`, with a separate icon-name ledger and the existing
no-overwrite behavior. An empty `data/lotbg_icon_manifest.json` and independent
`ICON_FACE_PUBLIC_BASE_URL` are wired into the catalog, keeping existing
current-player images unchanged. An empty manifest means no icons have been
activated. Actual ImageKit receipt and adequate identity evidence are required
before adding entries. Staged matches are `likely_unverified`, not proof of
258 correct identities. The images remain local to the agent and the Windows
batch still needs user execution; neither icon uploads nor real production
integration have occurred. The small processing toolkit (no model weights or
portraits) was placed in Drive root as ID `1IPkPA_S8347dqOWfNlCJlRHPrTa0QU07`.

## User-reported upload and selective activation

The user reported that the dedicated icon upload command finished. The local
preparation reported all 258 files staged and zero basic QC flags; the uploader
command was for `/auction-bot-icons` with a new icon-only ledger and no
overwrite. The 258-entry manifest used here was **reconstructed from the same
candidate report and no-flag staging result**, not received from the user's
machine, and is not a remote-upload receipt. Upload success is based on the
user's report. A tool attempt to retrieve one public PNG returned HTTP 500 in
the sandbox; this does not establish whether ImageKit is serving it. Remote
file delivery and live Discord/production rendering have not been verified.

After inspecting the 258 supplied original and trial-cutout contact sheets,
215 entries with stronger recognizable visual/name/sequence plausibility were
selected for the application's separate icon manifest. They are recorded in
`data/lotbg_icon_reviewed.json`, including catalog key, inferred source ID,
source image SHA-256 and name-match method. These are **not** individually
verified identities or an authoritative ID list; mistaken identities remain
possible. The other 43 uploaded candidates remain inactive pending further
identity review. A further 141 of the 399 catalog icons were outside the
original 258-candidate batch (including the excluded Portuguese Pepe); they
are not activated. Potential additional aliases are noted above, not mapped.

`data/lotbg_icon_manifest.json` now has 215 `icon:<PES ID>` to
`icon-<PES ID>.png` entries. The catalog validates every entry against the
curated review evidence, preserves the separate icon base and never falls back
to the current-player original folder for icons. The checked mapping is
reproducible with `scripts/build_lotbg_icon_manifest.py` using the user's
review ZIP, the pinned report CSV and the reconstructed 258-file batch
manifest. This verifies consistency and source hashes, **not the remote
upload or individual identity**. The website and the Discord player embed
consume the same catalog/API URL; local API and mocked-CDN UI tests are
separate from a live Discord or ImageKit check.
