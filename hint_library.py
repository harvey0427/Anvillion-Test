# ---------------------------------------------------------------------------
# hint_library.py — 3-Stage Escalating Hint Library for Anvillion One-Word Modes
#
#   Stage 1 (RIDDLE) — General poetic riddle (no category, no letters) | Cost: 5 tries
#   Stage 2 (TRAITS) — Category + 2 unguessed semantic traits/links    | Cost: 9 tries
#   Stage 3 (CLUE)   — Curated clue + First/Last letter pattern        | Cost: 13 tries
#
#   Total if all 3 stages are unlocked: 27 of 30 attempts.
# ---------------------------------------------------------------------------
import hashlib
import re

ONE_WORD_HINT_STAGES = [
    {
        "stage": 1,
        "badge": "RIDDLE",
        "label": "GENERAL RIDDLE",
        "short": "Riddle",
        "cost": 5,
        "desc": "A poetic riddle hinting at the word's essence.",
    },
    {
        "stage": 2,
        "badge": "TRAITS",
        "label": "CATEGORY & TRAITS",
        "short": "Traits",
        "cost": 9,
        "desc": "Reveals the category and two unguessed semantic links.",
    },
    {
        "stage": 3,
        "badge": "CLUE",
        "label": "CLUE & PATTERN",
        "short": "Clue + Pattern",
        "cost": 13,
        "desc": "Reveals the direct clue plus first/last letter and length.",
    },
]

# Handcrafted Stage 1 riddles (no category labels, no letter spoilers)
CURATED_RIDDLES = {
    # Descriptive Adjectives
    "vibrant": "I am the pulse in a painting and the spark in a crowd—never faded, never still.",
    "vivid": "I burn clear in memory and leap off the canvas with unmistakable intensity.",
    "ancient": "Empires rose and crumbled while I endured, carrying dust from forgotten ages.",
    "fragile": "Handle me with care; a single careless drop turns my beauty into shards.",
    "fierce": "I show no mercy in the storm or the hunt, driven by untamed intensity.",
    "humble": "I stand in the quiet back row, rich in worth yet never boasting of it.",
    "serene": "No ripple disturbs my surface; I am the hush after every storm passes.",
    "hollow": "My outer shell promises weight, yet tap me once and only echo answers.",
    "opaque": "Light meets me and stops cold—nothing behind me may be seen.",
    "transparent": "I stand right before your eyes, yet let the whole world pass through cleanly.",
    "swift": "Blink once and I have already crossed the horizon ahead of you.",
    "clumsy": "I mean no harm, yet teacups tremble whenever I reach across the table.",
    "bitter": "No sugar hides my bite; I linger sharp and dark upon the tongue.",
    "radiant": "I spill light outward without asking permission, warming every face nearby.",
    "stubborn": "Push as hard as you wish—my heels are planted and I will not budge.",
    "curious": "Every closed door is an invitation to me, and every answer breeds another question.",
    "scarce": "Seekers cross deserts for a handful of me, for supply barely meets desire.",
    "abundant": "My baskets overflow without end; take your fill and plenty remains.",
    "nimble": "I weave through tight corners with effortless grace and light footsteps.",
    "gloomy": "Low clouds gather wherever I linger, dimming color into heavy gray.",
    "mellow": "Time has softened all my sharp edges into something smooth and unhurried.",
    "brisk": "I nip at cheeks in autumn air and hurry sluggish feet along the road.",
    "sleek": "Not a single snag breaks my line; I glide through air or water cleanly.",
    "rugged": "Wind and stone carved my rough face, built to outlast gentler things.",
    "vividly": "I paint every detail so sharply it feels alive right before your eyes.",
    "lively": "Wherever I arrive, quiet rooms wake up and feet begin to tap.",
    "bold": "I step forward without flinching, choosing bright strokes over safe shadows.",
    "timid": "A sudden footstep sends me retreating into the quiet safety of the shade.",
    "patient": "I watch seasons turn without tapping my foot, trusting the harvest will come.",
    "clever": "Where brute strength stalls at the lock, I slip through with a quiet twist.",
    "crispy": "Press me between your teeth and I answer with a dry, bright snap.",
    "velvety": "Run a finger across me and meet a hush of plush, shadow-soft smoothness.",

    # Fruits, Vegetables, Foods & Drinks
    "pineapple": "I wear a spiky green crown, hide sweet gold under armor, and thrive in the sun.",
    "banana": "I hang in curved yellow crescents, dressed in a jacket you peel before tasting.",
    "strawberry": "My heart is ruby red, my hat is green, and I wear my tiny seeds on the outside.",
    "watermelon": "A striped green vault holding a cool crimson summer inside.",
    "lemon": "Bright as sunlight, yet a single drop makes your face pucker in surprise.",
    "coconut": "A hairy brown shell from tropical palms that carries both cool drink and crisp meat.",
    "avocado": "I hide a smooth wooden marble inside creamy green treasure.",
    "mango": "Golden flesh clings stubbornly to a flat stone inside my tropical blush.",
    "pomegranate": "Crack open my leathery ruby globe to uncover hundreds of jeweled droplets.",
    "cherry": "A glossy crimson twin dangling from a slender stem with a hard heart inside.",
    "grape": "I grow in crowded purple or green clusters, destined for tables or cellars.",
    "peach": "Velvet skin blushes sunset pink around a wrinkled wooden pit.",
    "apple": "Crisp and orchard-born, I star in pies, cider, and tales of gravity.",
    "orange": "Break my dimpled sunset skin to divide my sweet segments cleanly.",
    "kiwi": "Fuzzy brown coat outside, emerald starburst speckled with black seeds within.",
    "garlic": "Wrapped in papery white cloves, I frighten vampires and awaken every skillet.",
    "onion": "Peel away my papery coats one by one and I will bring tears without sadness.",
    "carrot": "My feathery plume waves above soil while my bright orange taper grows unseen.",
    "broccoli": "I stand on a stout green trunk like a miniature tree meant for dinner.",
    "pumpkin": "Heavy, ribbed, and autumn-orange—carved by candlelight or baked with spice.",
    "potato": "I sleep underground with many eyes that never see, yet feed the whole world.",
    "mushroom": "I have a cap and stem but no leaves or roots, springing up in damp shade.",
    "cinnamon": "Rolled from fragrant tree bark, I turn warm dough and cider into autumn.",
    "chocolate": "Born from bitter tropical pods, roasted and sweetened into universal comfort.",
    "croissant": "A golden crescent of butter folded into dozens of whisper-thin flaky layers.",
    "pizza": "A crisp wheel painted crimson, crowned with melted warmth and shared by slices.",
    "sushi": "Vinegared pearls rolled with ocean ribbons in neat, bite-sized precision.",
    "espresso": "Dark, concentrated, and crowned with golden crema—small in cup, mighty in wakefulness.",
    "honey": "Liquid amber gathered drop by drop from blossoms and sealed in wax vaults.",
    "pretzel": "I tie myself in a salty golden knot before stepping into the oven.",
    "pancake": "Poured flat on a hot griddle, flipped midair, and stacked under warm syrup.",
    "popcorn": "Heat turns my tiny hard kernels inside out into noisy white clouds.",
    "cheese": "Milk transformed by patience and craft into wheels sharp, mild, or melted.",
    "bread": "Water, grain, and warmth rise together into a crusted staple of every table.",
    "coffee": "Roasted dark beans brewed to chase away the morning fog.",
    "tea": "Dried leaves unfurl in steaming water to steep calm into a quiet cup.",

    # Animals, Sea Creatures, Birds & Bugs
    "giraffe": "I browse the treetops from a spotted tower, watching the savanna from above.",
    "elephant": "I carry twin ivory curves, ears like sails, and a memory that outlives years.",
    "penguin": "Dressed in formal black and white, I cannot climb the sky—yet I fly through icy seas.",
    "octopus": "Eight clever arms, three beating hearts, and a cloud of ink when cornered.",
    "chameleon": "My gaze turns two ways at once while my coat borrows the color of my perch.",
    "dolphin": "I speak in clicks and whistles, leaping silver arcs beside ships at sea.",
    "whale": "A living island beneath the waves whose haunting song crosses whole oceans.",
    "shark": "A silent fin slices the tide; rows of blades wait beneath a tireless glide.",
    "jellyfish": "A drifting lantern of translucent glass trailing stinging ribbons in the current.",
    "seahorse": "I wear bony rings, curl my tail around kelp, and let fathers carry the young.",
    "turtle": "I never rent a room—I carry my domed fortress everywhere I crawl or swim.",
    "owl": "Silent feathers, golden lanterns for eyes, and a head that turns through the night.",
    "eagle": "I ride high thermal winds with razor sight, crowned sovereign of mountain cliffs.",
    "flamingo": "I stand balanced on a single stilt, blushing pink from the waters I filter.",
    "peacock": "I unfold a shimmering fan of a hundred painted eyes whenever I wish to dazzle.",
    "hummingbird": "A jewel suspended in midair whose wings blur into a whisper beside blossoms.",
    "kangaroo": "I travel in springing arcs across red plains with a warm pocket for my young.",
    "koala": "I hug eucalyptus branches high above ground, dozing through most of the day.",
    "panda": "Clad in gentle ink and snow, I spend peaceful hours snapping bamboo stalks.",
    "tiger": "Burning orange stripes slip silently through tall shadows on padded paws.",
    "lion": "Crowned with a golden mane, my thunder rolls across the dusk plains.",
    "wolf": "I run with my kin beneath silver moons, calling across frost-bitten pines.",
    "fox": "Clever, russet-coated, and fleet, with a white-tipped brush vanishing into brush.",
    "bear": "Heavy-pawed fisher of summer rivers who sleeps through winter's deepest snow.",
    "camel": "I cross oceans of sand without haste, storing endurance beneath my back.",
    "zebra": "I wear bold ink-and-chalk bars that dazzle pursuers across open grasslands.",
    "cheetah": "Built like a coiled spring, I turn dust into lightning in a few heartbeats.",
    "squirrel": "A bushy-tailed acrobat who buries autumn treasures and forgets half the map.",
    "hedgehog": "Roll me into a frightened ball and I become a thicket of tiny spears.",
    "butterfly": "I begin by crawling, sleep inside a silk chamber, and wake with painted wings.",
    "spider": "I spin geometric silver traps in quiet corners with eight patient legs.",
    "bee": "Striped in gold and soot, I dance directions to blossoms and guard sweet vaults.",
    "ant": "Tiny in frame yet mighty in ranks, I hoist loads many times my own weight.",
    "frog": "I trade a swimming tail for springing legs and sing beside moonlit ponds.",
    "crocodile": "Log-still in muddy shallows, armored in scales with a sudden vise of jaws.",

    # Space, Nature, Weather & Landforms
    "nebula": "A luminous cosmic nursery where drifting dust and gas ignite newborn stars.",
    "eclipse": "One heavenly body steps before another, turning noon into eerie twilight.",
    "comet": "An icy wanderer from the outer dark that grows a glowing tail near the sun.",
    "asteroid": "A scarred rocky nomad tumbling silently along an ancient orbital belt.",
    "galaxy": "A vast spinning pinwheel of billions of suns drifting through deep night.",
    "meteor": "A brief silver scratch across midnight skies, burning bright in its final fall.",
    "aurora": "Silent curtains of emerald and violet fire rippling across polar night skies.",
    "saturn": "A pale giant circling the sun behind icy halos spun into graceful bands.",
    "moon": "A silver mirror hanging in darkness, tugging oceans back and forth each day.",
    "sun": "A furnace hung in empty space whose light feeds every leaf and shadow.",
    "volcano": "A sleeping stone chimney with a molten heart that wakes in ash and thunder.",
    "glacier": "A frozen river moving slower than sight, carving valleys out of solid granite.",
    "canyon": "Centuries of patient water sliced my towering red walls deep into the earth.",
    "waterfall": "A river that leaps off a cliff in white thunder and rises back as mist.",
    "desert": "Wind sculpts my shifting golden waves beneath a merciless, cloudless dome.",
    "oasis": "An emerald promise of palms and cool springs hidden inside endless dunes.",
    "island": "Land encircled on every compass point by restless blue tides.",
    "archipelago": "A scattered necklace of land-gems resting across open water.",
    "tornado": "A roaring funnel reaching down from bruised clouds to twist the earth.",
    "hurricane": "A vast swirling wheel of wind and rain built around a deceivingly calm eye.",
    "blizzard": "Howling frost and blinding white curtains that erase every road and horizon.",
    "tsunami": "Born from a tremor on the seafloor, I rise into a towering wall at the coast.",
    "rainbow": "Sunlight bends through falling drops to hang a fleeting bridge of seven hues.",
    "lightning": "A jagged spear of sky-fire that splits the dark a heartbeat before thunder speaks.",
    "thunder": "I am the sky's deep drumroll, arriving just behind the flash.",
    "monsoon": "Seasonal winds turn direction and drench parched earth in weeks of heavy rain.",
    "fog": "A cloud that grew tired of the sky and settled softly over roads and harbors.",
    "cactus": "I hoard rare desert rain inside pleated green walls guarded by needles.",
    "bamboo": "Hollow, jointed, and green—I shoot skyward faster than almost any forest kin.",
    "sunflower": "A towering golden medallion that turns its face faithfully toward the light.",
    "rose": "Velvet petals prized for fragrance, yet defended along the stem by sharp thorns.",
    "oak": "From a single small acorn I raise a broad canopy that outlives generations.",
    "willow": "My long green curtains droop gracefully to brush the surface of quiet streams.",

    # Tools, Instruments, Objects, Vehicles & Architecture
    "compass": "Spin me however you wish—my trembling needle still points faithfully homeward.",
    "anvil": "I never swing a blow, yet every glowing blade is shaped upon my iron back.",
    "hammer": "Heavy-headed partner of nails and hot steel, driving force with every arc.",
    "lantern": "A guarded flame carried by hand to carve warm circles out of midnight.",
    "hourglass": "Turn me upside down and watch silent grains measure every fleeting minute.",
    "telescope": "Curved glass draws distant moons and faint stars down to a single eye.",
    "microscope": "I turn a silent drop of pond water into a bustling universe of unseen life.",
    "pendulum": "Bound by gravity, I trace the same steady arc back and forth without tiring.",
    "magnet": "I reach across empty air with invisible hands to pull iron close.",
    "prism": "Feed me plain white sunlight and I split it into a fan of pure colors.",
    "mirror": "I copy every smile and frown in instant silence, yet hold nothing when you leave.",
    "key": "Teeth cut in brass that never bite, built to wake a single sleeping lock.",
    "anchor": "Dropped into dark depths, my curved iron arms hold giant vessels still.",
    "umbrella": "I bloom open only when the sky begins to weep, shielding you beneath ribs.",
    "backpack": "Two straps hug your shoulders while my canvas belly carries your journey.",
    "piano": "Eighty-eight ivory and ebony steps that sing when struck by hidden felt hammers.",
    "violin": "Four taut strings and a horsehair bow coax honey or heartbreak from carved wood.",
    "guitar": "Six strings stretched across a hollow wooden waist, strummed around fires and stages.",
    "trumpet": "Coiled gleaming brass that wakes armies and lights up midnight jazz clubs.",
    "drum": "Stretched skin over a hollow body—the oldest heartbeat of every song.",
    "flute": "No strings, no reeds—just breath dancing across a gleaming silver lip.",
    "harp": "An arched frame of dozens of vertical strings plucked into cascading ripples.",
    "accordion": "Squeeze my pleated ribs like bellows while fingers walk my singing keys.",
    "bicycle": "Two spoked wheels balanced only in motion, powered purely by your own stride.",
    "submarine": "A steel whale that slips beneath waves and watches the surface through a glass eye.",
    "helicopter": "No runway required—whirling overhead blades lift me straight into the clouds.",
    "sailboat": "I borrow the wind in billowing cloth to trace white wakes across blue swells.",
    "train": "Linked iron cars singing a steady rhythm along twin steel ribbons.",
    "lighthouse": "A solitary coastal tower sweeping a bright warning across treacherous waves.",
    "bridge": "I link two parted shores so travelers cross over water without wetting a boot.",
    "castle": "Crowned with stone battlements and moats, I guarded crowns through medieval storms.",
    "pyramid": "Four sloping stone faces meeting at a desert peak to keep ancient rulers timeless.",
    "library": "Quiet aisles where thousands of voices wait patiently between paper covers.",
    "museum": "Halls where vanished centuries, fossils, and masterpieces live behind calm glass.",
    "cathedral": "Soaring arches and stained glass turn ordinary daylight into vaulted awe.",

    # Science, Tech, Minerals, Games & Sports
    "diamond": "Pressure and ages forged plain carbon into the hardest spark on earth.",
    "gold": "Untarnished by rust or time, gleaming warm from riverbeds to royal crowns.",
    "obsidian": "Volcanic fire cooled too fast to crystallize, leaving razor-edged black glass.",
    "emerald": "A deep forest captured inside a translucent green crystal.",
    "gravity": "An invisible tether holding oceans to earth and moons to their silent tracks.",
    "algorithm": "A step-by-step recipe of logic guiding machines from puzzle to answer.",
    "battery": "A sealed pocket of stored lightning waiting to wake silent circuits.",
    "satellite": "A tireless metal sentinel circling high above clouds to relay voices and maps.",
    "robot": "Joints of metal and minds of code built to repeat tireless tasks.",
    "chess": "Sixty-four checkered squares where silent wooden armies fight to corner a king.",
    "origami": "No scissors, no glue—just crisp folds turning one flat square into a crane.",
    "archery": "Bent wood, taut string, and steady breath send feathered shafts toward the ring.",
    "fencing": "Masked duelists trade lightning-quick touches along a narrow strip.",
    "marathon": "Twenty-six punishing miles of grit honoring an ancient messenger's run.",

    # Myths, Emotions & Actions
    "phoenix": "When my bright plumes turn to ash, I rise renewed from my own embers.",
    "dragon": "Scaled wings blot out the sky above hoarded treasure and furnace breath.",
    "unicorn": "A snow-white steed of legend bearing a single spiraled ivory spire.",
    "kraken": "Sailors whisper my name when colossal tentacles rise from abyssal trenches.",
    "sphinx": "Body of a lion, gaze of a guardian, demanding answers to clever riddles.",
    "nostalgia": "A bittersweet ache that paints yesterday's ordinary moments in warm gold.",
    "courage": "Not the absence of fear, but the quiet choice to step forward anyway.",
    "envy": "A green-tinted gaze that measures its own plate only against a neighbor's.",
    "curiosity": "The restless spark that leans closer whenever the world hides a secret.",
    "gratitude": "A warm pause to recognize the gifts already resting in your hands.",
    "whisper": "Words wrapped in breath alone, meant only for the closest ear.",
    "sculpt": "Carve away everything unnecessary until a hidden figure steps out of stone.",
    "orbit": "Falling forever around a giant partner yet never touching down.",
    "forage": "Wander woods and meadows with sharp eyes, gathering nature's hidden bounty.",
}

# Words too generic to help in Stage 2 trait links
_STAGE2_SKIP = {
    "thing", "object", "item", "word", "place", "person", "people", "man", "woman",
    "good", "bad", "great", "little", "big", "small", "old", "new", "make", "use",
    "move", "part", "kind", "type", "way", "time", "day", "world", "life", "like",
}


def _norm(text: str) -> str:
    cleaned = "".join(ch if (ch.isalpha() or ch in " -") else " " for ch in (text or "").lower())
    return " ".join(cleaned.replace("-", " ").split())


def _contains_spoiler(text: str, target: str, target_stems: set) -> bool:
    low = _norm(text)
    nt = _norm(target)
    if not nt:
        return False
    toks = low.split()
    if nt in toks or re.search(rf"\b{re.escape(nt)}\b", low):
        return True
    for st in target_stems:
        if len(st) >= 4 and re.search(rf"\b{re.escape(st)}", low):
            return True
    return False


def _scrub_clause(clause: str, target: str, target_stems: set) -> str:
    """Return a clean phrase if it does not leak the target word."""
    c = (clause or "").strip().rstrip(".")
    if not c or _contains_spoiler(c, target, target_stems):
        return ""
    return c


def compose_riddle(ctx: dict, stems_fn=None) -> str:
    """Return a handcrafted Stage 1 riddle if available, or compose a poetic spoiler-free riddle."""
    target = _norm(ctx.get("target", ""))
    if target in CURATED_RIDDLES:
        return CURATED_RIDDLES[target]

    t_stems = set(stems_fn(target)) if stems_fn else {target}
    cat = (ctx.get("category") or "").lower()
    desc = [w for w in ctx.get("desc", []) if not _contains_spoiler(w, target, t_stems)]
    core = [w for w in ctx.get("core", []) if not _contains_spoiler(w, target, t_stems)]
    loose = [w for w in ctx.get("loose", []) if not _contains_spoiler(w, target, t_stems)]
    clue = _scrub_clause(ctx.get("clue", ""), target, t_stems)

    # Pick deterministic variant per word so the same Daily Word gives every player the same riddle!
    h = int(hashlib.md5(target.encode("utf-8")).hexdigest()[:8], 16)
    traits = []
    for w in desc + core + loose:
        nw = _norm(w)
        if nw and nw not in traits and nw not in _STAGE2_SKIP:
            traits.append(nw)
    t1 = traits[0] if len(traits) >= 1 else ""
    t2 = traits[1] if len(traits) >= 2 else ""
    t3 = traits[2] if len(traits) >= 3 else ""

    # Category-aware poetic riddle templates (never reveal category name verbatim!)
    if any(k in cat for k in ("animal", "creature", "bird", "reptile", "bug")):
        if t1 and t2 and t3:
            opts = [
                f"I move through the wild—{t1} and {t2}, forever linked with {t3}.",
                f"Look closely in nature: I am {t1}, carry a hint of {t2}, and belong near {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Alive and untamed, I am known for being {t1} and tied closely to {t2}."
    elif any(k in cat for k in ("fruit", "vegetable", "dessert", "drink", "bread", "food", "plant", "tree")):
        if t1 and t2 and t3:
            opts = [
                f"Born from soil or kitchen craft—{t1}, {t2}, and never far from {t3}.",
                f"Seek me at the table or grove: {t1} in spirit, {t2} in form, paired with {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Grown or crafted to be savored, I bring together {t1} and {t2}."
    elif any(k in cat for k in ("space", "weather", "landform", "river", "country", "city", "landmark", "place")):
        if t1 and t2 and t3:
            opts = [
                f"Look to the horizon or heavens: I am shaped by {t1}, {t2}, and {t3}.",
                f"Travelers and stargazers know me well—where {t1} meets {t2} beside {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Found across maps or skies, I am defined by {t1} and {t2}."
    elif any(k in cat for k in ("adjective", "feeling", "emotion")):
        if t1 and t2 and t3:
            opts = [
                f"You cannot hold me in your pocket, yet you feel me whenever something is {t1}, {t2}, and {t3}.",
                f"I have no weight or shadow, yet I color the moment with {t1}, {t2}, and {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Unseen yet unmistakable, I live where {t1} meets {t2}."
    elif "verb" in cat or "action" in cat:
        if t1 and t2 and t3:
            opts = [
                f"I happen in motion rather than stillness—linked to {t1}, {t2}, and {t3}.",
                f"You cannot frame me on a wall; you do me through {t1}, {t2}, and {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"I exist only when put into motion, bound to {t1} and {t2}."
    elif any(k in cat for k in ("tool", "instrument", "vehicle", "clothing", "kitchen", "gadget", "weapon", "building", "room")):
        if t1 and t2 and t3:
            opts = [
                f"Shaped by human hands for a clear purpose—{t1}, {t2}, and paired with {t3}.",
                f"I wait quietly until needed, uniting {t1}, {t2}, and {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Crafted to serve a clear role, I bring together {t1} and {t2}."
    elif any(k in cat for k in ("myth", "historical", "era", "holiday", "festival", "literary", "music", "game", "sport")):
        if t1 and t2 and t3:
            opts = [
                f"Stories and traditions keep my name alive—woven from {t1}, {t2}, and {t3}.",
                f"Crowds or chronicles remember me well, marked by {t1}, {t2}, and {t3}.",
            ]
            return opts[h % len(opts)]
        if t1 and t2:
            return f"Celebrated in lore or arena, I stand where {t1} meets {t2}."

    # Universal poetic fallback (always spoiler-free!)
    if t1 and t2 and t3:
        return f"I am woven from {t1} and {t2}, often found close to {t3}."
    if t1 and t2:
        return f"Think of what unites {t1} and {t2}—there you will find my name."
    if clue:
        return f"What am I? Think of: {clue[0].lower() + clue[1:]}."
    return "I hide in plain sight—follow the heat of traits and cousins to draw me out."


def format_letter_pattern(target: str) -> str:
    """Format Stage 3 masked letter pattern: e.g. 'vibrant' -> 'V _ _ _ _ _ T (7 letters)'."""
    parts = [p for p in _norm(target).split() if p]
    if not parts:
        return ""
    masked_parts = []
    for p in parts:
        if len(p) <= 2:
            masked_parts.append(p[0].upper() + " " + "_ " * max(0, len(p) - 1))
        else:
            middle = " ".join("_" for _ in range(len(p) - 2))
            masked_parts.append(f"{p[0].upper()} {middle} {p[-1].upper()}")
    pattern = "   ".join(m.strip() for m in masked_parts)
    if len(parts) == 1:
        return f"{pattern} ({len(parts[0])} letters)"
    lens = ", ".join(str(len(p)) for p in parts)
    return f"{pattern} ({len(parts)} words: {lens} letters)"


def get_stage_meta(stage: int):
    for item in ONE_WORD_HINT_STAGES:
        if item["stage"] == stage:
            return dict(item)
    return None


def get_staged_hint(stage: int, ctx: dict, tried_words: list, engine: dict, stems_fn=None, same_word_fn=None) -> dict:
    """
    Generate the exact staged hint payload for Stage 1 (Riddle), Stage 2 (Category + Traits),
    or Stage 3 (Curated Clue + Letter Pattern).
    """
    meta = get_stage_meta(stage)
    if not meta:
        return None

    target = ctx.get("target", "")
    t_stems = set(stems_fn(target)) if stems_fn else {_norm(target)}
    cat = ctx.get("category", "")
    clue = (ctx.get("clue") or "").strip()

    if stage == 1:
        text = compose_riddle(ctx, stems_fn=stems_fn)
    elif stage == 2:
        # Category + up to 2 unguessed, non-repetitive semantic traits/links
        tried_norm = [_norm(w) for w in (tried_words or [])]
        cat_stems = set(stems_fn(cat)) if stems_fn else set(_norm(cat).split())
        shown_stems = set(t_stems) | cat_stems
        for tw in tried_norm:
            shown_stems |= (set(stems_fn(tw)) if stems_fn else {tw})

        w2i = engine.get("w2i", {}) if isinstance(engine, dict) else {}
        picked = []
        for pool in (ctx.get("core", []), ctx.get("desc", []), ctx.get("loose", [])):
            for w in pool:
                nw = _norm(w)
                if not nw or nw in _STAGE2_SKIP or nw in picked:
                    continue
                if w2i and nw not in w2i:
                    continue
                if same_word_fn and any(same_word_fn(nw, tw) for tw in tried_norm):
                    continue
                ws = set(stems_fn(nw)) if stems_fn else {nw}
                if ws & shown_stems:
                    continue
                picked.append(nw)
                shown_stems |= ws
                if len(picked) >= 2:
                    break
            if len(picked) >= 2:
                break

        if picked:
            text = f"Category: {cat} · Linked to: {', '.join(picked)}"
        else:
            text = f"Category: {cat}"
    else:
        # Stage 3: Specific curated clue + First/Last letter pattern + length
        pat = format_letter_pattern(target)
        if clue and not _contains_spoiler(clue, target, t_stems):
            text = f"{clue} · {pat}"
        else:
            text = f"Pattern: {pat}"

    return {
        "stage": meta["stage"],
        "badge": meta["badge"],
        "label": meta["label"],
        "cost": meta["cost"],
        "text": text,
    }

# Merge riddles for expanded word library cleanly (never overwrites existing riddles)
try:
    import word_expansion as _we
    for _k, _v in getattr(_we, "EXTRA_RIDDLES", {}).items():
        CURATED_RIDDLES.setdefault(_k, _v)
except Exception:
    pass
