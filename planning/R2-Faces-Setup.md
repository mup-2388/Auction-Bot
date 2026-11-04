# Publish the first DF11 current-player batch on R2

The app uses `data/df11_face_manifest.json` (7,179 current players) and
`FACE_PUBLIC_BASE_URL`. Keys are based on stable catalog PES IDs, not names or
FM IDs. All were selected as `likely_unverified`: a file being present does
**not** establish identity or that its photo is correct. Icons and skipped
players are not included. Verify portraits and permission to host/display
these images publicly; DF11's published terms may require explicit permission.
The app displays silhouettes when no base URL or no mapping exists. If R2
returns a broken image, the website uses a silhouette; Discord may omit the
thumbnail. There is no automatic SoFIFA fallback.

## 1. Create the public destination

1. In Cloudflare, enable R2 and create a **new, empty** bucket. Cloudflare may
   require a payment method; check current pricing. Do not use an existing
   bucket containing unrelated files. The 559 MB image batch is below the
   current standard-storage free allowance, but operations and usage above free
   allowances can incur charges.
2. Under the bucket's settings, connect a public **custom domain** for
   production. Alternatively enable the `r2.dev` public development URL for
   testing only; it is rate-limited and not recommended for production. Objects
   under this bucket will be publicly accessible. Don't put credentials or
   private files in the bucket. Copy the **public HTTPS URL** (not the
   `r2.cloudflarestorage.com` S3 API endpoint).
3. Create an R2 API token scoped to **this bucket only**, with Object Read &
   Write permission. Copy the S3 access key ID and secret access key privately.
   Never post them in chat, commit them, or put them in the public bucket.
   Note the Cloudflare account ID / S3 API endpoint separately.

Official docs: https://developers.cloudflare.com/r2/buckets/public-buckets/ ,
https://developers.cloudflare.com/r2/api/s3/tokens/ ,
https://developers.cloudflare.com/r2/pricing/ .

## 2. Verify and upload from Windows

Use the updated repository from the session branch, opened in PowerShell.
Do not overwrite unrelated local changes when updating it. You need the
`D:\FacePack\DF11-selected\mapping.csv` and its `images` folder from the first
copy, not the priority/icon batch.

Install [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
if needed. Run the following validation first. It checks the mapping against
this repo and every local file's name and size, but **does not** verify image
contents or identity. Stop on any error.

```powershell
py -3 scripts\build_r2_face_manifest.py --mapping "D:\FacePack\DF11-selected\mapping.csv" --images "D:\FacePack\DF11-selected\images" --expect data\df11_face_manifest.json
```

Create a dedicated local AWS CLI profile. Enter the R2 S3 credentials in its
prompts, set region to `auto` and output format to `json`. The CLI stores the
credentials in your local AWS profile; protect that file and revoke the token
when no longer needed.

```powershell
aws configure --profile auction-r2
```

Replace the two example values below with your own bucket name and R2 **S3
API endpoint** from Cloudflare. Do not include your secret in these commands.
This uploads into the new bucket's `faces/` prefix; the `images` folder itself
is **not** part of the object key. Run the dry run first and check it lists
7,179 uploads and no unexpected files. There is deliberately no `--delete`.
`sync` can overwrite destination keys, which is why the destination must be new
and empty. Interrupt/re-run the actual command to resume if needed.

```powershell
$bucket = 'YOUR-NEW-BUCKET'
$endpoint = 'https://YOUR-ACCOUNT-ID.r2.cloudflarestorage.com'
aws s3 sync "D:\FacePack\DF11-selected\images" "s3://$bucket/faces/" --profile auction-r2 --endpoint-url $endpoint --no-follow-symlinks --content-type image/png --cache-control "public, max-age=86400" --dryrun
```

After the dry run is correct and rights/identities are checked:

```powershell
aws s3 sync "D:\FacePack\DF11-selected\images" "s3://$bucket/faces/" --profile auction-r2 --endpoint-url $endpoint --no-follow-symlinks --content-type image/png --cache-control "public, max-age=86400"
```

The batch is PNG-only. The command doesn't remove anything from the original
pack or first copy, but publishes each file to the bucket. `sync` exit status
and output matter: investigate errors before continuing. For example, open
`https://YOUR-PUBLIC-URL/faces/current-110718.png` in a browser and verify it
shows the intended person. Test several others too; this is not a substitute
for reviewing all mappings. A public bucket URL is not secret.

## 3. Connect the application

Set the **web backend** environment variable to the public bucket/custom-domain
URL **including** `/faces` (no trailing filename), for example:

```text
FACE_PUBLIC_BASE_URL=https://YOUR-PUBLIC-URL/faces
```

Restart the backend. Local development can set it in `.env` or in the shell
before starting the backend; for deployment set it in the web host's private
configuration. No R2 secret is needed in the application. The website and
Discord bot receive the same absolute public URLs from the backend. The bot
still needs its existing public `API_BASE_URL` when deployed separately.

Verify `/api/players/current-0` returns the URL ending in
`/faces/current-110718.png`, and check the website and a Discord `/player`
embed. Unmapped players/icons remain silhouettes on the website. The legacy
`/api/faces/{pid}` route redirects mapped players to R2 and returns a local
silhouette for unmapped or unconfigured players. A failed public object is
handled by the website's image fallback, not the redirect endpoint. Browser
and Discord caches can delay changes.

Public hosting and Discord require that the image URL be accessible from those
clients. A private R2 bucket or an S3 API endpoint cannot serve these URLs.
