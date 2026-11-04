import argparse
import csv
import json
import zipfile
from pathlib import Path

import pytest

from scripts import prepare_df11_faces as df


def p(**kw):
    return {'id':'current-0','key':'current:1','pes_id':'1','era':'current', 'name':'Kylian Mbappé',
            'age':27, 'country':'France', 'club':'Real Madrid', 'ovr':89, 'auction_order':1, **kw}


def write_csv(path, rows, delimiter=','):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=delimiter);w.writeheader();w.writerows(rows)


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def test_real_catalog_has_unique_keys_and_auction_order():
    players,digest=df.load_catalog()
    assert len(players)==12337 and len(digest)==64
    assert len({x['key'] for x in players})==len(players)
    assert next(x for x in players if x['id']=='current-0')['auction_order']==1
    assert next(x for x in players if x['id']=='icon-0')['auction_order']==11939


def test_parse_both_csv_schemas_and_zip(tmp_path):
    gh=tmp_path/'fm.csv';drive=tmp_path/'drive.txt'
    write_csv(gh,[{'UID':'42','Name':'Kylian Mbappé','Nat':'FRA','DOB':'20/12/1998 (23 years old)','Club':'PSG'}])
    write_csv(drive,[{'ID':'42','Nombre Completo':'Kylian Mbappé Lottin','Nombre':'Kylian','Apellidos':'Mbappé','Apodo':'Mbappé','Nacionalidad':'Francia','Equipo':'PSG'}], '|')
    zipped=tmp_path/'archive.zip'
    with zipfile.ZipFile(zipped,'w') as z:z.write(gh,'nested/data.csv')
    records=list(df.parse_dataset(zipped,'github'))+list(df.parse_dataset(drive,'drive'))
    assert len(records)==2 and records[0]['uid']=='42'
    assert 'Mbappé' in records[1]['names'] and 'Kylian Mbappé' in records[1]['names']
    assert df.countries('Francia,Portugal') == {'france','portugal'}
    assert not df.countries('unknown')
    with zipfile.ZipFile(zipped,'a') as z:z.writestr('extra.csv','a,b\n1,2')
    with pytest.raises(ValueError,match='exactly one'):list(df.parse_dataset(zipped,'github'))


def test_safe_matching_handles_collisions_icons_conflicting_country_and_age(tmp_path):
    path=tmp_path/'fm.csv'
    write_csv(path,[{'UID':'1','Name':'Kylian Mbappé','Nat':'FRA','DOB':'20/12/1998','Club':'PSG'},
                    {'UID':'2','Name':'Patrick Vieira','Nat':'BRA','DOB':'1992','Club':'Brazil'},
                    {'UID':'3','Name':'Patrick Vieira','Nat':'FRA','DOB':'1976','Club':'Coach'},
                    {'UID':'4','Name':'Ronaldo','Nat':'BRA','DOB':'1992','Club':'Brazil'},
                    {'UID':'5','Name':'Hugo Sánchez','Nat':'MEX','DOB':'2000','Club':'Mexico'}])
    by, exact, last=df.build_index([(path,'source')])
    assert df.find_candidates(p(),by,exact,last,set())[0]=='likely'
    status, candidates, warnings=df.find_candidates(p(era='icon',name='Patrick Vieira',country='France'),by,exact,last,set())
    assert status=='review' and candidates[0]['uid']=='3' and 'Icon requires manual identity review' in warnings
    assert df.find_candidates(p(name='Ronaldo',country='Brazil'),by,exact,last,set())[0]=='review'
    assert df.find_candidates(p(name='Hugo Sánchez',country='Mexico',age=36),by,exact,last,set())[0]=='review'
    assert df.find_candidates(p(),by,exact,last,{df.norm('Kylian Mbappé')})[0]=='review'
    other=tmp_path/'other.csv'
    write_csv(other,[{'UID':'1','Name':'Kylian Mbappé','Nat':'BRA','DOB':'1998','Club':'Other'}])
    by,exact,last=df.build_index([(path,'a'),(other,'b')])
    status,cs,_=df.find_candidates(p(),by,exact,last,set())
    assert status=='review' and cs[0]['nationality_conflict']


def test_image_index_supports_config_named_files_and_rejects_escape(tmp_path):
    pack=tmp_path/'pack';pack.mkdir();(pack/'42.png').write_bytes(b'face')
    (pack/'named.jpg').write_bytes(b'other')
    (tmp_path/'outside.png').write_bytes(b'private')
    (pack/'config.xml').write_text('''<record><list>
      <record from="named" to="graphics/pictures/person/45/portrait"/>
      <record from="../outside" to="graphics/pictures/person/50/portrait"/>
    </list></record>''')
    index=df.image_index(pack,{'42','45','50'})
    assert index['42']==[(pack/'42.png').resolve()]
    assert index['45']==[(pack/'named.jpg').resolve()]
    assert '50' not in index
    (pack/'copy').mkdir();(pack/'copy'/'42.png').write_bytes(b'different')
    assert df.image_state(df.image_index(pack,{'42'}),'42')=='multiple_files'


def test_scan_review_copy_and_no_overwrite_end_to_end(tmp_path, monkeypatch):
    catalog=[p(),p(id='icon-0',key='icon:2',pes_id='2',era='icon',name='Diego Maradona',country='Argentina',ovr=97,auction_order=2)]
    monkeypatch.setattr(df,'load_catalog',lambda:(catalog,'samplehash'))
    gh=tmp_path/'fm.csv';drive=tmp_path/'drive.txt'
    write_csv(gh,[{'UID':'42','Name':'Kylian Mbappé','Nat':'FRA','DOB':'1998','Club':'PSG'}])
    write_csv(drive,[{'ID':'99','Nombre Completo':'Diego Maradona','Nombre':'Diego','Apellidos':'Maradona','Apodo':'-','Nacionalidad':'Argentina','Equipo':'-'}], '|')
    pack=tmp_path/'pack';pack.mkdir();(pack/'42.png').write_bytes(b'face1');(pack/'99.jpg').write_bytes(b'face2')
    out=tmp_path/'report'
    df.scan(argparse.Namespace(github=str(gh),drive=str(drive),faces=str(pack),out=str(out),top=0))
    review=read_csv(out/'review.csv'); r={x['catalog_key']:x for x in review}
    assert r['current:1']['status']=='likely' and r['current:1']['image_status']=='present'
    assert r['icon:2']['status']=='review' and r['icon:2']['suggested_uid']=='2000190'
    assert json.loads((out/'scan.json').read_text())['catalog_sha256']=='samplehash'
    r['icon:2'].update(decision='approve', chosen_uid='99');write_csv(out/'review.csv', review)
    dest=tmp_path/'output'
    df.copy_faces(argparse.Namespace(review=str(out/'review.csv'),faces=str(pack),out=str(dest),include_likely=True))
    assert (dest/'images'/'current-1.png').read_bytes()==b'face1' and (dest/'images'/'icon-2.jpg').read_bytes()==b'face2'
    mapping=read_csv(dest/'mapping.csv')
    assert {x['selection'] for x in mapping}=={'likely_unverified','manual_approved'}
    assert not read_csv(dest/'skipped.csv') and (dest/'manifest.json').exists()
    with pytest.raises(ValueError,match='already exists'):
        df.copy_faces(argparse.Namespace(review=str(out/'review.csv'),faces=str(pack),out=str(dest),include_likely=True))
    assert (pack/'42.png').read_bytes()==b'face1'
    with pytest.raises(ValueError,match='separate from inputs'):
        df.copy_faces(argparse.Namespace(review=str(out/'review.csv'),faces=str(pack),out=str(pack/'new'),include_likely=True))


def test_copy_requires_explicit_approval_or_likely_flag_and_blocks_invalid_uid(tmp_path,monkeypatch):
    monkeypatch.setattr(df,'load_catalog',lambda:([p()],'hash'))
    report=tmp_path/'report';report.mkdir()
    suggestions=report/'suggestions.json';suggestions.write_text(json.dumps({'current:1':{'status':'likely','suggested_uid':'42'}}))
    (report/'scan.json').write_text(json.dumps({'schema':1,'catalog_sha256':'hash','suggestions_sha256':df.file_hash(suggestions)}))
    pack=tmp_path/'pack';pack.mkdir();(pack/'42.png').write_bytes(b'abc')
    row={'catalog_key':'current:1','status':'likely','suggested_uid':'42','decision':'','chosen_uid':''}
    review=report/'review.csv';write_csv(review,[row])
    args=argparse.Namespace(review=str(review),faces=str(pack),out=str(tmp_path/'out'),include_likely=False)
    with pytest.raises(ValueError,match='No selected faces'):df.copy_faces(args)
    row.update(decision='approve',chosen_uid='../42');write_csv(review,[row])
    with pytest.raises(ValueError,match='Invalid or missing'):df.copy_faces(args)
    row.update(decision='',chosen_uid='42');write_csv(review,[row]);args.include_likely=True
    with pytest.raises(ValueError,match='requires an explicit approve'):df.copy_faces(args)
    assert not (tmp_path/'out').exists()


def test_priorities_are_reviewed_and_have_source_urls():
    path=df.ROOT/'data/fm_priority_ids.csv'
    by,exact,last=df.build_index([(path,'priority_reference')])
    status,cs,_=df.find_candidates(p(era='icon',name='Diego Maradona',country='Argentina'),by,exact,last,set())
    assert status=='review' and cs[0]['uid']=='2000190' and cs[0]['references'][0].startswith('https://')
    status,cs,_=df.find_candidates(p(era='icon',name='Ronaldinho G.',country='Brazil'),by,exact,last,set())
    assert status=='review' and cs[0]['uid']=='3301294'


def test_manual_override_and_duplicate_file_selection(tmp_path,monkeypatch):
    monkeypatch.setattr(df,'load_catalog',lambda:([p()],'hash'))
    gh=tmp_path/'fm.csv';write_csv(gh,[{'UID':'42','Name':'Someone Else','Nat':'FRA','DOB':'1998','Club':'PSG'}])
    pack=tmp_path/'pack';pack.mkdir();(pack/'a').mkdir();(pack/'b').mkdir()
    (pack/'a'/'42.png').write_bytes(b'a');(pack/'b'/'42.png').write_bytes(b'b')
    report=tmp_path/'report';df.scan(argparse.Namespace(github=str(gh),drive=None,faces=str(pack),out=str(report),top=0))
    rows=read_csv(report/'review.csv');assert rows[0]['status']=='missing'
    rows[0].update(decision='approve',chosen_uid='42');write_csv(report/'review.csv',rows)
    args=argparse.Namespace(review=str(report/'review.csv'),faces=str(pack),out=str(tmp_path/'out1'),include_likely=False)
    df.copy_faces(args)
    assert not list((tmp_path/'out1'/'images').iterdir())
    assert read_csv(tmp_path/'out1'/'skipped.csv')[0]['reason']=='multiple image files'
    rows[0]['chosen_file']=str(Path('a')/'42.png');write_csv(report/'review.csv',rows);args.out=str(tmp_path/'out2')
    df.copy_faces(args);assert (tmp_path/'out2'/'images'/'current-1.png').read_bytes()==b'a'
    rows[0]['chosen_file']='../outside.png';write_csv(report/'review.csv',rows);args.out=str(tmp_path/'out3')
    df.copy_faces(args)
    assert read_csv(tmp_path/'out3'/'skipped.csv')[0]['reason'].startswith('chosen_file is not')


def test_edited_status_and_suggestion_cannot_be_used_implicitly(tmp_path,monkeypatch):
    monkeypatch.setattr(df,'load_catalog',lambda:([p()],'hash'))
    gh=tmp_path/'fm.csv';write_csv(gh,[{'UID':'42','Name':'Kylian Mbappé','Nat':'FRA','DOB':'1998','Club':'PSG'}])
    pack=tmp_path/'pack';pack.mkdir();(pack/'42.png').write_bytes(b'a')
    report=tmp_path/'report';df.scan(argparse.Namespace(github=str(gh),drive=None,faces=None,out=str(report),top=0))
    review=report/'review.csv';rows=read_csv(review);rows[0]['suggested_uid']='43';write_csv(review,rows)
    args=argparse.Namespace(review=str(review),faces=str(pack),out=str(tmp_path/'out'),include_likely=True)
    with pytest.raises(ValueError,match='was changed'):df.copy_faces(args)
    assert not (tmp_path/'out').exists()


def test_formula_safe_and_symlinks_not_copied(tmp_path):
    assert df.safe_csv('=evil')=="'=evil"
    assert df.safe_csv('-safe')=="'-safe"
    assert df.safe_csv('text')=='text'
    pack=tmp_path/'pack';pack.mkdir();outside=tmp_path/'outside.png';outside.write_bytes(b'x')
    try:(pack/'42.png').symlink_to(outside)
    except OSError:pytest.skip('symlinks unavailable')
    assert not df.image_index(pack,{'42'})


def test_fetch_pins_checksum_and_refuses_overwrite(tmp_path,monkeypatch):
    import hashlib
    payload=b'dummy archive'
    class Response:
        def __init__(self):self.parts=[payload,b'']
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return self.parts.pop(0)
    monkeypatch.setattr(df.urllib.request,'urlopen',lambda *a,**k:Response())
    monkeypatch.setattr(df,'DATA_SHA256',hashlib.sha256(payload).hexdigest())
    out=tmp_path/'input.zip';df.fetch_github(argparse.Namespace(out=str(out)))
    assert out.read_bytes()==payload and not (tmp_path/'input.zip.download').exists()
    with pytest.raises(ValueError,match='already exists'):df.fetch_github(argparse.Namespace(out=str(out)))
    monkeypatch.setattr(df,'DATA_SHA256','0'*64);other=tmp_path/'other.zip'
    with pytest.raises(ValueError,match='checksum'):df.fetch_github(argparse.Namespace(out=str(other)))
    assert not other.exists() and not (tmp_path/'other.zip.download').exists()


def test_filtered_index_keeps_cross_alias_evidence_for_relevant_uid(tmp_path):
    data=tmp_path/'source.csv'
    write_csv(data,[{'UID':'1','Name':'Kylian Mbappé','Nat':'FRA','DOB':'1998','Club':'PSG'},
                    {'UID':'1','Name':'Unrelated Alias','Nat':'BRA','DOB':'1980','Club':'Other'}])
    by,exact,last=df.build_index([(data,'source')],[p()])
    status,candidates,_=df.find_candidates(p(),by,exact,last,set())
    assert status=='review' and candidates[0]['nationality_conflict'] and candidates[0]['age_conflict']


def test_sourced_priority_ranks_above_namesakes_but_still_requires_review(tmp_path):
    source=tmp_path/'fm.csv'
    write_csv(source,[{'UID':'2','Name':'Rivaldo','Nat':'BRA','DOB':'2002','Club':'Other'}])
    priority=df.ROOT/'data/fm_priority_ids.csv'
    by,exact,last=df.build_index([(source,'drive'),(priority,'priority_reference')])
    status,cs,_=df.find_candidates(p(era='icon',name='Rivaldo',country='Brazil'),by,exact,last,set())
    assert status=='review' and cs[0]['uid']=='3268' and len(cs)==2
    status,cs,_=df.find_candidates(p(name='Neymar Jr',country='Brazil',age=34),by,exact,last,set())
    assert status=='review' and cs[0]['uid']=='19024412' and cs[0]['alias_only']


def test_catalog_fingerprint_ignores_windows_line_endings_only(tmp_path, monkeypatch):
    monkeypatch.setattr(df,'ROOT',tmp_path)
    data=tmp_path/'data';data.mkdir()
    sample=json.dumps([{'pes_id':123,'name':'Test Player','country':'France','age':25,'ovr':80}],indent=2).encode()
    for name in ('players_fl26.json','icons_fl26.json'):
        (data/name).write_bytes(sample)
    players, unix_digest=df.load_catalog()
    for name in ('players_fl26.json','icons_fl26.json'):
        (data/name).write_bytes(sample.replace(b'\n',b'\r\n'))
    win_players, windows_digest=df.load_catalog()
    assert unix_digest==windows_digest and players==win_players
    (data/'icons_fl26.json').write_bytes(sample.replace(b'"ovr": 80',b'"ovr": 81').replace(b'\n',b'\r\n'))
    assert df.load_catalog()[1]!=unix_digest


def test_check_review_candidates_without_copying_or_touching_pack(tmp_path,monkeypatch):
    catalog=[p(),p(id='icon-0',key='icon:2',pes_id='2',era='icon',name='Diego Maradona',country='Argentina',ovr=97,auction_order=2)]
    monkeypatch.setattr(df,'load_catalog',lambda:(catalog,'samplehash'))
    gh=tmp_path/'fm.csv';write_csv(gh,[{'UID':'42','Name':'Kylian Mbappé','Nat':'FRA','DOB':'1998','Club':'PSG'}])
    drive=tmp_path/'drive.txt';write_csv(drive,[{'ID':'99','Nombre Completo':'Diego Maradona','Nombre':'Diego','Apellidos':'Maradona','Apodo':'-','Nacionalidad':'Argentina','Equipo':'-'}], '|')
    report=tmp_path/'report';df.scan(argparse.Namespace(github=str(gh),drive=str(drive),faces=None,out=str(report),top=0))
    pack=tmp_path/'pack';pack.mkdir();(pack/'2000190.png').write_bytes(b'maradona')
    (pack/'99.png').write_bytes(b'namesake');(pack/'sub').mkdir();(pack/'sub'/'99.png').write_bytes(b'other')
    args=argparse.Namespace(review=str(report/'review.csv'),candidates=str(report/'candidates.csv'),faces=str(pack),out=str(tmp_path/'out'))
    df.check_candidates(args)
    rows=read_csv(tmp_path/'out'/'candidates_checked.csv')
    assert len(rows)==2 and {r['candidate_uid'] for r in rows}=={'2000190','99'}
    assert {r['candidate_uid']:r['image_status'] for r in rows}=={'2000190':'present','99':'multiple_files'}
    assert {r['candidate_uid']:r['image_paths'] for r in rows}['2000190']=='2000190.png'
    summary=json.loads((tmp_path/'out'/'summary.json').read_text())
    assert summary['review_players']==1 and summary['player_image_status']=={'present':1}
    assert (pack/'2000190.png').read_bytes()==b'maradona' and not list((tmp_path/'out').glob('*.png'))
    with pytest.raises(ValueError,match='already exists'):df.check_candidates(args)
    args.out=str(pack/'nested')
    with pytest.raises(ValueError,match='separate from inputs'):df.check_candidates(args)


def test_check_review_candidates_rejects_changed_report_or_catalog(tmp_path,monkeypatch):
    monkeypatch.setattr(df,'load_catalog',lambda:([p()],'samplehash'))
    gh=tmp_path/'fm.csv';write_csv(gh,[{'UID':'42','Name':'Kylian Mbappé','Nat':'BRA','DOB':'1998','Club':'PSG'}])
    report=tmp_path/'report';df.scan(argparse.Namespace(github=str(gh),drive=None,faces=None,out=str(report),top=0))
    pack=tmp_path/'pack';pack.mkdir()
    args=argparse.Namespace(review=str(report/'review.csv'),candidates=str(report/'candidates.csv'),faces=str(pack),out=str(tmp_path/'out'))
    rows=read_csv(report/'review.csv');rows[0]['suggested_uid']='43';write_csv(report/'review.csv',rows)
    with pytest.raises(ValueError,match='was changed'):df.check_candidates(args)
    assert not (tmp_path/'out').exists()
