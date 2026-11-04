import csv
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'scripts'))
import upload_imagekit_faces as upload
import prepare_transparent_faces as convert


def make_batch(tmp_path,monkeypatch):
    monkeypatch.setattr(upload,'BATCH_SIZE',2)
    images=tmp_path/'input';images.mkdir();manifest={}
    for i in (1,2):
        name=f'current-{i}.png';manifest[f'current:{i}']=name
        Image.new('RGBA',(8,8),(255,255,255,255)).save(images/name)
    manifest_path=tmp_path/'manifest.json';manifest_path.write_text(json.dumps(manifest))
    mapping=tmp_path/'mapping.csv'
    with mapping.open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=['catalog_key','object_key','selection','bytes'])
        writer.writeheader()
        for key,name in manifest.items():writer.writerow(dict(catalog_key=key,object_key=name,selection='likely_unverified',bytes=(images/name).stat().st_size))
    return Namespace(images=str(images),mapping=str(mapping),manifest=str(manifest_path),out=str(tmp_path/'output'))


def test_conversion_interrupt_resume_and_safe_copies(tmp_path,monkeypatch):
    args=make_batch(tmp_path,monkeypatch)
    before={f.name:f.read_bytes() for f in Path(args.images).iterdir()}
    calls=[]
    def interrupted(image,session):
        calls.append(1)
        if len(calls)==2: raise RuntimeError('simulated interruption')
        result=image.convert('RGBA');result.putpixel((0,0),(0,0,0,0));return result
    with pytest.raises(RuntimeError,match='interruption'):
        convert.run(args,lambda _: 'mock',interrupted)
    assert not (Path(args.out)/'mapping.csv').exists()
    first=(Path(args.out)/'images'/'current-1.png').read_bytes()
    assert not (Path(args.out)/'conversion.lock').exists()
    def finish(image,session):
        result=image.convert('RGBA');result.putpixel((0,0),(0,0,0,0));return result
    convert.run(args,lambda _: 'mock',finish)
    assert (Path(args.out)/'images'/'current-1.png').read_bytes()==first
    assert {f.name:f.read_bytes() for f in Path(args.images).iterdir()}==before
    assert len(upload.preflight(Path(args.out)/'mapping.csv',Path(args.out)/'images',args.manifest))==2
    assert Image.open(Path(args.out)/'images'/'current-2.png').getpixel((0,0))[3]==0
    convert.run(args,lambda _: pytest.fail('Model loaded unnecessarily'),finish)


def test_conversion_refuses_unlogged_files_and_input_overlap(tmp_path,monkeypatch):
    args=make_batch(tmp_path,monkeypatch)
    bad=Namespace(**{**vars(args),'out':str(Path(args.images)/'nested')})
    with pytest.raises(ValueError,match='separate folder'):convert.run(bad)
    def failure(image,session):raise RuntimeError('stop')
    with pytest.raises(RuntimeError):convert.run(args,lambda _: 'mock',failure)
    (Path(args.out)/'images'/'current-1.png').write_bytes(b'unlogged')
    with pytest.raises(ValueError,match='unlogged'):convert.run(args,lambda _: 'mock',failure)
    assert (Path(args.out)/'images'/'current-1.png').read_bytes()==b'unlogged'
