# Publish the current-player face batch on ImageKit

ImageKit's [Forever Free plan](https://imagekit.io/plans/) lists 3 GB media
storage and 20 GB monthly bandwidth, and says [no credit card is needed](https://imagekit.io/lp/imagekit-forever-free-plan).
Check the plan in your own account. If a monthly limit is exceeded, that
functionality stops; bandwidth resets on the first day of the month. See
[ImageKit pricing details](https://imagekit.io/docs/how-pricing-works).
The first batch is 559,052,280 bytes and fits the storage allowance; actual
bandwidth depends on usage, caching and delivery sizes. Don't assume it will
last through an event without monitoring it. Icons can be considered later.

## Before uploading

The 7,179 images are **likely, unverified** identity matches, not visually
checked photos. Check identities and ensure your permission covers public
hosting and Discord/website display. DF11's published terms may require
explicit permission. The upload makes files publicly accessible. No icons are
included, and neither your source facepack nor your selected local copies are
modified.

The uploader expects `D:\FacePack\DF11-selected\mapping.csv` and its `images`
folder. It verifies the exact mapping, image file names, file sizes and PNG
signatures against the committed manifest, but **not** the person pictured.
It uploads to `/auction-bot-faces` on ImageKit using stable, exact filenames.
It asks for your ImageKit **private key** in a hidden local prompt; never send
that key to chat or put it in the command line. It is not saved by the script.
If the prompt warns it cannot hide input, stop and use a proper terminal.

## Test one image

1. Find the public URL endpoint under ImageKit dashboard → URL Endpoints,
   e.g. `https://ik.imagekit.io/your_id`. The endpoint is public and is not
   a key. Find the private API key under Developer → API Keys, but don't share
   it. The new folder `/auction-bot-faces` should be empty. The script won't
   overwrite files; if a filename already exists, it stops for investigation.
2. Use the updated repository on the session branch. Open PowerShell in its
   root, without overwriting unrelated local work. Set the following shell
   variable to **your** public endpoint (no trailing folder):

```powershell
$ik = 'https://ik.imagekit.io/YOUR_ID'
```

3. Validate the whole batch without uploading or providing a key:

```powershell
py -3 scripts\upload_imagekit_faces.py --mapping "D:\FacePack\DF11-selected\mapping.csv" --images "D:\FacePack\DF11-selected\images" --manifest data\df11_face_manifest.json --endpoint $ik --log "D:\FacePack\imagekit-uploads.jsonl" --file current-110718.png --dry-run
```

4. If validation succeeds and rights/identity are checked, upload just the
   Mbappé image. Paste your private key **only into the hidden local prompt**:

```powershell
py -3 scripts\upload_imagekit_faces.py --mapping "D:\FacePack\DF11-selected\mapping.csv" --images "D:\FacePack\DF11-selected\images" --manifest data\df11_face_manifest.json --endpoint $ik --log "D:\FacePack\imagekit-uploads.jsonl" --file current-110718.png --confirm-public-upload
```

Open the public example URL it prints; check that it is the intended player.
If a path, URL, authorization or upload error appears, stop and investigate.
Do not paste keys or raw credentials into an error report.

## Complete the batch

Once the one-file test works and you are ready to publish the rest, run the
same command without `--file`:

```powershell
py -3 scripts\upload_imagekit_faces.py --mapping "D:\FacePack\DF11-selected\mapping.csv" --images "D:\FacePack\DF11-selected\images" --manifest data\df11_face_manifest.json --endpoint $ik --log "D:\FacePack\imagekit-uploads.jsonl" --confirm-public-upload
```

The local append-only ledger tracks successful uploads and their file hashes;
keep it to resume. It stores no API key. The script checks it is for the same
ImageKit endpoint and manifest before skipping recorded files. Never delete or
edit it to force a retry. An interrupted/failed request might have uploaded a
file before the response was lost: inspect the dashboard and resolve the
uncertain file before trying again. `overwriteFile=false` makes existing-name
collisions fail rather than overwrite, but the script cannot verify the content
of an already-existing remote file. It stops on collisions or HTTP errors.
Uploads are sequential; allow time and keep your computer online.

## Connect the application

The web backend now defaults to this public URL base:

```text
https://ik.imagekit.io/Mumu/auction-bot-cutouts
```

No ImageKit private key belongs in the app. New uploads are available as they
finish; missing cutouts fall back to the original portrait on the website if available, then to a silhouette. To use a
different provider or account, set `FACE_PUBLIC_BASE_URL` in the web backend's
environment and restart it. Set it to `off` to disable remote faces. The legacy
`R2_PUBLIC_BASE_URL` environment variable remains supported when the new
variable is empty. Configured environment variables override the default; update
an existing `FACE_PUBLIC_BASE_URL` that still points at the old folder. Set
`FACE_FALLBACK_BASE_URL=off` to disable the old portrait fallback. The website and Discord bot consume absolute public face
URLs from the backend. Check `/api/players/current-0`, the website and a Discord
`/player` embed. Unmapped players and icons have no mapped portrait. If ImageKit
delivery fails, the website falls back; Discord may omit the thumbnail.

Uploads and backend deployment are separate. The user's batch is still in
progress; this does not verify the identity of images or their hosting rights.

Documentation: [ImageKit upload API](https://imagekit.io/docs/api-reference/upload-file/upload-file)
and [API authentication/rate limits](https://imagekit.io/docs/api-overview).
