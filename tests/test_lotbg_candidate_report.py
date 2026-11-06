import json
from zipfile import ZipFile

import pytest

from scripts import report_lotbg_candidates as r


def make_zip(path, duplicate=False):
    names = ['Player ' + str(i) for i in range(1200)]
    names[0] = 'Garrincha'
    names[1] = 'Pepe'
    with ZipFile(path, 'w') as z:
        z.writestr('creator-list.txt', 'NEW PLAYERS:\nLater Player\nPLAYERS:\n' + '\n'.join(names) + '\nMANAGERS:\nManager\n')
        ids = r.EXPECTED_IDS[:]
        if duplicate:
            ids[-1] = ids[0]
        for n in range(8):
            records = ''.join(f'<record from="{i}" to="graphics/pictures/person/{i}/portrait"/>' for i in ids[n*150:(n+1)*150])
            z.writestr(f'pack\\Players group{n}\\config.xml', f'<record><list>{records}</list></record>')
        z.writestr('pack\\Managers\\config.xml', '<record/>')


def icon(name, country, pes_id, position='CF'):
    return dict(name=name, country=country, pes_id=pes_id, position=position)


def test_evidence_ranges_alias_exclusion_and_report(tmp_path):
    path = tmp_path / 'evidence.zip'
    make_zip(path)
    evidence = r.read_evidence(path)
    assert len(evidence) == 1200
    assert evidence[0] == ('Garrincha', 2002042189)
    assert evidence[300] == ('Player 300', 2002042504)
    assert evidence[-1] == ('Player 1199', 2002043433)
    rows = r.build_report(evidence, [icon('Mané Garrincha', 'Brazil', '1'),
                                    icon('Pepe', 'Portugal', '2', 'CB'),
                                    icon('Later Player', 'Brazil', '3')])
    assert [x['status'] for x in rows] == ['candidate_unverified', 'excluded', 'unmatched']
    assert rows[0]['inferred_lotbg_id'] == '2002042189'
    assert rows[0]['method'] == 'curated_alias'
    assert not rows[1]['inferred_lotbg_id']
    out = tmp_path / 'report'
    r.write_report(rows, out, 'evidence-hash')
    assert json.loads((out / 'summary.json').read_text())['counts']['excluded'] == 1
    assert 'Not verified, not uploaded and not activated' in (out / 'report.html').read_text()
    with pytest.raises(FileExistsError):
        r.write_report(rows, out, 'evidence-hash')


def test_invalid_ranges_fail_closed(tmp_path):
    path = tmp_path / 'evidence.zip'
    make_zip(path, duplicate=True)
    with pytest.raises(ValueError, match='ranges differ'):
        r.read_evidence(path)


def test_duplicate_source_or_catalog_names_do_not_resolve():
    evidence = [('Garrincha', 1), ('Some Name', 2)]
    icons = [icon('Mané Garrincha', 'Brazil', 1), icon('Garrincha', 'Brazil', 2),
             icon('Some Name', 'Brazil', 3), icon('Some Name', 'Argentina', 4)]
    rows = r.build_report(evidence, icons)
    assert all(x['status'] == 'ambiguous' for x in rows)
    assert not any(x['inferred_lotbg_id'] for x in rows)


def test_html_escapes_names(tmp_path):
    rows = r.build_report([('<script>', 1)], [icon('<script>', 'Test', 1)])
    r.write_report(rows, tmp_path / 'report', 'hash')
    report = (tmp_path / 'report' / 'report.html').read_text()
    assert '<script>' not in report
    assert '&lt;script&gt;' in report
