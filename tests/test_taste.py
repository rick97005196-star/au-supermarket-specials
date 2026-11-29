"""Checks for taste.py (好吃推薦: Canstar Blue brand ratings, strict matching) and the page parser.

    python tests/test_taste.py
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from taste import apply_taste, brand_variants, kinds_of, taste_of  # noqa: E402

spec = importlib.util.spec_from_file_location('fetch_taste', os.path.join(ROOT, 'scripts', 'fetch_taste.py'))
fetch_taste = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_taste)

bad = []


def check(cond, msg):
    if not cond:
        bad.append(msg)


def it(title, store='Woolworths', category='pantry'):
    return {'title': title, 'store': store, 'category': category}


CATS = {
    'ice-cream-tubs': {'year': 2026, 'brands': ['Cadbury', 'Bulla', 'Connoisseur', 'Haagen-Dazs', 'Blue Ribbon (Streets)']},
    'coffee-pods': {'year': 2026, 'brands': ['Expressi (Aldi)', 'Nescafe', 'Nespresso', 'Starbucks by Nespresso', 'L’Or']},
    'vinegar': {'year': 2026, 'brands': ['Mazzetti’s', 'Cornwell’s', 'Woolworths', 'Heinz', 'Coles']},
    'frozen-pies': {'year': 2026, 'brands': ['Patties', 'Herbert Adams', 'Aldi (Elmsbury)', 'Four’n Twenty', 'Mrs Mac’s']},
    'custard': {'year': 2026, 'brands': ['Pauls (excludes PhysiCAL, Smarter White and Zymil)', 'Brooklea (Aldi)', 'YoGo', 'Dairy Farmers']},
    'chocolate-boxes': {'year': 2026, 'brands': ['Roses (Cadbury)', 'Lindt Lindor', 'Ferrero Rocher']},   # only 3 rated
}

# brand names as Canstar writes them
check(brand_variants('Blue Ribbon (Streets)')[0] == ['blue ribbon'], 'sub-brand in brackets')
check(brand_variants('Aldi (Elmsbury)')[0] == ['elmsbury'], "ALDI's own label in brackets")
check(brand_variants('Remano ALDI')[0] == ['remano'], 'ALDI word dropped')
check(brand_variants('Aldi')[0] == [], 'all of ALDI together is not a brand')
check(brand_variants('Pauls (excludes PhysiCAL, Smarter White and Zymil)')[1] == ['physical', 'smarter white', 'zymil'], 'excluded lines')

# matches
check(taste_of(it('Bulla Creamy Classics Vanilla Ice Cream 2L', category='frozen'), CATS) == (2, 'ice-cream-tubs'), 'Bulla tub #2')
check(taste_of(it('Connoisseur Ice Cream Classic Vanilla Tub 1L', category='frozen'), CATS) == (3, 'ice-cream-tubs'), 'Connoisseur #3')
check(taste_of(it('ALDI EXPRESSI Coffee Capsules Torino 16 Pack 124g', 'ALDI', 'drinks'), CATS) == (1, 'coffee-pods'), 'Expressi #1')
check(taste_of(it('ALDI ELMSBURY Meat Pies 6 Pack 900g', 'ALDI', 'frozen'), CATS) == (3, 'frozen-pies'), 'Elmsbury #3')
check(taste_of(it('Woolworths Essentials Brown Vinegar 1L'), CATS) == (3, 'vinegar'), 'house brand at its own store')

# not matched
check(taste_of(it('Cadbury Dairy Milk Chocolate Block 180g', category='snacks'), CATS) is None, 'other kind of food')
check(taste_of(it('Bulla Choc Mint Cones 4 pack', category='frozen'), CATS) is None, 'cones are not a tub')
check(taste_of(it('Bulla Vanilla Ice Cream 2L', category='dairy_eggs'), CATS) is None, 'wrong section')
check(taste_of(it('Lavazza Classico Coffee Pods Nespresso Compatible 10 pack', category='drinks'), CATS) is None, '"Nespresso compatible" is not Nespresso')
check(taste_of(it('Starbucks Breakfast Blend Capsules By Nespresso 10 Pack', 'Coles', 'drinks'), CATS) is None, 'Starbucks by Nespresso is #4')
check(taste_of(it('ALDI EXPRESSI Coffee Capsule Machine', 'ALDI', 'drinks'), CATS) is None, 'a machine is not food')
check(taste_of(it('Smiths Crinkle Cut Salt & Vinegar Chips 170g', category='snacks'), CATS) is None, 'salt & vinegar chips are not vinegar')
check(taste_of(it('Woolworths Kalamata Pitted Olives In Italian Vinegar 120g'), CATS) is None, 'olives in vinegar')
check(taste_of(it('Coles White Vinegar 2L'), CATS) is None, 'Coles label at Woolworths - and Coles is #5')
check(taste_of(it('Woolworths White Vinegar 2L', 'Coles'), CATS) is None, 'Woolworths label never at Coles')
check(taste_of(it('Pauls Zymil Custard Vanilla 1L', category='dairy_eggs'), CATS) is None, 'excluded line')
check(taste_of(it('Pauls Vanilla Custard 1L', category='dairy_eggs'), CATS) == (1, 'custard'), 'Pauls custard #1')
check(taste_of(it('Cadbury Roses Chocolate Gift Box 380g', category='snacks'), CATS) is None, 'surveys with fewer than 4 brands')
check(kinds_of(it('ALDI MONARC Utopia Chocolate Ice Cream 1L', 'ALDI', 'frozen')) == ['ice-cream-tubs'], '1L is a tub, not a multipack')

items = [it('Bulla Vanilla Ice Cream 2L', category='frozen'), it('Dairy Milk 180g', category='snacks')]
check(apply_taste(items, CATS) == 1 and items[0]['tr'] == 2 and items[0]['tc'] == {'s': 'ice-cream-tubs', 'y': 2026, 'b': 5}
      and 'tr' not in items[1], 'apply_taste fields')

# page parser
page = ('<script>canstar_widget.faceted_search = { collection: "ccrmtbs_bnd_2026", category: "Ice Cream Tubs" };</script>'
        '<p>The brands rated in this survey are listed below in order of best overall satisfaction.</p>'
        '<ul><li>Cadbury</li><li>Bulla</li><li>Ben &amp; Jerry&#8217;s</li><li>Peters</li></ul><p>Find more detailed information</p>')
got = fetch_taste.parse(page)
check(got == {'name': 'Ice Cream Tubs', 'year': 2026, 'brands': ['Cadbury', 'Bulla', 'Ben & Jerry’s', 'Peters']}, f'parse: {got}')
check(fetch_taste.parse(page.replace('ccrmtbs_bnd_2026', 'ccrmtbs_bnd')) is None, 'no survey year -> not used')
check(fetch_taste.parse(page.replace('<li>Peters</li>', '')) is None, 'fewer than 4 brands -> not used')

if bad:
    print('FAILED:\n  ' + '\n  '.join(bad))
    sys.exit(1)
print('taste: all checks passed')
