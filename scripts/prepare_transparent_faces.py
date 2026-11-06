"""Make resumable transparent PNG copies of a validated DF11 selection.

No upload and no changes to the original facepack, input images, or ImageKit.
Install rembg[cpu] and Pillow in a separate virtual environment first.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import upload_imagekit_faces as uploader

MODEL = 'u2netp'


def related(a, b):
    return a == b or a in b.parents or b in a.parents


def read_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        fields = reader.fieldnames
    if not fields or 'bytes' not in fields: raise ValueError('Invalid mapping')
    return fields, rows


def setup_output(out, header):
    if out.is_symlink(): raise ValueError('Output cannot be a symlink')
    if not out.exists():
        out.mkdir(parents=True, exist_ok=False)
        (out/'images').mkdir()
        with (out/'conversion.json').open('x', encoding='utf-8', newline='\n') as f:
            json.dump(header, f, indent=2); f.write('\n')
    if not out.is_dir() or not (out/'images').is_dir() or (out/'images').is_symlink():
        raise ValueError('Invalid output directory; do not delete anything, report the error')
    state = out/'conversion.json'
    if state.is_symlink() or not state.is_file() or json.loads(state.read_text(encoding='utf-8')) != header:
        raise ValueError('Output was not created for these exact inputs and model; use a new folder')


def read_progress(log, names):
    if not log.exists(): return {}
    if log.is_symlink() or not log.is_file(): raise ValueError('Conversion log must be a regular file')
    done = {}
    with log.open(encoding='utf-8') as f:
        for line in f:
            row = json.loads(line)
            name = row.get('file')
            if (name not in names or name in done or not isinstance(row.get('source_sha256'), str)
                    or not isinstance(row.get('output_sha256'), str) or not isinstance(row.get('bytes'), int)):
                raise ValueError('Invalid conversion log; stop and report this error')
            done[name] = row
    return done


def create_mapping(out, mapping, rows, fields):
    """Only produce mapping after every PNG was successfully recorded."""
    result=[]
    for row in rows:
        item=dict(row); item['bytes']=str((out/'images'/row['object_key']).stat().st_size); result.append(item)
    target=out/'mapping.csv'
    if target.exists():
        if target.is_symlink(): raise ValueError('Output mapping cannot be a symlink')
        existing_fields, existing=read_rows(target)
        if existing_fields != fields or existing != result:
            raise ValueError('Existing output mapping is different or incomplete; stop and report this error')
        return
    with target.open('x', encoding='utf-8-sig', newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(result)
        f.flush();os.fsync(f.fileno())


def run(args, session_factory=None, remove_func=None):
    mapping=Path(args.mapping).resolve(); images=Path(args.images).resolve(); manifest=Path(args.manifest).resolve()
    out=Path(args.out).absolute()
    if out.is_symlink(): raise ValueError('Output cannot be a symlink')
    out=out.resolve()
    if any(related(out, p) for p in (images, mapping, manifest)):
        raise ValueError('Output must be a separate folder, not inside or above any input')
    supplemental=getattr(args,'supplemental',False)
    names=uploader.preflight(mapping,images,manifest,supplemental=supplemental)
    fields,rows=read_rows(mapping)
    header={'schema':1,'source_images':str(images),'mapping_sha256':uploader.file_hash(mapping),
            'manifest_sha256':uploader.file_hash(manifest),'model':MODEL}
    if supplemental: header['supplemental']=True
    setup_output(out,header)
    lock=out/'conversion.lock'
    try:
        with lock.open('x',encoding='utf-8') as f: f.write('Conversion in progress. Do not start a second run.\n')
    except FileExistsError:
        raise ValueError('Conversion lock exists. Do not start another run; report this error if no conversion is running.') from None
    try:
        output=out/'images';log=out/'conversion-progress.jsonl'
        done=read_progress(log,set(names))
        actual={p.name for p in output.iterdir()}
        if actual != set(done):
            raise ValueError('Output contains unlogged or missing files; do not delete them. Stop and report this error.')
        for name,row in done.items():
            dst=output/name;src=images/name
            if dst.is_symlink() or not dst.is_file() or dst.stat().st_size != row['bytes'] or uploader.file_hash(dst)!=row['output_sha256'] or uploader.file_hash(src)!=row['source_sha256']:
                raise ValueError(f'Previously converted file or source changed: {name}')
        todo=[n for n in names if n not in done]
        print(f'Validated {len(names):,} inputs; {len(done):,} converted previously; {len(todo):,} left.',flush=True)
        if todo:
            if session_factory is None or remove_func is None:
                os.environ.setdefault('OMP_NUM_THREADS','2')
                from rembg import new_session, remove
                from PIL import Image
                session_factory=new_session;remove_func=remove
            else:
                from PIL import Image
            print('Loading background-removal model (first run may download it)...',flush=True)
            session=session_factory(MODEL)
            for i,name in enumerate(todo,1):
                src=images/name
                raw=src.read_bytes()
                with Image.open(io.BytesIO(raw)) as image:
                    result=remove_func(image,session=session)
                    if result.size != image.size or 'A' not in result.getbands():
                        raise ValueError(f'Invalid transparent output for {name}')
                    data=io.BytesIO();result.save(data,format='PNG');encoded=data.getvalue()
                dest=output/name
                with dest.open('xb') as f:
                    f.write(encoded);f.flush();os.fsync(f.fileno())
                uploader.append_log(log,{'file':name,'source_sha256':hashlib.sha256(raw).hexdigest(),
                                         'output_sha256':hashlib.sha256(encoded).hexdigest(),'bytes':len(encoded)})
                if i==1 or i%50==0 or i==len(todo):print(f'Converted {i:,}/{len(todo):,}: {name}',flush=True)
        create_mapping(out,mapping,rows,fields)
        uploader.preflight(out/'mapping.csv',output,manifest,supplemental=supplemental)
        total=sum((output/n).stat().st_size for n in names)
        print(f'Completed {len(names):,} transparent copies ({total:,} bytes). Output: {out}')
        print('No images uploaded. Original images and original pack were not changed.')
    finally:
        lock.unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mapping',required=True);parser.add_argument('--images',required=True)
    parser.add_argument('--manifest',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--supplemental',action='store_true',help='Explicitly process a separate recovery batch')
    try: run(parser.parse_args())
    except (ValueError,RuntimeError,OSError,ImportError,json.JSONDecodeError) as exc:
        print('Stopped: '+str(exc),file=sys.stderr);sys.exit(1)
    except KeyboardInterrupt:
        print('\nInterrupted. Rerun the same command to resume; if an unlogged output is reported, stop and ask for help.',file=sys.stderr);sys.exit(130)


if __name__=='__main__':main()
