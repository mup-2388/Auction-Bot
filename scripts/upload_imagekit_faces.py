"""Validate a DF11 batch and upload it to ImageKit without overwriting files.

Private API key is read interactively, sent only to ImageKit, and never logged.
This publishes images; confirm identity and public-hosting permission first.
"""
import argparse
import base64
import csv
import getpass
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlsplit

UPLOAD_URL = 'https://upload.imagekit.io/api/v1/files/upload'
FOLDER = '/auction-bot-faces'
BATCH_SIZE = 7179
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def endpoint_url(value):
    value = value.strip().rstrip('/')
    p = urlsplit(value)
    if (p.scheme != 'https' or p.netloc != 'ik.imagekit.io' or p.query or p.fragment
            or not re.fullmatch(r'/[A-Za-z0-9_-]+', p.path)):
        raise ValueError('Use the public ImageKit URL endpoint, e.g. https://ik.imagekit.io/your_id (no folder or keys)')
    return value


def preflight(mapping_path, images, manifest_path, supplemental=False, icons=False):
    """Validate an exact batch; the original batch remains fixed at 7,179."""
    images = Path(images)
    if not images.is_dir() or images.is_symlink():
        raise ValueError('Images folder must be an existing non-symlink directory')
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    if supplemental and icons:
        raise ValueError('Choose either current-player recovery or a separate icon batch')
    if not isinstance(manifest, dict) or (not supplemental and not icons and len(manifest) != BATCH_SIZE):
        raise ValueError('Expected the 7,179-player first-batch manifest')
    if supplemental and not 1 <= len(manifest) <= 5000:
        raise ValueError('Supplemental manifest must contain 1–5,000 players')
    if icons and not 1 <= len(manifest) <= 399:
        raise ValueError('Icon manifest must contain 1–399 icons')
    kind = 'icon' if icons else 'current'
    entries = {}
    with Path(mapping_path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not {'catalog_key', 'object_key', 'selection', 'bytes'}.issubset(reader.fieldnames or []):
            raise ValueError('Mapping CSV is missing required columns')
        for row in reader:
            key, filename = row['catalog_key'], row['object_key']
            if not re.fullmatch(rf'{kind}:[0-9]+', key) or filename != f"{kind}-{key.split(':', 1)[1]}.png":
                raise ValueError(f'Unexpected key or PNG filename: {key}')
            if key in entries or manifest.get(key) != filename:
                raise ValueError(f'Duplicate or manifest mismatch: {key}')
            if row['selection'] not in ('likely_unverified', 'manual_approved'):
                raise ValueError(f'Unexpected selection: {key}')
            try: size = int(row['bytes'])
            except ValueError: raise ValueError(f'Invalid file size: {key}') from None
            file = images / filename
            if size <= 0 or size > 25_000_000 or file.is_symlink() or not file.is_file() or file.stat().st_size != size:
                raise ValueError(f'Missing, linked, oversized or size-mismatched image: {filename}')
            with file.open('rb') as image:
                if image.read(8) != PNG_SIGNATURE:
                    raise ValueError(f'Not a PNG: {filename}')
            entries[key] = filename
    if entries != manifest:
        raise ValueError('Mapping does not exactly match the batch manifest')
    names = set(entries.values())
    if len(names) != len(entries) or {p.name for p in images.iterdir()} != names:
        raise ValueError('Images folder has duplicate, missing or unexpected files')
    return sorted(names)


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def multipart(filename, content, folder=FOLDER):
    boundary = 'auctionbot-' + uuid.uuid4().hex
    parts = []
    for name, value in [('fileName', filename), ('folder', folder),
                        ('useUniqueFileName', 'false'), ('overwriteFile', 'false'),
                        ('isPrivateFile', 'false'), ('isPublished', 'true')]:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: image/png\r\n\r\n'.encode() + content + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    return b''.join(parts), boundary


def upload_file(filename, content, key, endpoint, opener=None, folder=FOLDER):
    body, boundary = multipart(filename, content, folder)
    auth = base64.b64encode((key + ':').encode()).decode()
    req = urllib.request.Request(UPLOAD_URL, data=body, method='POST', headers={
        'Authorization': 'Basic ' + auth, 'Accept': 'application/json',
        'Content-Type': 'multipart/form-data; boundary=' + boundary})
    opener = opener or urllib.request.build_opener(NoRedirect())
    for attempt in range(4):
        try:
            with opener.open(req, timeout=60) as response:
                try:
                    result = json.loads(response.read(65536))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    raise RuntimeError(f'Upload response for {filename} was invalid. Stop and check ImageKit before retrying.') from None
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 3:
                try: delay = max(1, min(60, int(exc.headers.get('X-RateLimit-Reset', '2000')) / 1000))
                except ValueError: delay = 2
                print(f'Rate limited; waiting {delay:g}s.', flush=True)
                time.sleep(delay)
                continue
            raise RuntimeError(f'Upload did not complete for {filename} (HTTP {exc.code}); stopped without overwriting. Check ImageKit before retrying; the file may already exist.') from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RuntimeError(f'Upload outcome for {filename} is unknown due to a connection error. Stop and check ImageKit before retrying.') from None
    expected = endpoint + folder + '/' + filename
    if result.get('filePath') != folder + '/' + filename or result.get('url') != expected or not result.get('fileId'):
        raise RuntimeError(f'Unexpected upload response for {filename}. Stop and check ImageKit before retrying.')
    return result


def load_log(log, endpoint, manifest_hash, folder=FOLDER, icons=False):
    """Read an append-only audit ledger. Never treat an unlogged file as uploaded."""
    if not log.exists(): return {}
    if log.is_symlink() or not log.is_file(): raise ValueError('Log must be a regular file')
    with log.open(encoding='utf-8') as f:
        rows = [json.loads(line) for line in f]
    if not rows or rows[0] != {'schema': 1, 'endpoint': endpoint, 'manifest_sha256': manifest_hash, 'folder': folder}:
        raise ValueError('Upload log belongs to a different endpoint, folder or manifest')
    done = {}
    kind = 'icon' if icons else 'current'
    for row in rows[1:]:
        if not isinstance(row, dict) or not re.fullmatch(rf'{kind}-[0-9]+\.png', row.get('file', '')) or not re.fullmatch(r'[a-f0-9]{64}', row.get('sha256', '')) or row['file'] in done:
            raise ValueError('Invalid or duplicate upload log entry')
        done[row['file']] = row['sha256']
    return done


def append_log(log, row, mode='a'):
    with log.open(mode, encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(row, ensure_ascii=True) + '\n')
        f.flush()
        os.fsync(f.fileno())


def run(args):
    endpoint = endpoint_url(args.endpoint)
    folder = getattr(args, 'folder', FOLDER)
    if not re.fullmatch(r'/[a-zA-Z0-9_-]+', folder):
        raise ValueError('Folder must be one simple path, such as /auction-bot-cutouts')
    icons = getattr(args, 'icons', False)
    if icons and folder != '/auction-bot-icons':
        raise ValueError('Icon batches must use the separate /auction-bot-icons folder')
    names = preflight(args.mapping, args.images, args.manifest,
                      supplemental=getattr(args, 'supplemental', False), icons=icons)
    images = Path(args.images).resolve()
    log = Path(args.log).absolute()
    resolved_log = log.resolve()
    if resolved_log == images or images in resolved_log.parents:
        raise ValueError('Upload log must be outside the images folder')
    manifest_hash = file_hash(Path(args.manifest))
    done = load_log(log, endpoint, manifest_hash, folder, icons=icons)
    if not set(done).issubset(names): raise ValueError('Log contains files outside the manifest')
    for filename, digest in done.items():
        if file_hash(images / filename) != digest:
            raise ValueError(f'Locally modified image already in upload log: {filename}')
    if args.file and args.file not in names: raise ValueError('Requested file is not in this batch')
    todo = [x for x in names if x not in done and (not args.file or args.file == x)]
    print(f'Validated {len(names):,} images; {len(done):,} logged previously; {len(todo):,} selected for this run.')
    print('Public destination: ' + endpoint + folder + '/')
    if args.dry_run:
        print('Dry run only. No key requested; no uploads.')
        return
    if not args.confirm_public_upload:
        raise ValueError('Public upload requires --confirm-public-upload after you check rights and identities')
    if not todo:
        print('Nothing to upload.')
        return
    secret = getpass.getpass('ImageKit PRIVATE key (input hidden; never share it): ').strip()
    if not secret or ':' in secret or '\n' in secret or '\r' in secret:
        raise ValueError('Invalid private key')
    if not log.exists():
        append_log(log, {'schema': 1, 'endpoint': endpoint, 'manifest_sha256': manifest_hash, 'folder': folder}, 'x')
    for i, filename in enumerate(todo, 1):
        content = (images / filename).read_bytes()
        result = upload_file(filename, content, secret, endpoint, folder=folder)
        append_log(log, {'file': filename, 'sha256': hashlib.sha256(content).hexdigest(), 'file_id': result['fileId']})
        if i == 1 or i == len(todo) or i % 50 == 0:
            print(f'Uploaded {i:,}/{len(todo):,}: {filename}', flush=True)
    print('Done. Public example: ' + endpoint + folder + '/' + todo[0])
    print('Upload log: ' + str(log))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mapping', required=True)
    parser.add_argument('--images', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--endpoint', required=True, help='Public ImageKit URL endpoint (without folder)')
    parser.add_argument('--log', required=True, help='Local JSONL upload ledger, outside images folder')
    parser.add_argument('--folder', default=FOLDER, help='ImageKit destination folder (default /auction-bot-faces)')
    parser.add_argument('--file', help='Upload/test exactly one mapped filename')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--confirm-public-upload', action='store_true')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--supplemental', action='store_true', help='Explicitly validate a separate smaller current-player recovery batch')
    group.add_argument('--icons', action='store_true', help='Explicitly validate an icon batch in its separate folder')
    args = parser.parse_args()
    try: run(args)
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print('Stopped: ' + str(exc), file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print('\nInterrupted. If a file was in flight, check ImageKit before retrying.', file=sys.stderr)
        sys.exit(130)


if __name__ == '__main__': main()
