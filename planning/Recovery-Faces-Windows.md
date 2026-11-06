# Incremental face recovery on Windows

This is a separate batch, not a repeat of the 7,179-image upload. It uses the
existing original mapping as a collision guard, the read-only DF11 pack, and
new local folders and ledger. The candidate list includes independently sourced
FM identities and less certain, metadata-corroborated candidates. Neither the
images nor all identities have been visually verified. Missing/ambiguous files
are skipped. Check public-hosting rights as before; the upload is public.

## Fetch tools

Use a **new** folder; do not overwrite the existing tool folders. Git must
already be authenticated to the private repo. In PowerShell:

```powershell
git clone --single-branch --branch arena/1157bf10-auction-bot https://github.com/mup-2388/Auction-Bot.git "D:\FacePack\AuctionBot-recovery-tools"
```

If this fails or the folder already exists, stop and ask for help rather than
removing the folder. The following commands assume the clone succeeded and the
previously used background-removal virtual environment remains available.

## Select from the local pack

```powershell
$t = 'D:\FacePack\AuctionBot-recovery-tools'
py -3 "$t\scripts\prepare_missing_faces.py" --faces "D:\FacePack\DF11_Classic" --original-mapping "D:\FacePack\DF11-selected\mapping.csv" --out "D:\FacePack\DF11-recovery-selected"
```

This checks all candidates, copies only single matching PNGs, and produces a
new `batch-manifest.json`, `mapping.csv` and `skipped.csv`. It refuses to
reuse a mapped player or FM ID. The selection is still unverified and can
contain incorrect matches; this is not a full recovery. If this step fails, or
there are zero selected, stop; do not run later steps.

## Make separate transparent copies

```powershell
& "D:\FacePack\ImageKit-cutout-tools\venv\Scripts\python.exe" "$t\scripts\prepare_transparent_faces.py" --supplemental --mapping "D:\FacePack\DF11-recovery-selected\mapping.csv" --images "D:\FacePack\DF11-recovery-selected\images" --manifest "D:\FacePack\DF11-recovery-selected\batch-manifest.json" --out "D:\FacePack\DF11-recovery-transparent"
```

The converter is resumable with this exact command. If there is a lock or an
unlogged output, do not delete anything; ask for help. Check representative
images and edges and available ImageKit storage before publishing. The existing
7,179 portraits and ledgers are not touched.

## Validate and upload only the new files

Only once conversion completes, run the dry run:

```powershell
py -3 "$t\scripts\upload_imagekit_faces.py" --supplemental --mapping "D:\FacePack\DF11-recovery-transparent\mapping.csv" --images "D:\FacePack\DF11-recovery-transparent\images" --manifest "D:\FacePack\DF11-recovery-selected\batch-manifest.json" --endpoint "https://ik.imagekit.io/Mumu" --folder /auction-bot-cutouts --log "D:\FacePack\imagekit-recovery-uploads.jsonl" --dry-run
```

Then repeat exactly that command, changing only `--dry-run` to
`--confirm-public-upload`. The private key is requested locally with hidden
input; never send it in chat. The uploader uses `overwriteFile=false`; if an
upload is interrupted with an unknown outcome, check ImageKit and ask for help
before retrying. Never edit the new ledger to force a retry.

After the upload finishes, send the generated
`D:\FacePack\DF11-recovery-selected\batch-manifest.json` and say it completed.
The application must be updated with that actual uploaded subset and restarted
before website and bot will show these new portraits. Do not send the API key
or any ledger. Do not delete the original pack, old batches, or old ledgers.
