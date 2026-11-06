#!/usr/bin/env python3
"""Download the pinned, full-precision MODNet model for local LOTBG trials.

One public npm package is fetched; only the three named model shards are read.
The package and assembled ONNX are hash-checked. Never overwrite an old model.
"""
import argparse
import base64
import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

URL = 'https://registry.npmjs.org/@rmbg/model-modnet/-/model-modnet-0.0.1.tgz'
PACKAGE_SHA512 = '9Y2n+ARbUhujDskOXorhaYhFJaaXUWIkkEWD3K5feolzwX5I7Df0hjBCs705e1b6Fxk1bIWGjcohCfQaXjFK8Q=='
MODEL_SHA256 = '07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9'
MAX_DOWNLOAD = 32_000_000
MODEL_SIZE = 25_888_640


def run(out, fetch=None):
    out = Path(out)
    if out.is_symlink() or out.exists() or not out.parent.is_dir():
        raise ValueError('Output must be a new file in an existing directory')
    if fetch is None:
        def fetch():
            with urllib.request.urlopen(URL, timeout=120) as response:
                return response.read(MAX_DOWNLOAD + 1)
    data = fetch()
    if len(data) > MAX_DOWNLOAD or base64.b64encode(hashlib.sha512(data).digest()).decode() != PACKAGE_SHA512:
        raise ValueError('Downloaded package integrity check failed')
    shards = []
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tf:
        for i in range(1, 4):
            name = f'package/modnet-{i}.onnx'
            matches = [m for m in tf.getmembers() if m.name == name]
            if len(matches) != 1 or not matches[0].isfile() or not 1 <= matches[0].size <= MODEL_SIZE:
                raise ValueError('Unexpected model package contents')
            shards.append(tf.extractfile(matches[0]).read())
    model = b''.join(shards)
    if len(model) != MODEL_SIZE or hashlib.sha256(model).hexdigest() != MODEL_SHA256:
        raise ValueError('Model SHA-256 mismatch')
    with out.open('xb') as f:
        f.write(model)
    print(f'Saved verified MODNet model to {out}; no source images touched.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        run(args.out)
    except (OSError, ValueError, tarfile.TarError) as exc:
        print(f'Stopped: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
