# LOTBG icons: separate Windows preparation

The supplied review ZIP includes 258 inferred candidate portraits. These are
NOT individually identity-verified; the creator's list has no IDs. This process
creates local cutouts and an upload-ready *candidate* batch, not proof that all
258 identities are correct or safe to activate. The user should not have to
manually review all 258; the remaining identity checks are our responsibility.
An image can also have imperfect edges or hidden damage even when no automatic
quality warning is raised. This creates no ImageKit uploads and never changes
the original or merged facepacks, existing current-player images, or ledgers.

These instructions use the user's previously installed background-removal venv
and the already created `D:\FacePack\LOTBG-icon-review-images.zip`. Download
the `LOTBG-icon-processing-tools.zip` toolkit to Downloads. It contains the
pinned candidate CSV, processing scripts and the matching FL26 icon catalog.
Extract it into a new folder; never overwrite an existing tools folder.

```powershell
$t = 'D:\FacePack\LOTBG-icon-processing-tools'
if (Test-Path -LiteralPath $t) { throw 'Tools folder already exists; stop and ask for help.' }
Expand-Archive -LiteralPath "$HOME\Downloads\LOTBG-icon-processing-tools.zip" -DestinationPath $t
$py = 'D:\FacePack\ImageKit-cutout-tools\venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $py)) { throw 'Existing background-removal Python was not found.' }
```

Download the full-precision model (~25 MB) to a **new** file; the downloader
verifies both the npm package SHA-512 and the assembled ONNX SHA-256. It will
not replace an existing file. This is MODNet's photographic model, not the
quantized model that failed on black-and-white photos. Source package:
`@rmbg/model-modnet@0.0.1`. The ONNX hash is
`07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9`.
Upstream MODNet: https://github.com/ZHKKKe/MODNet (Apache-2.0).

```powershell
& $py "$t\scripts\download_lotbg_model.py" --out 'D:\FacePack\LOTBG-modnet.onnx'
if ($LASTEXITCODE -ne 0) { throw 'Model download failed; stop and ask for help.' }
& $py "$t\scripts\preview_lotbg_cutouts.py" --review-zip 'D:\FacePack\LOTBG-icon-review-images.zip' --candidates "$t\candidates.csv" --model 'D:\FacePack\LOTBG-modnet.onnx' --out 'D:\FacePack\LOTBG-cutout-review'
if ($LASTEXITCODE -ne 0) { throw 'Cutout generation failed; stop and ask for help.' }
& $py "$t\scripts\prepare_lotbg_upload.py" --review-zip 'D:\FacePack\LOTBG-icon-review-images.zip' --candidates "$t\candidates.csv" --review-dir 'D:\FacePack\LOTBG-cutout-review' --catalog "$t\data\icons_fl26.json" --out 'D:\FacePack\LOTBG-icon-batch'
if ($LASTEXITCODE -ne 0) { throw 'Batch staging failed; stop and ask for help.' }
```

The exact output directory must not already exist. It contains `images`,
`mapping.csv`, `batch-manifest.json`, and `flagged.json`. Basic QC warnings
exclude affected cutouts from the batch, but zero flags is not a guarantee of
quality. If anything fails, stop; do not delete any pack, previous batch, or
ledger. A partial NEW output may need inspection before retrying.

## Only after identity review and explicit authorization for public upload

An actual ImageKit upload is public. It is NOT needed to make the cutouts.
The preflight must be run before uploading; both commands use the dedicated
icon folder and a new, independent icon ledger. Do not reuse any current-player
ledger. Never paste the private key in chat. The uploader requests it locally
with hidden input and uses `overwriteFile=false`. If a file is in flight when
an error happens, its upload outcome can be unknown: stop and check it before
retrying. Do not force a collision or edit the ledger. The following is for
later use, not permission to publish unverified names:

```powershell
& $py "$t\scripts\upload_imagekit_faces.py" --icons --mapping 'D:\FacePack\LOTBG-icon-batch\mapping.csv' --images 'D:\FacePack\LOTBG-icon-batch\images' --manifest 'D:\FacePack\LOTBG-icon-batch\batch-manifest.json' --endpoint 'https://ik.imagekit.io/Mumu' --folder /auction-bot-icons --log 'D:\FacePack\imagekit-icon-uploads.jsonl' --dry-run
```

Only when the actual intended subset has been approved and the dry run passes,
repeat it with `--confirm-public-upload` instead of `--dry-run`. The complete
and actually uploaded subset must be verified before the separate
`data/lotbg_icon_manifest.json` is populated. Until then the icon manifest
stays empty; no website or bot references the new files. This workflow is
implemented and tested on the agent's isolated Linux environment; the Windows
commands have not yet been run on the user's machine.
