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
correct IDs were not established as present or absent in the user's pack. In
particular, the earlier review report capped candidates, so a missing correct
ID from that report does not prove the file is absent.

| Current catalog key | Player | FM UID | Earlier pack check | Identity source |
|---|---|---:|---|---|
| current:110815 | Rodri | 67217524 | present, 67217524.png | https://sortitoutsi.net/football-manager-2026/person/67217524/rodri |
| current:110626 | Ousmane Dembélé | 85140178 | present, 85140178.png | https://sortitoutsi.net/football-manager-2026/person/85140178/ousmane-dembele |
| current:110644 | Raphinha | 19242277 | present, 19242277.png | https://sortitoutsi.net/football-manager-2023/person/19242277/raphinha |
| current:111207 | Gabriel Magalhães (Arsenal) | 19242094 | unknown | https://sortitoutsi.net/football-manager-2022/person/19242094/gabriel-gabriel-dos-santos-magalhaes |
| current:57353 | Daniel Carvajal | 67139735 | unknown | https://sortitoutsi.net/football-manager-2024/person/67139735/dani-carvajal |
| current:133157 | Pedri | 67293495 | present, 67293495.png | https://sortitoutsi.net/football-manager-2024/person/67293495/pedri |
| current:135067 | Vitinha (PSG) | 83174762 | unknown | https://sortitoutsi.net/football-manager-2026/person/83174762/vitinha |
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
