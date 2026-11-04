# Transparent DF11 copies — Windows workflow

The user-approved trial used rembg **u2netp**, locally, on four supplied images.
Results can have imperfect edges; identity matches remain unverified. Verify
permission for modifying and publicly hosting the images. The full batch has
not yet been processed or uploaded.

This workflow reads the existing `DF11-selected` batch and makes new transparent
PNG copies. It does **not** alter the source pack, selected originals or the
original ImageKit folder. The first run downloads the model. Processing speed,
memory and output size depend on the computer and files; allow ample free disk
space and keep the computer awake. A dedicated virtual environment avoids
modifying Python or the website's installed dependencies. Requires Python 3.11+
and internet access to install dependencies and download the model.

## 1. Download the conversion tools

From PowerShell in the local Auction-Bot repository, fetch the current session
branch and extract the scripts, pinned requirements, and manifest into a new
folder (do not overwrite local changes). Use the commit ID provided with the
release instructions. The archive paths are:

- `scripts/prepare_transparent_faces.py`
- `scripts/upload_imagekit_faces.py`
- `requirements-bg-removal.txt`
- `data/df11_face_manifest.json`

## 2. Create the dedicated environment

```powershell
py -3 --version
py -3 -m venv "D:\FacePack\ImageKit-cutout-tools\venv"
& "D:\FacePack\ImageKit-cutout-tools\venv\Scripts\python.exe" -m pip install -r "D:\FacePack\ImageKit-cutout-tools\requirements-bg-removal.txt"
```

## 3. Convert

Requires the existing first-batch `mapping.csv` and its `images` directory.
The destination must be separate from all inputs. The first run creates it;
subsequent runs resume using an append-only progress ledger. The script checks
names, sizes, PNG signatures, input/output hashes, model and manifest. It stops
on unlogged output rather than guessing. **Do not delete or edit** a stopped
run's files or ledger; report errors. Run only one copy at a time.

```powershell
& "D:\FacePack\ImageKit-cutout-tools\venv\Scripts\python.exe" "D:\FacePack\ImageKit-cutout-tools\scripts\prepare_transparent_faces.py" --mapping "D:\FacePack\DF11-selected\mapping.csv" --images "D:\FacePack\DF11-selected\images" --manifest "D:\FacePack\ImageKit-cutout-tools\data\df11_face_manifest.json" --out "D:\FacePack\DF11-transparent"
```

The script reports every 50 images and writes `DF11-transparent\mapping.csv`
only once all images have completed. If you stop it, run the same command to
resume; if an interruption left an unlogged file or lock, stop and ask for
help. Inspect a range of images and their edges before publishing. Some might
need manual editing. Check the reported output size and ImageKit's available
storage before starting the second upload.

## 4. Upload to a separate ImageKit folder

Only after conversion succeeds and the images and hosting rights have been
checked, first run a dry run:

```powershell
$ik = 'https://ik.imagekit.io/Mumu'
py -3 "D:\FacePack\ImageKit-cutout-tools\scripts\upload_imagekit_faces.py" --mapping "D:\FacePack\DF11-transparent\mapping.csv" --images "D:\FacePack\DF11-transparent\images" --manifest "D:\FacePack\ImageKit-cutout-tools\data\df11_face_manifest.json" --endpoint $ik --folder /auction-bot-cutouts --log "D:\FacePack\imagekit-cutout-uploads.jsonl" --dry-run
```

Then upload with the **same command** but replace `--dry-run` with
`--confirm-public-upload`. It prompts locally for the private ImageKit key;
never paste the key into chat or a command line. This is a **new** folder and a
new log; the uploader refuses to overwrite same-name files. On interruptions,
a last in-flight file may have succeeded despite a lost response: inspect the
folder and ask for help before retrying. Never edit/delete a ledger to force a
retry. A successful local ledger is useful evidence, but does not guarantee
that files have not subsequently been removed remotely.

## 5. Verify, switch, and only then clean up

Do not delete `/auction-bot-faces` while uploads are running. After all uploads
complete, verify the actual ImageKit folder, several public URLs, and website
and Discord rendering. The site now defaults to `/auction-bot-cutouts` and temporarily falls back to
`/auction-bot-faces` for unavailable cutouts. Configured environment values
override the default: update any existing `FACE_PUBLIC_BASE_URL` to
`https://ik.imagekit.io/Mumu/auction-bot-cutouts` and restart the backend.
Ensure the new images work first.
Only then, after explicit verification, may the user delete the earlier
`/auction-bot-faces` folder in ImageKit. Deleting cloud content is destructive;
do not delete the new cutout folder, local originals, upload logs, or unrelated
files. Monitor the free plan's storage and bandwidth limits; reuploading all
cutouts alongside the old images temporarily consumes storage for both.
