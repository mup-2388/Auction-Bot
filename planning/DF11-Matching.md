# DF11 metadata matching: combined scan

This records a **metadata-only** run on 4 November 2026; no portraits were available, copied or uploaded. The complete 2023 Spanish player list was supplied via its owner-approved Drive connection. The temporary download was read only; the Drive file was not changed. It contained 461,349 valid records and 461,349 distinct IDs. Its SHA-256 was `5646a0c36463e05645abe819998a656821a2c76ee3d891bdb758685ebcb78dd6`. GitHub's pinned ZIP SHA-256 was `f6289ec0473f3567455305bc663feca6bc5f1bc92da177e935d21fa9d1053f0a`. The script also used the small sourced priority-reference file in the repository. The dataset and portraits are **not** committed.

| Selection | Players | Likely | Needs review | No candidate |
| --- | ---: | ---: | ---: | ---: |
| Complete catalog | 12,337 | 7,276 | 3,326 | 1,735 |
| Current players | 11,938 | 7,276 | 3,161 | 1,501 |
| Icons | 399 | 0 | 165 | 234 |
| First 800 in the default auto-queue | 800 | 559 | 197 | 44 |
| Top 800 by OVR, current and icons combined | 800 | 311 | 255 | 234 |

Likely means name/nationality evidence passed conservative checks; it is **not** confirmed identity or image availability. Adding a source can reduce the likely count when it reveals a namesake or conflicting evidence. The default auto-queue can be changed by nominations and other auction actions. Some candidate lists are capped at ten ranked entries; the warning shows the full number found. All icons and aliases require review. The complete Drive export is historical: Kylian Mbappé (FM UID 85139014), Lionel Messi (7458500), and Neymar (19024412) are shown with PSG. Club and age fields are not current; the division field also showed questionable data and was not used for matching.

IDs ordinarily identify the FM person independently of their current club, but exact names are not sufficient proof of identity. The Drive file contains a different, Israeli Diego Maradona (42080753), and a 14-year-old Brazilian Thierry Henry (2002042186), not the Argentine and French icons. Independently sourced, review-only candidates for the legends are 2000190 and 9888 respectively; other namesakes also need care. The seed links are references to FM records, not a claim that a corresponding face exists in the selected pack, nor proof of usage rights. Older legends may be absent or pictured as staff later in life. Check every selected identity and photo.

The generated `review.csv`, `candidates.csv`, `scan.json` and `suggestions.json` should stay together. Rerun a full scan with the extracted pack to check availability, or use the report with the pack during `copy`; see the README. No automatic app/R2 integration is included. Confirm the required rights for the intended public use before uploading images.
