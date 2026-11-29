# -*- coding: utf-8 -*-
"""
好吃推薦: brands Australians rate best, from Canstar Blue's yearly grocery surveys (data/taste.json,
saved by scripts/fetch_taste.py). export_static_data.py calls apply_taste() to give a special
'tr' = its brand's place (1-3) in the survey of that kind of food, and 'tc' = which survey, for the website.

Strict matching - a special is marked only when both are clearly true, else it gets nothing:
  * it is that kind of food: its name has the survey's words (CATEGORIES: 'ice cream' + tub size for
    Ice Cream Tubs...), none of the words that mean something else ("salt & vinegar" chips are not vinegar),
    and it is in one of the site's matching sections (frozen, dairy...);
  * it is that brand: the brand's words are in the name as whole words (a supermarket's own brand -
    Coles, Woolworths - only at the start of the name and only at that supermarket); "Aldi" alone (all
    of ALDI's own brands together) is not used;
  * only the top 3 brands of surveys that rated at least 4 brands.
"""
import html
import json
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
TASTE_FILE = os.path.join(ROOT, 'data', 'taste.json')
TOP = 3
MIN_BRANDS = 4
F, D, S, P, B, DR = 'frozen', 'dairy_eggs', 'snacks', 'pantry', 'bakery', 'drinks'

# Canstar Blue page -> (words the name must have, words that rule it out, site sections)
CATEGORIES = {
    'ice-cream-tubs': (r'ice ?cream|gelato', r'\bcones?\b|sticks?|sandwich|\d+\s*(?:pk|pack)\b|bars?\b|mochi|cake|tubs? \d+ ?x', (F,)),
    'ice-cream-multipacks': (r'(?:ice ?cream|cones?|sticks?|choc tops?|\bbars?\b|sandwich).*(?:\d+\s*(?:pk|pack)\b|\d+\s*x\b|multipack)|(?:\d+\s*(?:pk|pack)\b|multipack).*(?:ice ?cream|cones?|sticks?)', r'\btub\b', (F,)),
    'frozen-desserts': (r'cheesecake|pavlova|dessert|pudding|tart|mud cake|sticky date|apple pie|strudel', r'ice ?cream|custard', (F,)),
    'frozen-pizzas': (r'pizza', r'base|sauce|cheese \d', (F,)),
    'frozen-pies': (r'\bpies?\b|sausage rolls?|pasties|pastie', r'apple|cherry|fruit|mince pies?', (F,)),
    'frozen-chips-wedges': (r'\bchips\b|wedges|fries|hash ?browns?|potato gems|gems\b', r'chocolate|choc', (F,)),
    'frozen-vegetables': (r'\bpeas\b|\bcorn\b|vegetables?|\bveg\b|broccoli|beans|spinach|stir ?fry mix|cauliflower', r'pie|pizza|meal|nuggets|burger|chips|soup', (F,)),
    'frozen-fruits': (r'berries|berry|mango|fruit|raspberr|blueberr|strawberr|cherries|pineapple|banana', r'ice ?cream|dessert|yog|cake|pie|tart|pudding|smoothie bowl', (F,)),
    'frozen-meals': (r'\bmeals?\b|lasagne|lasagna|curry|risotto|pasta bake|carbonara|bolognese|stir fry|fried rice|butter chicken', r'pizza|pie\b|vegetables|veg\b', (F,)),
    'frozen-party-food': (r'party|spring rolls?|dim sims?|mini pies|sausage rolls|samosas?|party pies|gyoza|dumplings?|wontons?|finger food', r'dessert', (F,)),
    'chocolate-blocks': (r'chocolate.*\bblock\b|\bblock\b.*chocolate|dairy milk|lindt excellence|whittaker', r'ice ?cream|biscuit|cookie|bar \d|bars|mini|share ?pack|\d+\s*(?:pk|pack)\b|gift|box|egg|bunny|drink|milk \d|spread|cake|baking|cooking', (S,)),
    'chocolate-bars': (r'\bbars?\b', r'muesli|protein|nut bars?|snack bars?|cereal|block|ice ?cream|soap|energy|fruit|oat|breakfast|museli|granola|bliss|keto|\d+\s*(?:pk|pack)\b|share|fun ?size|minis?', (S,)),
    'chocolate-boxes': (r'chocolate.*\b(?:box|gift box)\b|\bbox\b.*chocolate|favourites|roses|ferrero rocher|lindor.*(?:box|cornet)|after dinner mints|milk tray|celebrations|heroes|quality street', r'ice ?cream|cereal|egg|bunny|bilby', (S,)),
    'biscuits-cookies': (r'biscuits?|cookies?|tim ?tam|shortbread|wafers?|scotch finger|monte carlo|kingston|mint slice', r'crackers?|savoury|dog|cat|ice ?cream|rice cakes?|crispbread|water crackers|jatz|shapes|cheese|vita-weat|cruskits|salada|sao\b|arrowroot.*baby|teething|cones?', (S, P, B)),
    'crackers': (r'crackers?|jatz|shapes|vita-weat|salada|\bsao\b|cruskits|crispbread|rice cakes?|water crackers|wheat thins|ritz', r'cheese and crackers|dip|prawn|biscuits?', (S, P)),
    'snack-bars': (r'muesli bars?|snack bars?|nut bars?|protein bars?|breakfast bars?|oat bars?|bliss balls?|\bbars\b', r'chocolate bars?|soap|ice ?cream|cereal|block|energy drink', (S, P, 'health_vitamins')),
    'cereal': (r'cereal|weet-?bix|cornflakes|corn flakes|nutri-?grain|coco pops|rice bubbles|froot loops|special k|sultana bran|just right|uncle tobys plus|cheerios|crunchy nut|honey snacks|vita brits|weeties|mini wheats|guardian', r'bars?\b|biscuits?|baby|milk|bites\b.*snack', (P,)),
    'breakfast-oats': (r'\boats\b|porridge|oat sachets', r'milk|bars?\b|biscuits?|cookies?|muesli|granola|cereal|drink|oatmeal soap|clusters', (P,)),
    'muesli-and-granola': (r'muesli|granola', r'bars?\b|yoghurt|cookies?|biscuits?|bites', (P,)),
    'coffee-pods': (r'capsules?|\bpods?\b', r'machine|maker|frother|holder|hot chocolate|milk capsule|dishwash|laundry|wash|vitamin|fish oil|cold|flu|cleaner|descal|tea\b|chai|gummies|soft ?gel', (DR, P)),
    'instant-coffee': (r'instant coffee|coffee.*\b(?:jar|refill|granules|freeze dried)\b|nescafe|moccona|coffee sachets|coffee mix|coffee sticks', r'capsules?|pods?|beans?|ground|iced coffee|milk \d|ready to drink|cold brew|\bbottle\b', (DR, P)),
    'coffee-beans': (r'coffee beans|whole bean|beans coffee|coffee.*\bbeans\b|espresso beans', r'capsules?|pods?|instant|chocolate coated|choc', (DR, P)),
    'tea-bags': (r'tea ?bags|\bteabags\b|cup bags|(?:english breakfast|earl grey|black|irish breakfast|classic|original) tea.*\b\d+\s*(?:pk|pack|bags)\b', r'iced tea|kombucha|green tea|herbal|chai|milk tea|peppermint|chamomile|camomile|fruit|lemon|ginger|mint|rooibos|hibiscus|berry|detox|sleep|matcha|oolong|white tea', (DR, P)),
    'cola': (r'\bcola\b|\bcoke\b|pepsi', r'chupa|lolly|lollies|gummies|bottles? lolly|rum|bourbon|whisky|jim beam|vodka|cruiser|\bsnakes\b', (DR,)),
    'lemonade': (r'lemonade', r'cruiser|vodka|rum|lolly|lollies|ice ?block|icy pole|mix\b', (DR,)),
    'soft-drinks': (r'soft drink', r'cola\b|coke\b|pepsi|lemonade', (DR,)),
    'energy-drinks': (r'energy drink|red bull|monster|\bv energy\b|mother energy|rockstar|prime energy|\bv\b.*\d+ ?ml', r'gummies|tablets|lollies|vitamin|sugar ?free gum', (DR,)),
    'sports-drinks': (r'sports? drink|powerade|gatorade|maximus|hydralyte|electrolyte drink|staminade', r'powder|tablets|gummies|ice ?blocks|freezer', (DR,)),
    'fruit-juice': (r'\bjuice\b', r'lemon juice|lime juice|juice box toy|juicer|tomato juice|vegetable|concentrate|cordial|kombucha|vodka|beer|cider|seltzer|soft drink|sparkling', (DR,)),
    'flavoured-milk': (r'flavoured milk|chocolate milk|strawberry milk|iced coffee|\bmilk\b.*\b(?:chocolate|choc|strawberry|banana|caramel|coffee)\b|\b(?:chocolate|choc|strawberry|banana|caramel)\b.*\bmilk\b', r'chocolate block|biscuit|cookie|powder|ice ?cream|bar\b|bars\b|blocks?|melts|buttons|baking|milk chocolate|dairy milk|kinder|cereal|lollies|candy|yoghurt|custard|pudding|spread|capsules?|pods?|beans?|instant', (D, DR)),
    'milk': (r'\bmilk\b', r'flavoured|chocolate|choc|strawberry|banana|caramel|coffee|long life|uht|powder|powdered|condensed|evaporated|coconut|almond|oat|soy|rice milk|macadamia|cashew|goat|lactose|a2|skim|lite|light|baby|toddler|formula|infant|growing|kids milk|cereal|bath|lotion|cleanser|wash|shampoo|thistle|biscuit|bar|tea\b|latte|smoothie|protein|kefir|sweetened|dessert|custard|yoghurt|cheese|butter|cream', (D,)),
    'long-life-milk': (r'long life|\buht\b', r'powder|cream|custard|flavoured|chocolate|choc|strawberry|coffee|almond|oat|soy|coconut|rice', (D, P, DR)),
    'skim-milk': (r'\bskim\b.*\bmilk\b|\bmilk\b.*\bskim\b', r'powder|long life|uht|flavoured|chocolate|strawberry|banana|coffee', (D,)),
    'cream': (r'thickened cream|pure cream|double cream|sour cream|light thickened|cooking cream|\bcream\b \d+ ?ml', r'cheese|ice ?cream|custard|biscuit|soup|sauce|whipped cream aerosol|cream filled|cream puff|creamy|moisturis|hand|body|face|shaving|sunscreen|eye|cheesecake|scone|sponge|lolly|lollies|chips|cracker', (D,)),
    'cream-cheese': (r'cream cheese', r'peppers?|stuffed|jalapeno|poppers|bites|dip\b|frosting|cheesecake|crackers?|bagel', (D,)),
    'block-cheese': (r'cheese.*\bblock\b|\bblock\b.*cheese|tasty cheese|cheddar|vintage cheese|colby|edam|gouda|jarlsberg|swiss cheese|extra sharp', r'slices?|sliced|grated|shredded|cream cheese|snack|stick|sticks|crackers?|cheese and crackers|dip|spread|portions?|\bshapes\b|biscuit|pizza|pasta|sauce|chips|twisties|cheezels|rings|balls|bites|singles|mini|babybel|strings?|\d+ ?x', (D,)),
    'sliced-cheese': (r'cheese.*slices?|slices?.*cheese|sliced cheese|cheese singles', r'block|grated|shredded|crackers?|ham|meat|salami|bread|toast|pizza|burger', (D,)),
    'grated-cheese': (r'cheese.*\b(?:grated|shredded)\b|\b(?:grated|shredded)\b.*cheese|pizza cheese|mozzarella.*grated|grated.*(?:mozzarella|parmesan|tasty)', r'block|slices?|sliced|parmesan|cream cheese', (D,)),
    'mozzarella-cheese': (r'mozzarella|bocconcini|fior di latte|burrata', r'grated|shredded|pizza\b|sticks?|crumbed|arancini|pasta|sauce|chips', (D,)),
    'parmesan-cheese': (r'parmesan|parmigiano|grana padano|pecorino', r'chips|crackers?|pasta|sauce|crisps|biscuits?', (D,)),
    'feta-cheese': (r'\bfeta\b', r'pastry|spinach and feta|spanakopita|pie|roll|dip|pizza|salad|crackers?', (D,)),
    'soft-cheese': (r'\bbrie\b|camembert|blue cheese|triple cream|double brie|soft cheese', r'crackers?|biscuits?|paste|pastry', (D,)),
    'butter-ratings': (r'\bbutter\b', r'peanut|almond|cashew|nut butter|chicken|biscuit|cookie|shortbread|popcorn|croissant|beans|cake|chocolate|caramel|scotch|butterscotch|buttermilk|body|shea|cocoa butter|lip|baking spread|garlic bread|brioche|crumpet|chips|crisps|curry|sauce|pastry|puff|butter menthol|lolly|milk bottle|chicken|cereal|toffee|candy|ghee|margarine|spread\b', (D,)),
    'margarine': (r'margarine|\bspread\b', r'cheese spread|nut spread|chocolate|hazelnut|nutella|vegemite|marmite|honey|jam|peanut|dip|bread|cracker|pate|paste|biscoff|cookie|savoury spread|sandwich spread|olive', (D,)),
    'custard': (r'custard', r'tart|powder|danish|slice|cake|filled|biscuit|cream puff|apple|croissant|pastry|scroll|pie', (D, P)),
    'dips': (r'\bdips?\b|hummus|houmous|tzatziki|guacamole|baba ghanoush|tzatziki|salsa dip', r'chips|crackers?|corn chips|tortilla|sauce\b.*pasta|mix\b|dipping sauce|dip and', (D, S)),
    'peanut-butter': (r'peanut butter', r'cookie|biscuit|cups?|chocolate|bars?|ice ?cream|cereal|treats? for dogs|dog|snack|protein ball|bliss|m&m|reeses|reese|wafer|filled', (P,)),
    'jam': (r'\bjam\b|\bconserve\b|fruit spread|marmalade', r'donut|doughnut|biscuit|cookie|drop|tart|roll|sponge|scone|swiss|lamington|filled|jam rolls?|wagon wheel|\bslice\b', (P,)),
    'honey': (r'\bhoney\b', r'cereal|soy|mustard|chicken|roasted|yoghurt|pork|glaze|marinade|joghurt|snacks|snack|bars?\b|cough|lozenge|throat|tea|ham|nuts|biscuits?|cashew|almond|macadamia|pretzel|sauce|ice ?cream|smoked|bacon|duck|wings|ribs|drumsticks|honeydew|honey ?soy|honeycomb|crunch|loops|gems|weet|joy|rice bubbles|honey ?puffs|nougat|lip|face|mask|shampoo|wash|soap', (P,)),
    'mayonnaise': (r'mayo|mayonnaise|aioli', r'chips|crisps|sandwich|wrap|chicken|salad\b(?!.*dressing)|egg salad|coleslaw|potato salad', (P,)),
    'salad-dressing': (r'dressing', r'salad kit|salad bowl|meal kit|coleslaw|wrap|potato salad|chicken|ranch chips|stuffing|seasoning|bandage|wound', (P,)),
    'pasta-sauce': (r'pasta sauce|pasta bake|bolognese sauce|napoletana|arrabbiata|tomato.*basil.*sauce|pesto|carbonara sauce|alfredo|pasta.*\bsauce\b|\bsauce\b.*pasta|passata|simmer sauce for pasta', r'meal|ready|frozen|pizza|instant|cup|microwave|dip|chips|crackers|kit\b', (P,)),
    'dried-pasta': (r'spaghetti|penne|fettuccine|fettuccini|spirals|fusilli|rigatoni|linguine|macaroni|farfalle|lasagne sheets|lasagna sheets|orzo|risoni|shells|\bpasta\b', r'sauce|fresh|ready|meal|salad|frozen|bake|cup|microwave|kit|instant|canned|tin|tinned|in tomato|soup|snack|chips|tortellini|ravioli|gnocchi|filled|cheese and|carbonara|bolognese|alfredo|pesto|bowl', (P,)),
    'fresh-pasta': (r'fresh pasta|ravioli|tortellini|gnocchi|agnolotti|filled pasta|fresh (?:fettuccine|pappardelle|linguine|spaghetti)', r'sauce|soup|dried|chips|meal|bake|cup\b|microwave|pesto gnocchi|chicken|beef|lamb|pork|protein|perform|cannelloni|lasagne|lasagna', (D, P)),
    'instant-noodles': (r'instant noodles?|\bnoodles?\b.*\b(?:cup|pack|\d+\s*(?:pk|pack|x))\b|\bcup noodles?\b|mi goreng|ramen|maggi.*noodles|2 minute noodles|shin ramyun|buldak|nongshim|indomie|samyang|fantastic noodles|\bnoodle bowl', r'rice noodles?|hokkien|udon|egg noodles|soba|vermicelli|fresh|chips|snack|kit\b|sauce\b|stir fry noodles', (P,)),
    'microwave-rice': (r'microwave rice|rice cups?|rice pouch|\brice\b.*\b(?:pouch|cups?|microwave|express|ready|90 second|2 minute|tub)\b|\b(?:pouch|cups?|microwave|express|ready)\b.*\brice\b', r'pudding|cakes?|crackers?|chips|cereal|bubbles|krispies|noodle|paper|milk|bran|crispy|snack|vinegar|wine|syrup|flour|dessert', (P,)),
    'best-rice': (r'\brice\b.*\b(?:\d+ ?kg)\b|\b(?:jasmine|basmati|long grain|medium grain|arborio|brown|sushi|calrose)\b.*\brice\b', r'microwave|pouch|cups?|express|ready|crackers?|cakes?|noodles?|paper|vinegar|wine|milk|flour|pudding|cereal|bran|snack|chips|syrup|mix|seasoning|crispy|bubbles|krispies|malt|bran', (P,)),
    'olive-oil': (r'olive oil', r'spray|tuna|sardines|salmon|in olive oil|soap|hair|skin|body|chips|crisps|crackers|pesto|dressing|tomatoes|artichoke|olives in|baby oil|mayo|margarine|spread', (P,)),
    'vegetable-oil': (r'vegetable oil|canola oil|sunflower oil|rice bran oil|peanut oil|cooking oil|grapeseed oil|frying oil|blended oil|cottonseed', r'spray|tuna|sardines|salmon|in canola|in sunflower|soap|hair|skin|body|chips|crisps|crackers|mayo|spread|margarine', (P,)),
    'vinegar': (r'vinegar', r'olives|glaze|pickled|in (?:\w+ )?vinegar|onions|beetroot|gherkins|salt|chips|crisps|thins|kettle|smiths|grain waves|pringles|cleaner|cleaning|spray|wipes|toilet|bathroom|kitchen clean|apple cider vinegar gummies|tablets|capsules|soap|vinegar &|& vinegar|and vinegar', (P,)),
    'tinned-fish': (r'\btuna\b|\bsalmon\b|sardines|mackerel|anchov|kippers|herrings?', r'fillets?|fresh|smoked|steaks?|portions?|skin|cutlets|sashimi|sushi|frozen|crumbed|battered|fish fingers|cat|kitten|dog|pet|whiskas|fancy feast|dine|felix|sheba|purina|oil capsules?|omega|fish oil|vitamin|rice cracker|sandwich|wrap|salad\b(?!.*tuna)|patties|cakes|bites|pasta bake|mornay|kibble|treats', (P,)),
    'soup': (r'\bsoup\b', r'noodles? soup cup|spoon|bowl\b(?!.*soup)|mix\b|pot\b|kettle|maker|seasoning', (P,)),
    'baked-beans': (r'baked beans|\bbeans\b.*\btomato sauce\b|spaghetti.*\bbeans\b', r'refried|kidney|black beans|cannellini|chickpea|green beans|broad|frozen|mixed beans|four bean|4 bean|butter beans|lentils', (P,)),
    'condiments': (r'tomato sauce|barbecue sauce|bbq sauce|ketchup|mustard|relish|chutney|sweet chilli sauce|hot sauce|sriracha|worcestershire', r'pasta|pizza|meatballs|beans|baked beans|chips|crisps|pork|ribs|chicken|wings|beef|marinade|recipe base|in tomato sauce|spaghetti|sardines|tuna|salmon|pies?|sausage rolls|frozen|ham|bacon|burger|meals?|mustard seeds|powder|crackers', (P,)),
    'marinade-recipe-bases': (r'recipe base|meal base|marinade|simmer sauce|curry paste|stir ?fry sauce|meal kit|recipe mix|seasoning mix|meal sauce|tikka|korma|rogan josh|butter chicken sauce|satay sauce|teriyaki', r'marinated|chicken\b(?!.*(?:sauce|base|paste|mix|kit|seasoning))|beef\b(?!.*(?:sauce|base|paste|mix|kit|seasoning))|pork\b(?!.*(?:sauce|base|paste|mix|kit|seasoning))|lamb\b(?!.*(?:sauce|base|paste|mix|kit|seasoning))|ready meal|frozen|chips|crackers|noodles?', (P,)),
    'packet-baking-mix': (r'cake mix|baking mix|brownie mix|muffin mix|pancake mix|cookie mix|cupcake mix|scone mix|slice mix|pudding mix|shake ?n ?bake|bread mix|pikelet mix|waffle mix|cheesecake mix|mousse mix', r'pancake syrup|frozen|ready|cooked|shaker\b(?!.*mix)', (P,)),
    'white-bread-ratings': (r'\bwhite\b.*\bbread\b|\bbread\b.*\bwhite\b|sandwich white|toast white|white sandwich|white toast|sandwich loaf|toast loaf|white loaf', r'garlic|rolls?|wraps?|crumbs|wholemeal|multigrain|grain|rye|sourdough|gluten free|keto|protein|raisin|fruit|brioche|bagel|mix\b|maker|bin|knife|wine', (B,)),
    'wholemeal-bread-ratings': (r'wholemeal.*\bbread\b|\bbread\b.*wholemeal|wholemeal sandwich|wholemeal toast|wholemeal loaf', r'rolls?|wraps?|crumbs|mix\b|flour|pasta|crackers?|garlic', (B,)),
    'multigrain-bread-ratings': (r'(?:multigrain|multi grain|grain|seed|seeds|wholegrain|whole grain|soy and linseed|soy & linseed|9 grain|12 grain|hi-fibre).*\bbread\b|\bbread\b.*(?:multigrain|grain|seed|wholegrain)|(?:multigrain|wholegrain|grain) (?:sandwich|toast|loaf)', r'rolls?|wraps?|crumbs|mix\b|flour|pasta|crackers?|garlic|wholemeal', (B,)),
    'flatbread-wraps': (r'\bwraps?\b|flatbread|tortillas?|pita|pitta|lavash|naan|souvlaki bread|mountain bread|burrito', r'sandwich wrap|chicken wrap|ready to eat|salad\b|chips|corn chips|tortilla chips|tortilla crisps|plastic|cling|foil|baking paper|gift|kit\b(?!.*tortilla)|bowl|bandage', (B, P)),
    'hot-cross-buns': (r'hot cross buns?', r'scroll|loaf|bread\b|muffin|cookie|biscuit|ice ?cream|cereal|chocolate egg', (B,)),
    'roast-chickens': (r'(?:hot )?roast chicken|rotisserie chicken|cooked whole chicken', r'kebabs?|skewers?|chips|crisps|thins|flavoured|seasoning|stuffing|gravy|stock|soup|noodles|crackers|pies?|rolls?|pizza|wraps?|salad|sandwich|marinated|uncooked|raw|portions|pieces|drumsticks|wings|breast|thigh|split|kiev|schnitzel|nuggets|tenders|shredded|sliced|dog|cat|pet|treats|kibble|biscuits|jerky|pate|pouch', ('meat',)),
    'egg-ratings': (r'\beggs\b|\begg\b.*\b(?:dozen|\d+\s*(?:pk|pack))\b|free range|cage free|barn laid', r'chocolate|easter|noodles|pasta|custard|mayo|kinder|cadbury|lindt|creme egg|surprise|bunny|plastic|toy|egg cups|poacher|cooker|timer|beaters|rings|cartons|salad|sandwich|wrap|liquid egg|egg whites|powder|replacer|pasta|tart|fried rice|chicken|meal|nugget|pie|quiche|frittata|bacon and egg|egg and bacon|muffin|roll|bowl|slice|cat|dog|pet', (D,)),
    'sugar': (r'\b(?:white|raw|brown|caster|icing|demerara|coconut|cane)\b.*\bsugar\b', r'free|no added|zero|reduced|less|no sugar|without|low|syrup|cereal|lollies|sugar snap|candy|scrub|wax|cookies?|biscuits?|donut|doughnut|cinnamon', (P,)),
    'protein-powders-compared': (r'protein powder|whey protein|protein isolate|plant protein powder|\bwpi\b|\bwpc\b', r'bars?\b|ball|balls|bites|cookies?|chips|shake ready|ready to drink|rtd|milk \d+ ?ml|yoghurt|pancake|bread|pasta|ice ?cream|cereal|cups?|snack', ('health_vitamins', P, DR)),
}


def _norm(s):
    s = html.unescape(str(s or '')).lower().replace('’', "'").replace('&', ' and ')
    s = re.sub(r"'s\b", 's', s).replace("'", '').replace('-', ' ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', s)).strip()


_RX = {k: (re.compile(inc, re.I), re.compile(exc, re.I) if exc else None, secs) for k, (inc, exc, secs) in CATEGORIES.items()}
HOUSE = {'coles': 'Coles', 'woolworths': 'Woolworths'}


def kinds_of(item):
    """The surveys whose kind of food this special clearly is (usually none or one)."""
    title = html.unescape(str(item.get('title') or ''))
    out = []
    for slug, (inc, exc, secs) in _RX.items():
        if item.get('category') in secs and inc.search(title) and not (exc and exc.search(title)):
            out.append(slug)
    return out


def brand_variants(name):
    """Canstar's brand name -> ([name spellings to find], [words that rule it out]).
    'Blue Ribbon (Streets)' -> ['blue ribbon']; 'Aldi (Elmsbury)' / 'Remano ALDI' -> ['elmsbury'] / ['remano'];
    'Pauls (excludes PhysiCAL, Zymil)' -> ['pauls'] but not the excluded lines."""
    excl = []
    m = re.search(r'\((?:excludes?|excluding)\s+([^)]*)\)', name, re.I)
    if m:
        excl = [_norm(x) for x in re.split(r',|\band\b', m.group(1)) if _norm(x)]
        name = name[:m.start()] + name[m.end():]
    name = re.sub(r'\((?:including|incl\.?)[^)]*\)', ' ', name, flags=re.I)
    inner = re.findall(r'\(([^)]*)\)', name)
    main = _norm(re.sub(r'\(.*?\)|\(|\)', ' ', name))
    if main in ('aldi', '') and inner:
        main = _norm(inner[0])
    main = re.sub(r'(?:^| )aldi(?: |$)', ' ', main).strip()
    if main in ('', 'aldi', 'iga', 'costco', 'other', 'others', 'other brands'):
        return [], excl
    return [main], excl


_COMPAT = re.compile(r'\b(?:nespresso|dolce gusto|k ?cup|keurig|caffitaly|lavazza a modo mio|aeroccino)\s+compatible\b|\bcompatible with \w+(?: \w+)?')


def brand_matches(brand, item):
    """True when the special clearly is this brand (see module notes). "Nespresso compatible" is not Nespresso;
    a brand like 'Starbucks by Nespresso' needs each of its words."""
    t = _COMPAT.sub(' ', _norm(item.get('title')))
    variants, excl = brand_variants(brand)
    if any(re.search(rf'(?:^| ){re.escape(x)}(?: |$)', t) for x in excl):
        return False
    for v in variants:
        house = v.split()[0]
        if house in HOUSE:              # Coles, Woolworths, Coles Bakery...: their own label, at their own store
            if item.get('store') == HOUSE[house] and re.match(rf'{re.escape(v)}(?: |$)', t):
                return True
            continue
        if ' by ' in f' {v} ':
            if all(re.search(rf'(?:^| ){re.escape(w)}(?: |$)', t) for w in v.split() if w != 'by'):
                return True
            continue
        if re.search(rf'(?:^| ){re.escape(v)}(?: |$)', t):
            return True
    return False


def load_taste(path=TASTE_FILE):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('categories') or {}
    except Exception:
        return {}


def _which_brand(item, brands):
    """Place (1-based) of the one brand of this survey the special is, or None. When the name fits several
    brands, the more specific one wins if it contains the other ('Starbucks by Nespresso' over 'Nespresso');
    otherwise it is not clear which brand it is ('L'Or ... Nespresso compatible') and nothing is used."""
    hits = [(i + 1, brand_variants(b)[0][0]) for i, b in enumerate(brands) if brand_matches(b, item)]
    if not hits:
        return None
    hits.sort(key=lambda h: -len(h[1]))
    top = hits[0]
    if any(not set(v.split()) <= set(top[1].split()) for _, v in hits[1:]):
        return None
    return top[0]


def taste_of(item, cats):
    """(place 1-3, survey slug) of the best match, or None."""
    best = None
    for slug in kinds_of(item):
        c = cats.get(slug)
        if not c or len(c.get('brands') or []) < MIN_BRANDS:
            continue
        place = _which_brand(item, c['brands'])
        if place and place <= TOP and (best is None or place < best[0]):
            best = (place, slug)
    return best


def apply_taste(items, cats=None, skip=None):
    """Sets 'tr' (1-3) and 'tc' {s: survey page, y: year, b: brands rated} on matched specials. Returns how many."""
    if cats is None:
        cats = load_taste()
    n = 0
    for it in items:
        it.pop('tr', None)
        it.pop('tc', None)
        if skip and skip(it):
            continue
        got = taste_of(it, cats)
        if got:
            place, slug = got
            c = cats[slug]
            it['tr'] = place
            it['tc'] = {'s': slug, 'y': c.get('year'), 'b': len(c['brands'])}   # page: canstarblue.com.au/groceries/<s>/
            n += 1
    return n
