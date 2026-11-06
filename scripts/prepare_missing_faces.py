"""Copy an evidence-labelled supplemental selection, without changing the pack.

Writes a NEW independent batch for the converter/uploader. No network activity.
Metadata corroboration is not identity verification; inspect images separately.
"""
import argparse
import csv
import json
import os
import re
import shutil
import sys
from pathlib import Path

import prepare_df11_faces as df

ROOT = Path(__file__).resolve().parent.parent


def run(faces, output, candidates, initial, original_mapping):
    pack=Path(faces).resolve();out=Path(output).absolute()
    if not pack.is_dir() or Path(faces).is_symlink() or out.is_symlink():
        raise ValueError('Use a real extracted facepack and a new output directory')
    out=out.resolve()
    candidates=Path(candidates).resolve();initial=Path(initial).resolve();original_mapping=Path(original_mapping).resolve()
    if any(df.within(out, x) or df.within(x,out) for x in (pack,candidates,initial,original_mapping)):
        raise ValueError('Output must be separate from the pack and input files')
    rows=json.loads(candidates.read_text(encoding='utf-8'))
    old=json.loads(initial.read_text(encoding='utf-8'))
    if not isinstance(rows,list) or not rows or not isinstance(old,dict) or len(old)!=7179:
        raise ValueError('Invalid candidate list or original manifest')
    with original_mapping.open(encoding='utf-8-sig',newline='') as f:
        previous=list(csv.DictReader(f))
    if (len(previous)!=7179 or {r.get('catalog_key'):r.get('object_key') for r in previous}!=old
            or any(not re.fullmatch(r'[0-9]+',r.get('fm_uid','')) for r in previous)
            or len({r['fm_uid'] for r in previous})!=7179):
        raise ValueError('Original mapping does not match the 7,179-player manifest with unique FM IDs')
    original_uids={r['fm_uid'] for r in previous}
    keys=set();uids=set();players,_=df.load_catalog();bykey={p['key']:p for p in players}
    for row in rows:
        key,uid=row.get('catalog_key',''),row.get('fm_uid','')
        if (not re.fullmatch(r'current:[0-9]+',key) or not re.fullmatch(r'[0-9]+',uid)
            or key in keys or key in old or uid in uids or uid in original_uids or key not in bykey
            or row.get('catalog_id')!=bykey[key]['id'] or row.get('name')!=bykey[key]['name']):
            raise ValueError(f'Invalid, duplicated, already-mapped, or changed identity: {key}')
        keys.add(key);uids.add(uid)
    print(f'Checking {len(rows):,} candidates against the local pack (read-only)...',flush=True)
    found=df.image_index(pack,uids)
    selected=[];skipped=[]
    for row in rows:
        uid=row['fm_uid'];paths=found.get(uid,[])
        # Do not guess which copy is correct or convert non-PNG source formats.
        if len(paths)!=1 or paths[0].suffix.lower()!='.png':
            skipped.append({'catalog_key':row['catalog_key'],'name':row['name'],'fm_uid':uid,
                            'reason':'missing' if not paths else 'multiple files or non-PNG',
                            'paths':' | '.join(str(p.relative_to(pack)) for p in paths)})
            continue
        src=paths[0]
        with src.open('rb') as f: signature=f.read(8)
        if signature != b'\x89PNG\r\n\x1a\n':
            skipped.append({'catalog_key':row['catalog_key'],'name':row['name'],'fm_uid':uid,'reason':'invalid PNG','paths':str(src.relative_to(pack))});continue
        selected.append((row,src))
    if not selected: raise ValueError('No unambiguous PNGs found. No output was created.')
    df.check_output(out,[pack,candidates,initial,original_mapping]);images=out/'images';images.mkdir()
    manifest={};mapping=[]
    for row,src in selected:
        filename='current-'+row['catalog_key'].split(':',1)[1]+'.png'
        with src.open('rb') as source,(images/filename).open('xb') as target:
            shutil.copyfileobj(source,target,1024*1024)
        mapping.append({'catalog_id':row['catalog_id'],'catalog_key':row['catalog_key'],'name':row['name'],
                        'fm_uid':row['fm_uid'],'object_key':filename,'source_relative_path':str(src.relative_to(pack)),
                        'selection':'likely_unverified','bytes':(images/filename).stat().st_size})
        manifest[row['catalog_key']]=filename
    df.save_csv(out/'mapping.csv',['catalog_id','catalog_key','name','fm_uid','object_key','source_relative_path','selection','bytes'],mapping)
    df.save_csv(out/'skipped.csv',['catalog_key','name','fm_uid','reason','paths'],skipped)
    with (out/'batch-manifest.json').open('x',encoding='utf-8',newline='\n') as f:
        json.dump(dict(sorted(manifest.items())),f,indent=2);f.write('\n')
    print(f'Copied {len(mapping):,} images into {out}; skipped {len(skipped):,} missing, duplicate or invalid files.')
    print('No images uploaded. Originals and previous batches are unchanged. Matches and portraits still need review.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--faces',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--original-mapping',required=True,help='The original 7,179-player mapping.csv')
    parser.add_argument('--candidates',default=str(ROOT/'data/df11_recovery_candidates.json'))
    parser.add_argument('--initial-manifest',default=str(ROOT/'data/df11_face_manifest.json'))
    try:
        args=parser.parse_args();run(args.faces,args.out,args.candidates,args.initial_manifest,args.original_mapping)
    except (ValueError,OSError,json.JSONDecodeError) as exc:
        print('Stopped: '+str(exc),file=sys.stderr);sys.exit(1)

if __name__=='__main__':main()
