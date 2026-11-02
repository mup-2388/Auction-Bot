"""The client-side personas must remain a one-to-one match for draw clubs."""
import ast
import re
from pathlib import Path

from app.catalog import CLUBS


def array(name):
    source = Path('static/app.js').read_text(encoding='utf-8')
    match = re.search(rf'const {name}=(\[[^;]+\]);', source)
    assert match, f'{name} array missing'
    return ast.literal_eval(match.group(1))


def test_all_draw_clubs_have_unique_stable_personas_and_outfits():
    clubs = array('TOUCHLINE_CLUBS')
    personalities = array('TOUCHLINE_PERSONALITIES')
    coats = array('TOUCHLINE_COATS')
    assert clubs == CLUBS
    assert len(clubs) == len(personalities) == len(coats) == 32
    assert len(set(clubs)) == len(set(personalities)) == len(set(coats)) == 32
