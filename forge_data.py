# ---------------------------------------------------------------------------
# ANVILLION - category, clue & semantic descriptor data
#
# Format:
#   == <level> | <general category shown to the player>
#   <target>: <vague clue> | <direct adjectives/descriptors> | <core associations> | <loose associations>
#
# level 1 = easy, 2 = medium, 3 = hard / niche.
# DESCRIPTORS directly describe the target (adjectives, traits, colors, materials).
# CORE related words are strongly tied to the target (come out hot).
# LOOSE related words are secondary connections (come out warm).
# ---------------------------------------------------------------------------
import hashlib

CLUES_TEXT = """
== 1 | A fruit
strawberry: Dotted across its skin | red sweet juicy soft small fresh ripe edible tangy | seed red sweet jam shortcake | berry juicy cream
banana: Travels in a bunch | yellow sweet soft curved tropical ripe edible smooth | yellow peel monkey split bunch | potassium smoothie bread
apple: Often baked or pressed | red green sweet crisp crunchy round fresh edible firm | red tree pie cider orchard | core juice worm
orange: Divided neatly inside | orange sweet tangy juicy citrus round fresh edible bright | peel juice citrus segment round | vitamin tangerine color
grape: Grows in hanging clusters | purple green sweet juicy small round fresh edible smooth | vine wine raisin purple bunch | juice seedless vineyard
pineapple: Tough outside, bright inside | yellow tropical sweet tangy juicy spiky rough prickly edible | tropical spiky crown juicy tangy | hawaii pizza coconut
watermelon: Mostly water by weight | green red sweet juicy huge large heavy round fresh edible | summer seed rind picnic green | juicy slice red
cherry: Comes with a tiny stone | red sweet small round juicy smooth bright fresh edible | pit stem red blossom sweet | pie sundae tart
mango: Soft flesh around a flat core | orange yellow tropical sweet juicy soft smooth ripe edible | tropical sweet orange juice summer | smoothie ripe fruit
pomegranate: Holds dozens of ruby pockets | red ruby tart sweet juicy round hard seeded edible | seeds ruby red juice tart | autumn bowl peel
apricot: Velvety skin with a warm hue | orange yellow sweet soft small velvet smooth ripe edible | peach plum pit dried jam | orchard sweet summer
fig: Soft inside with a papery skin | purple sweet soft small ripe edible seeded | sweet purple tree seed dried | orchard jam fruit
pear: Narrow at the top, full at the base | green yellow sweet juicy soft curved smooth ripe edible | green orchard tree sweet crisp | fruit juice stem
peach: Soft skin hiding a hard core | orange pink sweet juicy soft fuzzy round ripe edible | pit summer pie sweet orchard | soft juice ripe

== 1 | A sport
soccer: Played mostly without hands | fast outdoor team athletic competitive global active | goal kick pitch goalkeeper striker | football referee penalty
basketball: Fast pace on polished wood | fast indoor tall athletic competitive team bouncy | hoop dunk court dribble net | nba shoot rebound
tennis: Points won across a low barrier | fast outdoor competitive athletic agile solo | racket net serve court wimbledon | match volley ace
baseball: Built around four corners | outdoor team strategic classic american athletic | bat pitcher inning glove diamond | homerun mitt stadium
volleyball: Kept off the floor by a team | fast team indoor outdoor athletic sandy | spike net beach serve court | set block team
golf: Lower numbers win the day | slow quiet outdoor calm green scenic strategic | club hole tee course putter | caddie green birdie
rugby: Heavy contact with an odd shape | rough tough physical heavy outdoor team fierce | scrum try tackle oval ruck | league tournament pitch
cricket: Long matches with wooden targets | slow long outdoor strategic team british classic | bat wicket bowler stumps innings | pitch england umpire
boxing: Rounds fought inside ropes | fierce physical violent tough fast competitive indoor | ring punch gloves knockout fighter | belt heavyweight bout
fencing: Quick lunges with a thin blade | fast sharp agile classical competitive indoor defensive | sword foil mask duel point | olympics parry touch
archery: Focus on stillness and release | quiet calm precise still sharp ancient outdoor | bow arrow target aim draw | string range sport
badminton: Played with a light feathered piece | fast light indoor agile quick competitive | racket net court smash rally | indoor light birdie

== 1 | An animal on land
cow: Commonly kept in pastures | large heavy slow gentle domestic farm spotted white black terrestrial | milk moo udder dairy barn | beef grass bull
pig: Known for rooting in soil | pink fat round domestic farm muddy noisy terrestrial | oink mud bacon snout pen | pork farm piglet
sheep: Trimmed once a year | white fluffy woolly soft gentle domestic farm terrestrial | wool lamb flock shepherd baa | farm graze mutton
horse: Historically built for travel | fast strong tall graceful domestic wild brown terrestrial | saddle gallop hooves stable mane | ride cowboy pony
goat: Comfortable on steep ledges | stubborn agile horned bearded domestic mountain terrestrial | horns beard cheese climb milk | kid farm mountain
donkey: Known for stubborn endurance | stubborn slow gray brown domestic sturdy strong terrestrial | ears bray carry stubborn mule | farm cart pack
camel: Built to cross dry expanses | tall brown dry desert arid sturdy slow terrestrial | desert hump sand caravan dry | oasis ride dune
elephant: Never forgets its herd | huge giant heavy gray strong smart wild terrestrial | trunk ivory tusk ears giant | safari africa herd
giraffe: Feeds far above the ground | tall towering long spotted yellow brown wild african slender terrestrial | tall neck spots africa leaves | savanna zoo height
kangaroo: Carries its young while moving | tall fast agile wild australian bouncy brown terrestrial | pouch jump australia hop tail | outback kick mammal
badger: Digs deep underground homes | wild fierce nocturnal striped burrowing underground furry terrestrial | burrow stripe nocturnal claws woods | forest dig fierce
porcupine: Best left untouched by predators | spiky prickly sharp defensive nocturnal wild brown terrestrial | spikes sharp defense woods rodent | spines mammal tail
hedgehog: Curls tight when threatened | small spiky prickly nocturnal round cute timid terrestrial | spines small nocturnal ball garden | mammal pet curl
raccoon: Washes its meals under moonlight | nocturnal clever masked striped gray furry wild terrestrial | mask nocturnal bandit tail woods | paws forest fur

== 1 | A tool or workshop item
hammer: Relies on momentum and weight | heavy hard iron steel wooden blunt loud sturdy manual | nail strike mallet claw pound | thor construction swing
screwdriver: Works through twisting motion | metal steel long thin pointed manual mechanical | screw twist turn flathead phillips | handle tighten metal
wrench: Made to grip flat sides | heavy metal steel iron hard flat mechanical sturdy | bolt nut tighten spanner socket | plumber mechanic turn
pliers: Multiplies the grip of your hand | metal steel sharp hinged mechanical sturdy small | grip pinch wire bend pull | jaws pincers handle
saw: Leaves dust behind its path | sharp jagged toothed metal steel loud cutting rough | blade teeth cut wood sawdust | carpenter lumber edge
drill: Spins fast to open a path | loud fast electric spinning sharp metal powerful | bit hole bore power rotate | cordless motor shop
chisel: Shapes hard material bit by bit | sharp flat metal steel angled hard manual | carve wood sculptor mallet blade | sharp stone engrave
level: Tells you when things are even | flat straight horizontal accurate precise measuring | bubble straight flat spirit horizontal | carpenter measure balance
anvil: Built to take heavy blows | heavy hard solid iron metal black dark dense hot forged sturdy | iron forge blacksmith hammer steel | metal heavy strike
bellows: Feeds air into a dying glow | wooden leather airy blowing manual vintage hot | forge air fire wind pump | blacksmith hearth flame
shovel: Moves loose earth in scoops | long metal wooden flat heavy sturdy outdoor manual | dig dirt snow spade handle | garden trench earth
sickle: Curved edge built for harvest | curved sharp metal iron ancient vintage cutting | blade curve harvest grain wheat | farm crop iron
clamp: Holds pieces still while setting | tight strong metal steel heavy mechanical firm | grip press wood hold tight | glue bench steel
hatchet: Compact edge swung with one hand | sharp compact small wooden metal heavy cutting | axe chop wood handle camp | timber blade split

== 1 | A musical instrument
guitar: Frets line its long neck | wooden strings acoustic electric melodic musical popular | strum chord pick fret acoustic | rock band amp
violin: Needs friction to sing | wooden strings classical delicate high melodic orchestral musical | bow fiddle orchestra strings wood | classical concerto music
harp: Tall frame played upright | tall strings golden angelic classical delicate melodic musical | angel pluck heavenly strings frame | ireland orchestra gold
cello: Rests on the floor while played | large wooden strings deep classical orchestral rich musical | bow deep orchestra seated strings | classical solo string
banjo: Bright twang from a round body | round strings loud acoustic lively folk musical | bluegrass twang country pluck strings | appalachian folk pick
ukulele: Small frame with a breezy tone | small light wooden strings cheerful tropical acoustic musical | hawaii four small strum tiny | island beach song
mandolin: Paired strings with a crisp ring | small wooden strings acoustic folk bright melodic musical | italian pluck bluegrass strings folk | music acoustic melody
trumpet: Bright voice pushed through brass | brass golden loud bright shiny metallic jazzy musical | brass horn jazz valves loud | band fanfare notes
saxophone: Reedy voice shaped in curves | brass golden curved smooth jazzy loud shiny musical | jazz brass reed solo smooth | blues club horn
flute: Played sideways on a breath | silver thin light airy high delicate orchestral musical | wind silver airy orchestra piccolo | notes pipe melody
accordion: Breathes in and out to play | loud lively folk pleated musical portable vintage | bellows keys folk squeeze polka | paris button music
bagpipes: Keeps a steady drone going | loud scottish plaid windy traditional folk musical | scotland highland plaid reed wind | tartan drone march
oboe: Double reed with a haunting tone | wooden dark thin haunting classical orchestral musical | orchestra reed classical solo wind | notes pitch tone
harpsichord: Plucks strings from a keyboard | antique baroque classical wooden keyboard plucked musical | baroque keys antique classical piano | music court wire

== 1 | Something in space
mars: Named for an ancient figure | red dusty dry rocky cold rusty planetary space | red rover martian rusty planet | nasa fourth dust
venus: Shines brightly near dusk or dawn | hot bright cloudy dense planetary space | hot goddess morning evening brightest | planet love cloud
jupiter: Dominated by swirling storms | huge giant massive stormy gaseous striped planetary space | giant storm moons gas spot | planet largest roman
saturn: Famous for what circles it | huge giant ringed gaseous golden planetary space | rings giant gas titan planet | orbit tilted sixth
moon: Pulls gently on distant waters | white pale bright round craters nocturnal lunar space | night tide crater lunar phases | full landing orbit
sun: Keeps everything in its path | hot bright burning fiery huge golden solar space | star bright rays solar daylight | hot sunrise eclipse
comet: Visits briefly with a bright trail | icy cold bright fast glowing celestial space | tail icy halley streak orbit | meteor space coma
asteroid: Leftover rock drifting in bands | rocky hard dark cold ancient celestial space | rock belt impact dinosaurs space | meteor crater collision
nebula: Vast cloud where stars begin | vast huge colorful glowing dusty gaseous cosmic space | dust gas space cosmos star | hubble glow galaxy
meteor: Burns briefly across dark skies | fast bright fiery burning rocky falling space | shooting star streak space rock | flash crater fall
eclipse: One shadow hides another body | dark shadowy rare circular celestial solar lunar space | sun moon shadow dark ring | solar lunar rare
aurora: Ribbons of light in cold skies | bright colorful glowing green purple arctic polar nocturnal | northern lights polar glow night | arctic magnetic sky

== 1 | A vegetable or herb
carrot: Grows hidden beneath the soil | orange crunchy crisp hard sweet fresh raw edible | orange root crunch rabbit garden | soup salad sweet
onion: Layered deeply with a sharp bite | white purple pungent sharp layered crisp raw edible | layers tears bulb kitchen chop | garlic soup fry
garlic: Strong scent packed in small cloves | white pungent strong spicy aromatic small edible | cloves bulb vampire aroma spice | kitchen herb roast
potato: Buried starch cooked a dozen ways | brown starch solid earthy soft heavy edible | mash fry bake starch root | chips skin earth
broccoli: Clusters shaped like tiny trees | green crunchy fresh healthy leafy raw edible | green steam vegetable healthy stalk | garden bowl cook
spinach: Dark leaves that shrink when heated | green leafy soft dark healthy fresh edible | green leaves salad iron healthy | saute soup garden
celery: Crisp pale stalks with little weight | green crisp crunchy light fresh pale watery edible | crunch green stalk soup dip | salad fiber fresh
cucumber: Cool and crisp inside green skin | green cool crisp watery fresh smooth raw edible | green salad pickle cool slice | water fresh garden
artichoke: Protected by layered pointed leaves | green spiky layered tough leafy fresh edible | leaves heart dip vegetable stem | mediterranean boil green
asparagus: Tall slender spears harvested early | green tall thin slender fresh tender edible | green spears spring grill vegetable | stalk bundle roast
rhubarb: Tart red stalks used in desserts | red tart sour tangy crisp leafy edible | pie tart stalk red sweet | garden sour stem
parsley: Bright green garnish found on plates | green fresh leafy fragrant delicate herbal edible | herb green leaf garnish kitchen | chop fresh spice

== 1 | A piece of clothing
sock: Almost always bought in pairs | soft knitted warm cotton wool small wearable indoor | pair wool toes ankle holes | laundry foot stocking
boot: Built for rough weather or ground | heavy sturdy tough leather waterproof tall outdoor wearable | leather hiking cowboy winter waterproof | mud kick snow
sandal: Leaves much of the foot open | open light flat casual summer outdoor wearable | summer straps flip beach open | toes foot greek
slipper: Meant to stay indoors | soft cozy warm fluffy indoor flat comfortable wearable | indoor cozy house fuzzy bedroom | comfortable slip soft
sneaker: Cushioned for speed and comfort | soft athletic light casual comfortable sporty wearable | running rubber trainers athletic laces | tennis comfort foot
scarf: Wrapped loosely against a chill | long soft warm knitted wool cozy winter wearable | neck wool winter knit warm | cloth wrap cold
beret: Soft flat cap tilted on the head | soft flat round french woolen stylish wearable | hat french wool artist round | paris cap style
fedora: Brimmed hat with a creased crown | classic vintage formal felt stylish wearable | hat brim detective classic felt | style vintage crown
kimono: Wrapped robe tied with a wide band | long silky colorful traditional japanese loose wearable | japan silk robe sash traditional | sleeve garment cloth
tuxedo: Reserved for formal evenings | black formal elegant classic sharp stylish wearable | suit formal black tie wedding | bow jacket dinner
cardigan: Open-front knit worn in layers | soft warm knitted wool cozy casual wearable | sweater wool buttons knit warm | cozy layer shirt
apron: Tied on before messy work | protective cloth flat domestic kitchen wearable | kitchen cook cloth waist stain | chef bake pocket
cloak: Draped wide across the shoulders | long dark flowing hooded medieval warm wearable | cape hood mantle dark travel | fantasy wool wrap
turban: Long cloth wound around the head | long wrapped cloth traditional colorful wearable | wrap cloth head silk traditional | scarf crown fold

== 1 | A tree or plant
oak: Heavy timber with lobed leaves | tall strong heavy sturdy ancient woody green terrestrial | acorn wood strong forest tree | bark shade mighty
pine: Stays green through bitter frost | tall green spiky evergreen fragrant wintry woody terrestrial | needles cone evergreen forest resin | winter wood scent
willow: Long slender branches bending low | tall graceful slender flexible weeping green terrestrial | weeping river bank tree lean | flexible water green
maple: Leaves flare bright before falling | tall red orange leafy sweet woody terrestrial | syrup canada leaf autumn tree | red wood sap
birch: Pale bark peeling in thin strips | tall white pale thin slender woody northern terrestrial | white bark forest paper tree | northern wood slender
cedar: Fragrant wood shunned by moths | tall fragrant red evergreen woody sturdy terrestrial | wood scent evergreen forest chest | plank red tree
bamboo: Hollow stalks that shoot up fast | tall green hollow fast straight flexible woody terrestrial | panda asia hollow stalk green | reed wood fast
cactus: Stores precious water behind needles | spiky prickly thorny dry arid green sharp hot desert terrestrial | desert spines dry sand arid | green sharp plant
fern: Unfurls feathery fronds in damp shade | green leafy delicate damp shady ancient terrestrial | forest green shade leaf moss | damp spore plant
orchid: Prized blooms with delicate symmetry | delicate exotic colorful tropical fragrant floral | flower tropical exotic bloom pot | greenhouse rare plant
clover: Low carpet occasionally bringing luck | small green lucky soft low wild terrestrial | leaf green four irish meadow | grass shamrock field
lavender: Scented purple spikes used for calm | purple fragrant calm aromatic floral herbal | purple herb aroma flower oil | soap scent garden

== 1 | A dessert or sweet
cake: Layered and frosted for milestones | sweet soft fluffy baked frosted rich edible | birthday frosting bake sweet slice | candle party oven
pie: Filling tucked inside a golden crust | sweet warm flaky baked crusty fruity edible | crust apple bake slice oven | fruit warm sweet
cookie: Baked flat in warm batches | sweet crisp crunchy baked flat small edible | chocolate chip bake oven sweet | dough crisp snack
brownie: Dense dark squares cut from a pan | sweet rich dark dense soft baked chocolate edible | chocolate fudge square bake rich | cocoa sweet dessert
cheesecake: Velvety chill over a crushed base | sweet creamy rich smooth cold soft edible | cream cheese crust dessert slice | rich sweet cake
custard: Silky comfort thickened slowly | sweet creamy smooth soft yellow rich edible | egg cream vanilla pudding sweet | dessert spoon smooth
fudge: Rich confection cut into small bites | sweet rich dense thick soft brown edible | chocolate butter sugar dense candy | sweet square rich
pudding: Soft spoonable comfort served warm or cool | sweet soft smooth creamy warm cold edible | dessert cream chocolate spoon soft | sweet bowl milk
gingerbread: Spiced dough cut into familiar shapes | sweet spicy crisp baked brown warm edible | spice cookie holiday winter bake | molasses sweet house
caramel: Darkened sweetness melted slowly | sweet golden sticky smooth rich melted edible | sugar butter golden sweet candy | sauce sticky rich
donut: Sweet ring dipped or dusted | sweet soft round fried glazed sugary edible | hole glazed sprinkles fried sugar | coffee cop jelly
waffle: Pockets built to hold syrup | sweet crisp warm golden flat baked edible | grid syrup batter iron belgian | breakfast crisp pancake

== 1 | A land vehicle
bicycle: Powered purely by steady rhythm | light fast quiet thin manual mechanical outdoor | pedal wheels chain frame ride | bike helmet road
motorcycle: Lean and loud on open asphalt | fast loud heavy sleek motorized outdoor | bike engine helmet two wheels | leather ride fast
tractor: Slow torque built for heavy soil | slow heavy loud strong muddy rugged outdoor | farm plow field wheels diesel | harvest rural mud
locomotive: Pulls long lines along iron rails | heavy huge loud long iron steel fast industrial | train steam rail engine track | freight whistle steel
ambulance: Clears traffic when every second matters | fast loud urgent white bright medical protective | siren emergency hospital rescue medic | lights urgent van
limousine: Stretched long for formal arrivals | long black formal luxurious smooth heavy sleek | luxury car chauffeur long black | stretch ride vip
scooter: Light frame weaving through tight streets | small light fast compact nimble urban | kick wheel handle urban motor | small ride city
snowmobile: Built to skim across deep drifts | fast loud cold snowy wintry rugged outdoor | winter snow track ski sled | cold ride trail
stagecoach: Horse-drawn cabin from dusty trails | wooden antique vintage slow dusty historic | horses carriage wagon western wheels | mail travel old
streetcar: Glides through avenues on overhead wires | long electric urban vintage rhythmic metallic | tram rail city trolley electric | track bell ride
minivan: Boxy space built around family trips | large boxy spacious practical family smooth | car seats sliding family road | cargo van travel

== 2 | A kitchen or cooking item
whisk: Built to trap air in liquids | light metallic wire thin manual curved kitchen | eggs beat cream wire fluffy | mix batter balloon
spatula: Flat edge made for lifting | flat thin flexible smooth manual kitchen | flip scrape spread rubber batter | pancake frosting turner
sieve: Lets fine things pass through | round fine mesh metallic light kitchen | flour sift strain fine mesh | powder sugar drain
mixer: Does heavy stirring without effort | loud electric heavy fast mechanical kitchen | dough stand beat blend electric | batter cake whip
tray: Carries many small pieces at once | flat wide metallic rectangular smooth kitchen | sheet cookies bake flat oven | serve pan metal
scale: Keeps proportions exact | flat accurate precise measuring small kitchen | weigh grams measure ounces flour | kitchen accurate balance
thermometer: Tells when the inside is ready | thin sharp accurate precise hot measuring scientific | temperature degrees probe oven candy | meat accurate heat
kettle: Whistles when the wait is over | hot round loud steamy metallic boiling kitchen | boil water tea steam pot | hot stove metal
skillet: Heavy flat pan that holds heat | heavy flat black iron hot solid metallic kitchen | fry iron pan cook sizzle | stove butter cast
cauldron: Deep heavy vessel hung over flame | heavy deep black iron hot ancient round boiling | pot brew iron stew witch | boil fire black
cleaver: Broad heavy blade for tough cuts | sharp heavy broad flat metallic steel cutting | knife butcher chop meat heavy | steel board slice
toaster: Drops bread down and pops it back | hot electric metallic compact square kitchen | bread brown breakfast kitchen heat | crisp slice slot

== 2 | A weather event or climate
rain: Falls steadily from overcast skies | wet damp cool gray liquid falling cloudy | umbrella drops wet puddle cloud | storm shower monsoon
snow: Blankets everything in quiet white | cold white icy soft quiet freezing wintry | flakes cold white winter shovel | snowman sled ski
thunder: Arrives moments after a flash | loud booming noisy dark stormy dramatic | lightning boom storm rumble clap | loud sky roar
fog: Turns nearby shapes into silhouettes | opaque misty hazy thick gray damp quiet cloudy | mist thick visibility haze cloud | foggy damp gray
hail: Solid pellets falling out of season | cold icy hard frozen noisy stormy falling | ice stones pellets storm falling | dent cars sky
tornado: Narrow column of violent spin | fast violent loud spinning dark destructive windy | twister funnel wind spinning destroy | kansas storm air
drizzle: Too fine to soak you quickly | wet light fine misty gentle damp gray | light mist fine rain gentle | damp wet cloud
blizzard: Blinding wind paired with deep cold | cold icy snowy freezing fierce blinding windy | whiteout storm snow wind heavy | arctic freezing cold
monsoon: Seasonal winds bringing heavy deluges | wet heavy stormy tropical windy seasonal rainy | rain season asia storm wind | wet flood tropical
cyclone: Giant spiral born over warm seas | violent fast spinning huge wet stormy windy | hurricane storm wind eye ocean | spin flood coast
drought: Months pass without relief from above | dry arid hot parched dusty barren sunny | dry desert barren water parched | crack heat dust
sleet: Halfway between liquid and ice | cold wet icy freezing slippery slush wintry | freeze rain winter slush cold | slippery storm wet

== 2 | A job or role
doctor: Listens closely for hidden signs | smart medical caring skilled professional clinical | stethoscope patient medicine coat clinic | health prescription care
nurse: Keeps watch through long shifts | caring gentle attentive medical clinical helpful | patient care ward shift needle | hospital uniform caring
surgeon: Works with precision under bright lights | skilled precise sharp medical clinical steady | scalpel operation operating surgery scrubs | skilled cut theater
pharmacist: Checks formulas behind a counter | precise medical scientific careful clinical | pills prescription drugs medicine pharmacy | counter dispense chemist
paramedic: Arrives first when seconds count | fast urgent brave medical protective helpful | ambulance emergency rescue stretcher resuscitation | siren crash urgent
midwife: Guides a brand-new arrival | caring gentle medical supportive patient | birth baby delivery pregnant labor | nurse maternity newborn
blacksmith: Shapes raw metal with heat | strong hot heavy fiery metallic skilled | forge anvil hammer iron fire | steel spark craft
carpenter: Turns rough timber into structure | skilled manual wooden sturdy practical | wood saw hammer nails build | craft bench lumber
plumber: Keeps hidden passages flowing | practical skilled manual wet mechanical | pipe wrench water leak drain | sink fix metal
architect: Draws spaces long before they stand | creative precise structural artistic modern | building design blueprint structure plan | draft stone tower
curator: Decides what deserves a spotlight | artistic scholarly cultured careful historical | museum art gallery exhibit archive | collection display history
coroner: Looks for answers after the end | scientific forensic grim clinical analytical | autopsy death forensic medical inquiry | body cause exam
diplomat: Speaks carefully between rival sides | calm polite strategic formal global | embassy treaty foreign peace envoy | nation talks state
janitor: Keeps a building running after hours | quiet helpful nocturnal practical clean | clean broom mop floor keys | school night hall

== 2 | A part of the human body
knee: Takes the shock of every step | hard bony hinged curved lower | bend joint kneel cap leg | bone pain jump
ankle: Easily rolled on uneven ground | flexible narrow bony lower fragile | foot sprain joint twist bone | leg walk tendon
hip: Pivots the weight of the torso | wide strong bony curved central | joint pelvis replacement swivel waist | leg dance thigh
elbow: Sharp hinge midway down a limb | sharp bony hinged angular | arm bend joint funny bone | tennis nudge sleeve
wrist: Flexible bridge before the fingers | narrow flexible slender bony delicate | hand watch joint bracelet carpal | arm sprain bone
shoulder: Carries burdens and swings wide | broad strong wide upper | arm joint blade carry shrug | rotate cuff pad
spine: Stacked column running down the center | long central hard bony vertical strong | back bone nerve posture vertebrae | skeleton cord neck
skull: Hard shell guarding what matters most | hard bony round hollow protective white | head bone brain skeleton helmet | face jaw bone
rib: Curved bone forming a protective cage | curved thin bony protective hard | chest cage bone lung torso | breath side heart
femur: Longest single support in the frame | long strong heavy hard bony thick | thigh leg bone hip strong | muscle walk skeleton
cornea: Clear window at the very front | clear transparent delicate curved optical thin | eye lens vision sight light | pupil tear glass
tendon: Tough cord linking pull to motion | tough elastic fibrous strong flexible | muscle bone joint stretch tear | heel ankle cord

== 2 | A water or air vehicle
boat: Simple craft built to stay afloat | floating wooden buoyant aquatic outdoor | sail row water dock fishing | lake captain paddle
yacht: Built more for leisure than cargo | luxurious white large sleek floating aquatic | luxury sail rich marina cruise | billionaire sea deck
canoe: Narrow hull moved by hand | narrow light long quiet wooden floating aquatic | paddle river rowing narrow wilderness | camping lake kayak
kayak: Low seat slicing through swift currents | narrow fast low sleek agile floating aquatic | paddle river rapids sit whitewater | canoe sport single
ferry: Runs back and forth on a timetable | large heavy slow public floating aquatic | passengers crossing commuters port car | island boat terminal
submarine: Vanishes beneath the waves | dark heavy underwater deep silent metallic aquatic | underwater periscope torpedo dive navy | sonar depth sea
raft: Flat platform riding the current | flat buoyant slow rough floating aquatic | float river logs rescue inflatable | rapids survival drift
gondola: Glides slowly along narrow channels | long narrow black slow romantic wooden aquatic | venice canal boat pole italy | water song narrow
catamaran: Balanced across two parallel hulls | fast wide twin sleek floating aquatic | sail twin boat ocean speed | water wind deck
trawler: Drags heavy gear across the deep | heavy sturdy slow rugged floating aquatic | fishing net sea boat ocean | catch hull crew
schooner: Tall rigged vessel driven by wind | tall wooden classic windy graceful floating aquatic | sail mast ship sea wind | wooden deck ocean
zeppelin: Giant frame kept aloft by gas | huge giant slow buoyant floating aerial vintage | airship blimp helium sky float | flight german rigid
glider: Rides invisible currents with no engine | light quiet sleek graceful soaring flying | wing sail sky wind silent | flight air soar
biplane: Stacked wings from an earlier era | vintage antique open loud flying aerial | vintage flight wings propeller air | pilot sky plane

== 2 | A sea creature
shark: Rarely stops moving in the deep | fierce fast sharp predatory large gray wild aquatic | fin teeth predator jaws bite | great ocean swim
whale: Rises briefly for a massive breath | huge giant massive heavy gentle deep blue aquatic | blue huge blowhole humpback giant | song sea migrate
dolphin: Hunts in groups using echoes | smart fast playful sleek friendly smooth gray aquatic | smart flipper jump pod echolocation | porpoise playful trick
octopus: Squeezes through impossibly narrow gaps | smart soft flexible eight clever aquatic | tentacles eight ink arms suction | squid clever camouflage
crab: Prefers to scuttle sideways | hard armored red small spiky sideways coastal aquatic | claws pinch shell sideways beach | lobster seafood pincers
jellyfish: Drifts wherever the current pulls | soft transparent translucent clear drifting stinging aquatic | sting tentacles transparent bloom drift | float sea medusa
seahorse: Swims upright with a curled anchor | tiny small delicate upright curved slow aquatic | tiny upright male pregnant tail | coral horse ocean
starfish: Regrows what it loses to danger | flat slow colorful spiky rough coastal aquatic | arms five regenerate tide pool | sea beach rock
squid: Shoots backward in a dark cloud | fast sleek soft dark deep aquatic | tentacles ink ocean deep giant | sea fast swim
lobster: Armored crawler prized in kitchens | hard armored red heavy clawed aquatic edible | claws shell red trap seafood | ocean boil butter
stingray: Flat glider hugging the sandy floor | flat smooth wide gliding venomous aquatic | tail flat ocean barb glide | sand water wing
manatee: Gentle grazer drifting in warm shallows | large slow gentle gray peaceful warm aquatic | sea cow gentle florida water | slow mammal river
orca: Black-and-white hunter of cold seas | huge fast black white fierce predatory smart aquatic | whale killer pod ocean fin | sea hunt mammal
oyster: Builds something precious around grit | hard rough gray small stationary coastal aquatic edible | pearl shell sea bed raw | ocean rock food

== 2 | A bird
eagle: Watches the valley from high thermals | fierce sharp strong large soaring wild flying | talon wing soar prey bald | mountain feather sky
owl: Hunts silently after dusk | quiet silent nocturnal wise feathered wild flying | night hoot feather forest eyes | wise wing mouse
penguin: Flies better underwater than in air | black white cold icy aquatic swimming waddle | ice antarctica waddle tuxedo swim | cold snow bird
flamingo: Balances effortlessly on one leg | pink tall slender graceful tropical colorful | pink tall lagoon feather water | tropical neck flock
peacock: Displays an extravagant fan | colorful bright blue green proud ornate feathered | feathers tail blue pride plume | bird spread bright
pelican: Scoops its meal in a wide pouch | large white coastal scooping wide flying aquatic | beak fish coast water scoop | sea wing dive
albatross: Spends years gliding above open ocean | huge large white soaring gliding oceanic flying | wingspan sea flight wind ocean | sailor glide bird
hummingbird: Beats its wings into a blur | tiny small fast bright colorful hovering flying | tiny nectar hover flower fast | wing sweet bird
woodpecker: Announces itself with steady tapping | loud rhythmic red black sharp forest flying | tree beak knock forest bark | bird head wood
vulture: Circles patiently above dry ground | large dark bald soaring patient wild flying | desert wings carcass soar sky | bald bird prey
falcon: Drops from the sky at blinding speed | fast swift fierce sharp predatory agile flying | dive prey hunt wings fast | peregrine bird sky
swan: Glides gracefully across still ponds | white graceful long peaceful smooth aquatic flying | white neck lake grace feather | water duck bird
stork: Famous in folklore for deliveries | tall white long slender graceful flying | baby nest tall legs beak | chimney wing white
parrot: Repeats sounds heard from others | colorful bright loud smart tropical green flying | mimic tropical colorful beak talk | jungle cage wing

== 2 | A drink or beverage
coffee: Brewed dark to start the day | hot dark black bitter warm aromatic liquid edible | bean roast caffeine mug morning | espresso cup bitter
tea: Steeped gently in hot water | hot warm calm herbal green fragrant liquid edible | leaf cup kettle green herbal | brew pot steam
cider: Pressed crisp from autumn harvests | sweet crisp spiced golden cold warm liquid edible | apple autumn sweet spiced drink | orchard jug fresh
lemonade: Balances sharp tang with sweetness | yellow cold sweet sour tart tangy fresh liquid edible | lemon sugar summer cold pitcher | citrus ice yellow
champagne: Saved for moments worth toasting | cold golden sparkling bubbly sweet festive liquid edible | bubbles toast sparkle france wine | party cork glass
espresso: Small dark shot pulled under pressure | hot dark black bitter strong small liquid edible | coffee shot bitter italian cafe | cup strong dark
bourbon: Aged warm inside charred oak | warm amber brown strong aged sweet liquid edible | whiskey oak kentucky amber barrel | glass spirit drink
tequila: Distilled from desert succulents | clear strong sharp fiery mexican liquid edible | mexico lime salt shot margarita | glass spirit cactus
cognac: Warm amber sipped slowly after dinner | warm amber smooth rich aged liquid edible | brandy france grape oak liquor | glass aged rich
mead: Fermented from a sweet golden source | sweet golden ancient medieval fermented liquid edible | honey medieval viking wine brew | sweet drink tavern
sake: Served either chilled or gently warmed | clear smooth warm chilled japanese liquid edible | rice japan wine cup warm | drink brew clear
cocoa: Rich and comforting on cold nights | hot warm sweet rich brown creamy liquid edible | chocolate warm mug milk sweet | winter cup hot

== 2 | A building or place
lighthouse: Warns travelers away from rocks | tall bright white coastal solitary guiding | beacon coast tower sea beam | cliff ship fog
cathedral: Built to make visitors look upward | tall grand ancient gothic ornate quiet sacred | church gothic spire stained altar | stone bell nave
pagoda: Stacked tiers curving toward the sky | tall tiered wooden ornate asian ancient sacred | temple asia roof tiers wood | shrine garden tower
monastery: Quiet walls set apart from the world | quiet peaceful ancient stone solitary sacred | monk abbey prayer stone cloister | silent hill faith
citadel: Last stronghold overlooking a city | tall strong stone fortified defensive ancient heavy | fortress castle wall hill defense | stone gate guard
aqueduct: Carries life across wide valleys | long tall arched stone ancient roman wet | roman water arch bridge stone | channel ancient flow
labyrinth: Designed to make you lose direction | complex dark winding stone confusing ancient | maze puzzle paths walls twist | lost stone dark
greenhouse: Traps warmth inside clear walls | clear glass warm humid bright leafy | glass plants garden warm grow | flower heat humid
observatory: Opens its roof to clear nights | domed high quiet nocturnal scientific optical | telescope dome stars sky space | planet lens hill
warehouse: Built for volume rather than style | large wide industrial hollow boxy plain | storage goods boxes dock shelf | cargo depot large
bazaar: Crowded stalls alive with bargaining | loud crowded colorful exotic lively | market spice tent trade eastern | carpet shop loud
sauna: Cedar warmth meant for sweating | hot warm steamy wooden humid quiet indoor | steam heat wood sweat nordic | bath relax hot
tavern: Low beams, loud stories, warm mugs | warm noisy wooden dark cozy medieval indoor | pub inn ale drink wood | hearth table night
dungeon: Cold stone far below the daylight | dark cold damp underground stony grim ancient | prison castle cell chains dark | medieval tower iron

== 2 | A room or part of a house
attic: Dusty space right under the rafters | high dusty dark cramped old wooden indoor | roof storage stairs dust boxes | top house old
cellar: Cool darkness beneath the floorboards | cold dark damp underground quiet stony indoor | basement wine underground stone dark | stairs storage damp
balcony: Open ledge looking over the street | high open breezy outdoor narrow elevated | railing outside view upstairs air | terrace door height
pantry: Shelved nook stocked for meals | small dry cool organized domestic indoor | food shelves kitchen dry cans | storage spice jar
hearth: Warm center where embers linger | warm hot glowing cozy stony domestic indoor | fireplace fire brick chimney wood | home glow ash
chimney: Draws smoke upward into open air | tall narrow dark smoky vertical brick | brick smoke roof fireplace soot | stack warm house
foyer: First space to greet every guest | open welcoming indoor bright domestic | entry hall lobby door coat | welcome floor room
porch: Shaded edge between indoors and out | shaded open wooden cozy outdoor domestic | front steps roof chair wood | swing door yard
aisle: Narrow lane running between rows | long narrow straight flat indoor | walk path seats store church | center line floor
corridor: Long passage linking closed doors | long narrow quiet enclosed indoor | hallway walk doors hotel wall | long floor dark
loft: Open upper space overlooking below | high open spacious airy modern indoor | studio high beam stairs open | apartment wood roof
patio: Paved outdoor floor beside the home | flat paved sunny open outdoor stone | stone yard garden chairs grill | outdoor summer sun

== 2 | A classic game or pastime
chess: Quiet duels across alternating squares | strategic quiet slow ancient intellectual black white | king queen board knight pawn | strategy rook game
poker: What you hide matters as much as what you hold | strategic tense risky competitive social | cards bluff chips bet flush | casino hand deck
roulette: Everything rests on a spinning wheel | fast spinning red black risky glamorous | casino wheel ball spin red | bet number luck
billiards: Precision angles across green felt | smooth precise green geometric quiet indoor | cue ball pool table pocket | break chalk rail
snooker: Long table demanding surgical breaks | long precise quiet strategic green indoor | cue balls felt pocket frame | pool british color
dominoes: Matching halves laid end to end | black white flat rhythmic classic | tiles dots chain fall table | game ivory play
checkers: Diagonal leaps across familiar squares | simple red black flat classic strategic | board king jump red black | pieces game classic
scrabble: Turning scattered tiles into points | verbal intellectual strategic wooden indoor | words letters board tiles spell | score game rack
bingo: Listening closely for a complete line | loud lucky social simple quick | numbers card shout hall grid | luck game call
crossword: Interlocking clues filling a grid | quiet intellectual verbal black white | puzzle words across down clues | newspaper ink pen
jigsaw: Slowly rebuilding a fractured image | patient visual colorful intricate quiet | puzzle pieces fit picture edge | table box cut
solitaire: Quiet patience played without an opponent | quiet solo patient calm indoor | cards deck single patient table | suit stack game

== 2 | A reptile, amphibian, or bug
crocodile: Lies motionless with only eyes above water | huge fierce armored green scales sharp predatory aquatic | jaws river scales swamp reptile | teeth snap tail
alligator: Broad snout lurking in slow marshes | large fierce armored dark scales wild aquatic | swamp florida scales tail reptile | marsh jaws water
chameleon: Eyes move independently while waiting | colorful slow green small quiet sneaky terrestrial | lizard color camouflage tree tongue | slow reptile green
iguana: Spiny crest basking on warm branches | green spiky scales tropical slow terrestrial | lizard green tropical tail scales | tree reptile sun
salamander: Smooth skin thriving near damp logs | small smooth wet damp slime quiet | amphibian tail lizard damp water | fire forest wet
frog: Announces warm evenings from the reeds | green small wet smooth bouncy loud aquatic | pond leap green amphibian lily | pad jump swamp
toad: Dry bumpy skin preferring garden shade | brown bumpy rough dry small nocturnal terrestrial | frog amphibian hop garden brown | night bug pond
scorpion: Carries its sting curved overhead | small venomous poisonous sharp nocturnal desert arid | desert venom pincers tail sting | sand night bug
spider: Patient architect waiting on silk | small eight sneaky silent venomous intricate | web eight legs silk bug | venom crawl trap
mantis: Holds its front limbs folded in wait | green thin slender patient sneaky sharp | insect green pray bug ambush | wings garden leaf
beetle: Shiny armored shell hiding folded wings | small hard shiny armored dark round | bug shell insect hard wings | dung crawl ground
dragonfly: Hovering hunter patrolling sunny ponds | fast slender colorful shimmering flying aquatic | wings insect pond fast water | blue air glide

== 3 | A bread, pastry, or dish
croissant: Best enjoyed warm and flaky | flaky buttery warm golden light crisp french edible | buttery flaky french crescent breakfast | pastry paris layers
baguette: Crisp crust built for tearing | long crusty crisp dry hard french baked edible | french long crusty bakery loaf | paris bread stick
bagel: Boiled first before hitting the oven | round dense firm toasted baked savory edible | hole cream cheese toasted york | breakfast lox sesame
pretzel: Twisted neatly and sprinkled with crystals | twisted salty brown crisp baked warm edible | twisted salty knot german mustard | soft snack beer
muffin: Rises into a domed crown | soft sweet warm baked domed fluffy edible | blueberry cupcake breakfast baked paper | batter morning tin
scone: Crumbly accompaniment to an afternoon cup | dry crumbly warm baked buttery sweet edible | cream jam english tea biscuit | crumbly bake butter
risotto: Stirred patiently until rich and creamy | creamy warm rich soft savory italian edible | rice italian broth parmesan creamy | dish pan wine
gumbo: Slow-simmered pot thick with spice | hot spicy dark thick rich savory warm edible | stew cajun louisiana rice dark | bowl spicy soup
sushi: Bite-sized craft balancing rice and sea | cold fresh raw delicate savory japanese edible | fish rice japan roll seaweed | soy raw vinegar
taco: Folded shell packed with bright toppings | spicy crisp savory warm folded colorful edible | mexican tortilla salsa meat lime | street spice fold
casserole: Baked bubbling in a single deep dish | hot warm baked rich heavy savory edible | oven bake dish cheese warm | dinner pot family
crepe: Paper-thin fold filled sweet or savory | thin flat delicate soft french sweet savory edible | french thin pancake batter pan | sweet fold paris
pita: Flat round that puffs into a pocket | flat soft warm hollow baked round edible | bread flat pocket middle eastern | wrap warm bake
tortilla: Thin flexible disc pressed from grain | flat thin soft round warm mexican edible | corn flour wrap mexican flat | taco soft warm

== 3 | A winter or outdoor activity
skiing: Twin tracks carved down steep slopes | fast cold snowy icy downhill wintry outdoor | slopes poles alpine powder lift | winter mountain downhill
snowboarding: Sideways stance riding fresh powder | fast cold snowy icy agile wintry outdoor | board halfpipe slope winter stance | olympics jump carve
hockey: Fast chases across frozen glass | fast cold icy physical rough loud competitive | puck stick goalie rink skates | nhl ice canada
curling: Precision sliding guided by sweeping | slow cold icy precise strategic quiet | stones broom sweep rink scotland | ice team olympics
skating: Thin edges tracing arcs on ice | fast cold icy smooth graceful sharp | blades rink figure glide spin | ice axel olympics
bobsled: Gravity-powered rush down icy curves | fast cold icy heavy dangerous wintry | team sled track olympic fast | jamaica ice cool
luge: Feet-first speed millimeters off the ice | fast cold icy sleek dangerous wintry | sled track feet fast olympic | ice lying winter
biathlon: Combines breathless endurance with steady aim | cold snowy tiring precise wintry outdoor | ski rifle snow target race | olympics winter shoot
rafting: Steering a bounce through foaming rapids | wet fast rough wild splashing aquatic outdoor | river boat paddle whitewater water | canyon splash team
kayaking: Low profile cutting through moving water | wet agile narrow fast aquatic outdoor | paddle river rapid narrow boat | splash lake stream
surfing: Waiting patiently for the right swell | wet fast sunny coastal balanced aquatic outdoor | wave board ocean beach ride | tide balance water
hiking: Slow miles traded for high views | slow scenic rugged outdoor terrestrial active | trail mountain boots backpack walk | woods summit ridge
mountaineering: Thin air and ropes above the treeline | cold high dangerous steep rugged outdoor | climb peak summit ice rope | alpine glacier camp
snorkeling: Floating face-down over sunlit reefs | wet clear calm colorful tropical aquatic | mask ocean reef coral swim | fish water fin

== 3 | A mythical or legendary being
dragon: Hoards wealth beneath smoking peaks | huge fiery hot winged scales fierce flying magical | fire breath scales wings treasure | knight castle cave
unicorn: Elusive symbol of purity in forests | white graceful pure gentle horned magical | horn horse magical rainbow white | fantasy legend sparkle
mermaid: Lures sailors from rocky shores | aquatic musical enchanting coastal magical | tail ocean siren half fish | sea hair song
phoenix: Never truly defeated by endings | fiery hot burning bright golden immortal flying magical | fire rebirth ashes bird rise | flame immortal wing
goblin: Mischievous trickster lurking underground | small green ugly greedy mischievous dark magical | green greedy small gold mischievous | cave hobbit orc
troll: Territorial brute guarding a crossing | huge ugly heavy strong rough dark magical | bridge ugly club mountain giant | fairytale stone dark
centaur: Half-wild archer of ancient hills | fast strong wild ancient noble magical | horse half human archer greek | mythology bow hoof
griffin: Noble guardian uniting sky and earth | noble fierce winged golden flying magical | eagle lion wings hybrid beast | mythical legend claw
sphinx: Demands the right answer before passage | ancient giant stony wise mysterious desert magical | riddle egypt lion statue wings | desert ancient stone
pegasus: Soars effortlessly above mountain tops | white winged fast graceful flying magical | horse wings fly greek myth | white sky cloud
hydra: Cutting one problem creates two more | fierce deadly aquatic giant monstrous magical | heads serpent water greek myth | monster hercules battle
cyclops: Sees the world from a single vantage | huge giant strong heavy rough ancient magical | giant eye cave greek myth | forge smith stone
werewolf: Bound tightly to lunar cycles | fierce furry wild nocturnal howling dangerous magical | wolf moon howl beast curse | silver night fur
vampire: Avoids the morning at all costs | pale dark nocturnal immortal dangerous silent magical | blood fangs bat coffin night | garlic stake pale
siren: Deadly beauty carried on the wind | musical deadly enchanting coastal aquatic magical | song sea island sailor myth | rock ocean lure
druid: Keeper of ancient forest rites | ancient wise forested mysterious peaceful magical | forest celtic magic robe oak | stone nature priest

== 3 | Science or measurement gear
microscope: Opens worlds invisible to the eye | optical precise sharp scientific modern heavy | lens magnify cells tiny slide | biology zoom observe
beaker: Straight-sided vessel marked in lines | clear glass cylindrical transparent scientific | glass liquid pour measure chemistry | flask lab container
flask: Narrow neck meant for swirling mixtures | clear glass conical narrow transparent scientific | conical liquid glass chemistry lab | bottle heat pour
pipette: Moves liquids one tiny drop at a time | thin small clear precise delicate scientific | dropper drops liquid transfer tiny | lab measure droplet
goggles: Worn as a barrier during experiments | protective clear transparent plastic wearable scientific waterproof | safety eyes protect lab splash | glasses scientist lens
burner: Produces steady heat from a valve | hot fiery metallic blue scientific | bunsen flame heat gas lab | stove fire experiment
tweezers: Fine pinch for delicate handling | small thin sharp metallic precise delicate | grip small tiny pinch fine | forceps pluck pick
centrifuge: Separates mixtures through dizzying spin | fast spinning loud heavy electric scientific | spin tubes separate rotate blood | lab speed machine
barometer: Senses quiet shifts before a storm | precise sensitive antique scientific measuring | pressure weather air mercury gauge | storm drop sky
compass: Always remembers the same direction | magnetic small round accurate outdoor navigating | north needle magnet map guide | south navigate hike
pendulum: Keeps steady rhythm through gravity | heavy rhythmic swinging steady metallic classic | swing clock weight arc rhythm | gravity motion back
prism: Splits one plain thing into many | clear glass triangular optical colorful transparent scientific | light rainbow glass triangle beam | optics color bend
telescope: Pulls distant light closer to home | long optical clear precise nocturnal space scientific | stars lens space sky zoom | moon dome night
stethoscope: Amplifies faint rhythms within | flexible acoustic medical quiet clinical scientific | heart doctor listen chest tube | pulse beat clinic
periscope: Lets you peek without being seen | long optical underwater sneaky tubular naval | submarine mirror view tube underwater | lens sight up
spectrometer: Reads hidden signatures inside light | optical analytical precise modern scientific | light spectrum wavelength optics lab | physics prism beam

== 3 | A genre of music or dance
jazz: Thrives on spontaneous turns | smooth improvisational lively jazzy rhythmic musical | saxophone improvisation swing trumpet bebop | club orleans smooth
blues: Born from hardship and bent notes | sad soulful slow emotional deep musical | guitar sad twelve delta mississippi | soul memphis harmonica
opera: Grand emotion sung without microphones | loud dramatic classical grand vocal theatrical musical | aria soprano stage tenor drama | italian singing theater
reggae: Laid-back pulse leaning off the beat | relaxed slow tropical rhythmic upbeat musical | jamaica marley rasta roots island | dub beat bass
rap: Sharp cadence riding heavy percussion | fast rhythmic loud urban sharp vocal musical | rhymes mic lyrics beats hip | hop flow battle
punk: Raw, loud, and deliberately defiant | loud fast raw rebellious fierce energetic musical | mohawk rebellious loud leather safety | rock band fast
disco: Shimmering tempo built for late nights | bright shiny upbeat lively retro rhythmic musical | dance ball mirror seventies funky | club saturday fever
country: Storytelling carried on twang and dust | warm acoustic storytelling folk musical | nashville twang cowboy truck guitar | boots southern songs
tango: Sharp turns and close tension | dramatic sharp passionate close rhythmic | dance argentina couple music passion | step rose rhythm
waltz: Smooth glide counted in threes | smooth graceful flowing classical romantic | dance ballroom three spin classical | gown music vienna
samba: High-energy pulse built for parades | fast loud festive vibrant energetic tropical | brazil carnival dance drum rhythm | rio festival beat
flamenco: Percussive footsteps paired with guitar | passionate loud rhythmic sharp spanish fiery | spain dance clap heel passion | guitar rhythm shawl
polka: Bouncy steps driven by brass and reeds | lively bouncy upbeat loud folk cheerful | dance accordion folk lively bounce | beer hall hop
ballet: Effortless grace built on iron discipline | graceful delicate silent classical formal athletic | dance pointe tutu stage swan | leap grace theater

== 3 | A unit of measurement
inch: Small division marked along a blade | small short tiny imperial precise | ruler twelve foot small centimeter | length tiny measure
mile: Long stretch measured along highways | long far vast imperial | distance run kilometer road marathon | long travel stone
gram: Light enough to hold a paperclip | small light tiny metric precise | weight metric kilogram scale tiny | mass light small
liter: Everyday measure of poured volume | liquid fluid metric standard | volume metric bottle soda milliliter | fluid water drink
ounce: Small measure shared by solids and liquids | small light imperial precise | weight sixteen pound small gold | fluid scale cup
pound: Classic scale for everyday weight | heavy imperial solid standard | weight sixteen ounces money british | kilogram heavy mass
meter: Universal baseline for distance | metric standard universal straight | metric hundred centimeters length stick | distance run track
gallon: Bulky measure for fuel or milk | large bulky liquid imperial | liquid milk tank four quarts | fuel jug big
carat: Tiny measure reserved for brilliance | tiny small precious bright precise | diamond gold gem weight pure | jewel ring stone
knot: Measures speed where roads do not exist | fast nautical marine aquatic windy | nautical sea ship wind speed | ocean sail mile
watt: Counts how quickly energy is spent | electric powerful bright energetic scientific | power bulb electric volt energy | light current wire
hertz: Counts rapid waves every second | fast rapid rhythmic scientific acoustic | frequency radio sound cycle wave | signal pitch audio
kelvin: Scale that begins where motion stops | cold absolute scientific thermal precise | temperature zero physics absolute cold | heat science degree
furlong: Old measure still heard at the track | old ancient imperial vintage | horse race eighth mile distance | track run field

== 3 | A natural landform
mountain: Weather changes as you climb it | tall high huge cold rocky steep majestic terrestrial | peak climb summit snow tall | hike alpine everest
volcano: Quiet for centuries until it wakes | hot fiery molten smoky dangerous tall rocky terrestrial | lava eruption magma crater ash | hawaii mountain explode
canyon: Carved slowly by persistent water | deep wide steep rocky red arid dry terrestrial | grand deep gorge river cliff | arizona rock carved
glacier: Moves too slowly for the eye to catch | cold icy frozen white blue slow massive | ice frozen slowly melting alaska | arctic moving blue
island: Defined entirely by what surrounds it | isolated coastal sandy green tropical aquatic | surrounded water beach tropical sand | palm ocean castaway
desert: Harsh emptiness with cold nights | dry arid hot sandy barren vast dusty terrestrial | sand dunes dry camel oasis | sahara cactus hot
valley: Sheltered low ground between ridges | low green sheltered fertile peaceful wide terrestrial | between hills mountains river low | green fertile floor
waterfall: Constant roar where a river drops | wet loud fast tall rushing white aquatic | cascade falls niagara cliff water | mist river plunge
fjord: Deep narrow inlet walled by cliffs | deep narrow cold steep icy rocky coastal aquatic | norway sea cliff glacier narrow | water ice steep
atoll: Fragile ring enclosing calm blue water | round flat tropical blue coral coastal aquatic | coral island lagoon reef ocean | tropical ring sea
geyser: Periodically bursts skyward from below | hot steamy wet loud boiling periodic | steam hot spring yellowstone erupt | water heat earth
tundra: Frozen flat expanse without tall trees | cold frozen flat barren icy arctic snowy terrestrial | arctic permafrost cold moss flat | barren snow ice
estuary: Place where salt and fresh water meet | wet tidal coastal wide muddy brackish aquatic | river ocean tide delta coast | bay water marsh
mesa: Flat-topped elevation rising from plains | flat high rocky arid dry red steep terrestrial | plateau cliff desert rock flat | canyon southwest high
oasis: Unexpected pocket of green amid dust | green wet lush shady peaceful rare desert | desert palm water spring sand | camel shade life
archipelago: Scattered chain rising from the sea | scattered coastal tropical volcanic aquatic | islands chain ocean sea group | pacific boat coast

== 3 | A rock, mineral, or metal
amber: Ancient resin trapping tiny moments | yellow orange golden clear ancient smooth warm | fossil yellow resin tree gem | bug gold clear
basalt: Dark dense stone cooled from fire | black dark hard dense heavy volcanic rocky | volcanic rock lava dark cliff | stone earth crust
quartz: Common crystal prized for keeping time | clear white hard crystalline shiny common | crystal mineral watch clear rock | glass stone gem
emerald: Deep green stone treasured for centuries | green bright precious hard crystalline clear | green gem jewel ring stone | colombia bright cut
sapphire: Hard jewel famous for royal depth | blue deep bright precious hard crystalline | blue gem jewel ring stone | crown clear hard
ruby: Fiery red crystal harder than steel | red crimson bright precious hard crystalline | red gem jewel crown stone | bright cut ring
jade: Smooth green stone carved with patience | green smooth hard polished ancient precious | green stone china carve smooth | jewel art green
granite: Speckled stone built to endure ages | gray speckled hard heavy dense rough rocky | rock counter hard stone mountain | gray quarry slab
marble: Veined stone favored by sculptors | white smooth patterned heavy polished classical rocky | statue white stone quarry smooth | pillar greek floor
mercury: Heavy metal that refuses to stay solid | silver liquid heavy shiny metallic toxic | liquid silver thermometer toxic metal | planet element drop
cobalt: Deep blue tint and tough alloy | blue hard metallic magnetic dense | blue metal element magnet alloy | battery steel mine
titanium: Light as aluminum yet remarkably tough | silver light strong tough hard metallic modern | metal light strong aerospace alloy | frame steel silver
uranium: Heavy element packed with hidden force | heavy dense metallic toxic radioactive dangerous | nuclear atomic reactor fuel glow | power ore isotope
flint: Strikes a spark when hit sharply | dark hard sharp gray ancient rocky | spark fire stone knife arrow | rock edge hard
chalk: Soft white rock that leaves a mark | white soft powdery dry pale light | white board dust cliff soft | write teacher draw
sulfur: Pale yellow mineral with an unmistakable odor | yellow pale pungent volcanic powdery | yellow volcano smell acid match | fire earth rock

== 3 | A fabric or material
velvet: Plush surface that catches soft light | soft plush smooth luxurious rich dark | soft plush cloth royal smooth | curtain red dress
cashmere: Warm luxury combed from mountain herds | soft warm light luxurious fine woolly | wool soft sweater warm luxury | scarf goat knit
linen: Crisp breezy weave made for heat | light crisp breezy dry cool natural woven | flax cloth summer shirt light | fabric wrinkle white
denim: Tough twill that fades with wear | blue tough rugged heavy sturdy rough woven | jeans blue cotton pants work | jacket indigo rugged
tweed: Coarse speckled weave built for damp hills | rough coarse warm speckled heavy brown woven | wool jacket scotland coat rough | pattern brown cloth
satin: Glossy finish on just one side | smooth shiny glossy silky soft sleek | silk smooth shiny dress sheet | ribbon soft luster
suede: Soft brushed leather with a matte grain | soft matte velvet smooth brown warm | leather shoe jacket soft brown | fuzzy boot coat
chiffon: Sheer airy weave that floats easily | sheer light airy thin delicate transparent | sheer silk light dress veil | thin fabric flow
flannel: Brushed soft warmth in checkered rows | soft warm cozy checkered plaid fuzzy | plaid shirt warm cotton cozy | winter cloth check
tartan: Crisscrossed bands tied to heritage | checkered plaid colorful patterned scottish woolen | plaid scotland pattern wool clan | stripes cloth weave
canvas: Heavy weave stretched tight or stitched | heavy thick rough sturdy tough woven | paint tent sail cloth thick | art bag cotton
lace: Delicate patterns built around empty space | delicate white fine sheer ornate intricate | thread bridal trim fine white | delicate dress web

== 3 | A literary or artistic form
sonnet: Fourteen lines bound by strict rhythm | poetic romantic classical formal rhythmic short | poem shakespeare love rhyme verse | lines fourteen poetic
haiku: Captures a fleeting moment in three lines | short brief quiet peaceful poetic minimalist | japan poem syllables nature short | three verse zen
limerick: Playful verse with a bouncy punchline | short funny playful humorous rhythmic witty | poem funny five rhyme irish | humor short wit
fable: Short tale ending with a lesson | short wise ancient moral classic | moral animal story lesson fox | tale wise legend
satire: Uses sharp humor to expose flaws | sharp witty funny critical ironic clever | irony comedy parody critic wit | politics mock sharp
allegory: Surface story hiding a deeper meaning | symbolic deep hidden moral philosophical | symbol metaphor hidden moral tale | story meaning fable
parody: Imitates a style to poke fun | funny humorous playful ironic witty | spoof comedy mock imitation satire | joke funny copy
elegy: Quiet reflection written in mourning | sad quiet solemn mournful poetic | poem grief death sorrow tribute | sad mourn verse
ballad: Narrative meant to be sung aloud | musical slow romantic narrative poetic | song story folk poem slow | love guitar tale
memoir: Personal past told from memory | personal reflective true historical narrative | autobiography life story book author | recall journal past
manifesto: Bold public statement of core beliefs | bold loud radical political forceful | politics declare vision goals book | movement radical text
anthology: Many voices gathered under one cover | large diverse thick curated literary | collection stories poems book editor | volume works series
mosaic: Bigger picture built from tiny shards | colorful tiled intricate ancient decorative | tiles art glass stone pattern | roman floor piece
fresco: Pigment locked forever into wet walls | colorful painted ancient grand artistic | paint plaster mural wall renaissance | church art ceiling
tapestry: Woven scene hung across cold stone | woven heavy ornate medieval decorative | weave cloth castle wall art | thread medieval hang
calligraphy: Everyday letters elevated into art | graceful artistic delicate inked ornate | ink brush writing script pen | japan scroll hand

== 3 | A historical weapon or defense
sword: Balanced steel forged for close duels | sharp long metallic steel heavy balanced ancient | blade knight steel duel slash | shield armor sharp
dagger: Easily concealed for sudden strikes | sharp short small sneaky metallic pointed | knife blade short stealth cloak | point sharp iron
spear: Keeps a rival well out of reach | long sharp pointed wooden metallic ancient | pole shaft thrust lance tip | hunt throw wood
shield: Built to absorb rather than strike | hard round heavy protective defensive metallic wooden | guard defense knight armor crest | block round iron
catapult: Hurls heavy loads across high walls | huge heavy wooden ancient loud destructive | siege stone fling medieval castle | wood arm launch
gauntlet: Articulated armor protecting the grip | hard metallic iron heavy protective medieval | glove iron knight hand steel | challenge armor fist
bayonet: Turns a long barrel into a blade | sharp metallic pointed long military | rifle knife trench soldier steel | fix charge army
musket: Slow to load and loud in smoke | long loud smoky slow antique wooden | rifle powder flint historical gun | shot soldier ball
cannon: Heavy cast barrel rolled into siege | heavy loud iron explosive destructive massive | artillery blast iron ball ship | powder siege boom
boomerang: Designed to curve back to the thrower | curved wooden light flying spinning agile | australia throw curve wood return | hunt spin flight
mace: Heavy flanged head built to crush | heavy spiky metallic brutal medieval solid | club spikes medieval iron smash | armor knight staff
chariot: Drawn rapidly into ancient battles | fast loud wooden wheeled ancient historic | horses wheels roman battle race | wood bronze reins

== 3 | A vintage or everyday gadget
typewriter: Leaves crisp ink with every strike | loud heavy mechanical vintage classic metallic | keys paper ribbon ink desk | vintage write office
gramophone: Turns spinning grooves into room sound | antique vintage musical round acoustic loud | vinyl record horn needle music | antique play disc
telegraph: Sends urgent dots across distant wires | electric vintage rapid metallic rhythmic | morse code wire signal message | tap dispatch pole
cassette: Twin spools tucked inside clear plastic | small rectangular retro plastic portable musical | tape music rewind deck walkman | audio retro play
vinyl: Heavy black disc cherished by listeners | black round flat retro musical smooth | record album needle turntable music | groove retro spin
binoculars: Brings distant horizons into sharp pairs | optical heavy clear dual outdoor portable | lens zoom bird watch eyes | field glass view
lantern: Guards a steady glow against drafts | bright warm glowing portable glass vintage | light lamp oil camp glass | dark glow handle
microphone: Turns quiet airwaves into strong signals | acoustic electric metallic modern musical | voice sound stage sing audio | studio stand wire
projector: Throws small frames onto broad walls | bright optical loud luminous cinematic | cinema screen light film beam | lens dark slide
flashlight: Cuts a narrow beam through darkness | bright portable handheld modern luminous | torch battery beam light camp | night switch hand
radar: Bounces invisible pulses off distant shapes | modern invisible rapid electronic scientific | signal plane wave screen sweep | weather air detect
sonar: Listens for echoes beneath dark water | aquatic underwater acoustic deep invisible scientific | submarine ocean sound pulse wave | deep ship ping
== 1 | A country
japan: Island nation famed for ancient shrines and bullet trains | island asian eastern volcanic modern polite scenic mountainous | tokyo samurai sushi anime cherry | kyoto kimono mountain
brazil: Vast South American home to rainforests and samba | tropical huge green lively festive warm sunny coastal | amazon rio carnival soccer samba | coffee jungle beach
egypt: Ancient desert realm centered along a great river | dry desert arid ancient sandy historic golden hot | nile pyramid pharaoh cairo sphinx | camel tomb sand
iceland: Fire and ice meeting near the Arctic Circle | cold icy volcanic snowy scenic island wild northern | glacier geyser volcano reykjavik aurora | nordic frost hot
philippines: Sunlit archipelago of thousands of tropical islands | tropical island warm sunny coastal scenic lush asian | manila archipelago island typhoon pacific | mango coral ocean
italy: Boot-shaped peninsula rich in art and cuisine | historic artistic warm scenic coastal romantic mediterranean | rome venice pasta pizza renaissance | opera wine marble
canada: Expansive northern land of lakes and maple forests | cold vast snowy northern peaceful forested scenic wild | maple hockey toronto winter moose | glacier pine lake
australia: Continent-sized island of deserts and coral reefs | dry sunny vast coastal wild warm island southern | kangaroo outback sydney koala reef | desert boomerang ocean
india: Subcontinent of vibrant spices, rivers, and festivals | colorful vibrant spicy ancient crowded warm diverse | delhi curry ganges lotus cricket | yoga monsoon silk
mexico: Vibrant nation of ancient pyramids and bold flavors | warm colorful spicy sunny historic vibrant coastal | taco aztec tequila mariachi cactus | salsa desert fiesta
greece: Cradle of ancient philosophy and whitewashed islands | ancient sunny coastal historic scenic blue white | athens olympics sparta zeus olive | marble island myth
norway: Northern kingdom of deep fjords and winter skies | cold icy mountainous northern scenic snowy coastal | fjord viking oslo aurora glacier | salmon ski winter
peru: Andean nation hiding stone cities in the clouds | mountainous ancient high scenic historic rugged wild | inca andes lima highland mountain | gold ruin stone
morocco: Crossroads of bustling souks and golden dunes | dry desert warm colorful exotic aromatic spicy | sahara atlas bazaar spice camel | lantern tea sand
france: European hub of fashion, pastry, and fine art | romantic artistic stylish historic cultured scenic | paris eiffel wine croissant louvre | beret ballet cheese
germany: Land of dense forests, castles, and engineering | historic modern industrial scenic disciplined forested | berlin bavaria castle beer composer | pretzel clock steel
korea: Dynamic peninsula blending ancient palaces with neon | modern vibrant mountainous asian historic coastal | seoul palace peninsula tech dragon | pop silk mountain
switzerland: Neutral Alpine haven of snow peaks and clocks | cold mountainous peaceful neutral scenic precise clean | alps chocolate watch cheese bank | snow ski peak
argentina: Southern realm of vast plains and passionate dance | vast passionate lively scenic windy southern | tango buenos beef plains soccer | wine andes glacier
thailand: Golden temples and spicy street markets in the tropics | tropical warm spicy golden vibrant coastal lush | bangkok temple lotus curry elephant | orchid island rice
ireland: Emerald island steeped in folklore and green hills | green rainy lush musical poetic scenic coastal | dublin clover harp celtic emerald | rain pub folk
spain: Sun-drenched kingdom of plazas, guitars, and passion | warm sunny festive vibrant passionate historic coastal | madrid flamenco guitar bull plaza | orange castle sea

== 1 | A famous city
tokyo: Neon metropolis where ancient shrines meet high speed | modern bright crowded fast clean vibrant asian | japan neon shrine train tower | sushi tech robot
paris: City of light, boulevards, and iconic iron lattice | romantic artistic stylish bright historic cultural | france eiffel louvre seine cafe | beret croissant art
cairo: Bustling capital standing beside ancient stone tombs | hot dry dusty ancient crowded historic desert | egypt nile pyramid sphinx bazaar | sand camel desert
venice: Historic maze of stone bridges and quiet waterways | romantic aquatic narrow historic ornate scenic | italy canal gondola lagoon bridge | mask opera water
kyoto: Former imperial capital lined with wooden temples | quiet traditional historic graceful scenic cultural | japan temple garden shrine bamboo | kimono tea autumn
london: Foggy river capital of royal guards and red buses | foggy historic rainy royal cultured global | england thames palace bridge clock | tea crown pub
rome: Eternal city layered with ruins and sunlit piazzas | ancient historic warm grand artistic cultural | italy colosseum caesar vatican empire | marble fountain pasta
sydney: Harbor metropolis crowned by billowing white sails | sunny coastal modern bright scenic harbor | australia opera harbor beach bridge | ocean sail warm
manila: Historic Pacific bay capital alive with energy | tropical warm coastal vibrant bustling historic | philippines bay harbor plaza traffic | island sunset sea
istanbul: Transcontinental bridge between Europe and Asia | historic exotic crowded coastal ornate vibrant | turkey bazaar mosque strait dome | spice tea silk
prague: Fairytale skyline of spires and cobbled bridges | historic scenic romantic medieval ornate quiet | czech castle bridge spire clock | gothic river tower
athens: Sunlit Mediterranean capital beneath a rocky hilltop | ancient sunny historic rocky warm classical | greece acropolis parthenon olympics temple | marble myth olive
seoul: High-tech river capital framed by wooded mountains | modern vibrant fast bright crowded clean | korea palace neon tech tower | street market river
dubai: Desert skyline of gleaming glass and towering spires | hot modern tall gleaming luxurious dry | desert tower luxury skyscraper gold | sand glass tall
amsterdam: Flat bicycle-friendly city crisscrossed by canals | flat scenic historic lively artistic coastal | netherlands canal bicycle tulip bridge | windmill cheese boat
barcelona: Coastal Catalan hub of bold architecture and beaches | sunny coastal vibrant artistic colorful lively | spain cathedral beach soccer mosaic | plaza guitar sea
singapore: Lush island city-state of sky gardens and trade | modern clean green tropical humid coastal | island garden harbor asia orchid | sky tower trade
vienna: Imperial capital famous for waltzes and grand halls | classical musical elegant formal historic grand | austria mozart opera waltz palace | coffee violin concert

== 1 | A physical action (verb)
sprint: Burst forward at maximum possible speed | fast rapid athletic energetic intense swift | run dash race track speed | fast legs breath
whisper: Speak so softly only someone nearby hears | quiet soft gentle silent secret hush | quiet voice secret ear murmur | soft breath night
shatter: Break suddenly into dozens of sharp pieces | loud sharp sudden violent fragile brittle | glass break smash crack pieces | crash crystal sharp
climb: Move steadily upward using grip and effort | high steep tiring athletic upward rugged | mountain ladder rope peak rock | summit hands scale
swim: Propel yourself smoothly through open water | wet aquatic fluid rhythmic athletic smooth | pool ocean water stroke dive | fish float wave
orbit: Travel endlessly in a curved path around another body | curved circular continuous cosmic silent smooth | planet moon satellite circle space | gravity ring spin
vanish: Disappear suddenly without leaving a trace | silent sudden mysterious invisible swift empty | disappear fade magic ghost hide | smoke mist gone
juggle: Keep multiple objects airborne in steady rhythm | agile fast rhythmic skillful playful balanced | balls circus hands toss catch | clown balance spin
carve: Cut away material slowly to reveal a shape | sharp careful precise manual artistic steady | wood stone chisel knife statue | blade craft shape
ignite: Trigger a sudden burst of heat and light | hot fiery sudden bright burning explosive | fire spark flame match burn | heat glow blaze
freeze: Turn rigid and still as warmth drains away | cold icy frozen rigid still solid | ice cold winter frost chill | snow solid zero
float: Rest effortlessly on the surface without sinking | light buoyant gentle calm smooth drifting | water air balloon boat cloud | drift swim soft
gallop: Bound rapidly across open ground on four hooves | fast loud rhythmic powerful wild energetic | horse run hooves race field | saddle speed dust
wander: Roam slowly with no fixed destination in mind | slow calm drifting peaceful free curious | walk roam travel path drift | forest road stray
dodge: Shift aside quickly to avoid an incoming blow | fast agile nimble sudden clever quick | duck evade avoid jump quick | boxing reflex swift
harvest: Gather ripe crops at the end of a season | seasonal outdoor earthy abundant manual warm | farm grain crop wheat autumn | sickle field food
dive: Plunge headfirst down into deep water | fast deep wet aquatic downward sleek | pool ocean plunge splash swim | submarine water deep
leap: Launch cleanly off the ground in one big push | fast high energetic athletic sudden bouncy | jump bound spring frog hurdle | air height legs
spin: Whirl continuously around a central axis | fast curved circular dizzy smooth rhythmic | rotate turn top wheel spiral | tornado orbit circle
crawl: Move low along the ground on hands and knees | slow low quiet cautious earthy small | baby creep ground bug floor | tunnel slow hands

== 1 | A feeling or human emotion
nostalgia: Bittersweet longing for days already passed | bittersweet warm wistful sentimental old gentle | memory past childhood home longing | vintage autumn heart
curiosity: Restless urge to uncover how things work | active eager playful bright alert open | wonder question explore mystery learn | mind spark seek
courage: Standing firm even when fear runs high | brave bold strong fierce heroic steady | brave heart hero fear bold | shield lion knight
envy: Quiet resentment over what someone else holds | bitter green sharp restless cold dark | jealous greed rival desire green | compare want bitter
serenity: Deep untroubled stillness of mind and place | calm peaceful quiet gentle soft tranquil | peace calm still lake zen | quiet breeze rest
euphoria: Overwhelming rush of pure joy and elation | bright intense joyful high warm vibrant | bliss joy ecstasy thrill happy | cheer glow rush
gratitude: Warm appreciation for kindness received | warm humble gentle kind thankful sincere | thanks appreciate bless kind heart | gift grace smile
anxiety: Tight uneasy tension over what might happen | tense nervous restless worried cold sharp | worry stress fear panic nerve | pulse sweat dread
pride: Tall satisfaction in hard-won achievement | tall bold strong warm bright fierce | honor triumph boast crown glory | lion victory high
wonder: Wide-eyed amazement before something extraordinary | bright curious magical awe joyful open | marvel magic star awe surprise | dream sky glow
grief: Heavy ache left behind by deep loss | sad heavy dark quiet slow solemn | sorrow mourn tears loss pain | elegy rain heart
relief: Sudden exhale when danger finally passes | calm warm light soft gentle peaceful | exhale safe ease calm comfort | sigh rest peace
empathy: Feeling another person's joy or pain as your own | warm caring gentle kind soft human | care heart understand kindness listen | soul bond share
jealousy: Sharp fear of losing affection or status to another | bitter fierce tense green dark restless | envy rival possess suspicious heart | anger green hurt
awe: Breathless reverence in front of something vast | vast silent grand bright humble solemn | wonder majesty sky mountain grand | stars silence pure
joy: Bright lighthearted happiness bubbling over | bright warm cheerful lively playful light | happy smile laugh delight bliss | sun song dance

== 2 | A descriptive adjective
stubborn: Refusing to budge even when pushed hard | rigid tough firm persistent strong proud | mule goat defiant firm will | rock hard stay
fragile: Easily cracked or ruined by careless handling | delicate thin weak brittle light clear | glass porcelain break delicate thin | crystal egg care
ancient: Belonging to ages long before living memory | old historic antique weathered deep classic | old relic ruin pyramid fossil | time stone age
reckless: Acting fast without weighing the danger ahead | wild fast bold careless fierce impulsive | wild risky daring bold crash | speed dare fire
humble: Quietly modest despite genuine strength or skill | quiet gentle calm simple modest kind | modest simple meek ground quiet | grace soft plain
luminous: Giving off a steady soft radiance in the dark | bright glowing radiant clear shining luminous | glow light moon lantern star | shine aura beam
fierce: Intense, untamed, and ready to fight | wild strong aggressive sharp loud bold | tiger storm battle wild savage | claw roar fire
silent: Completely free of any audible sound | quiet still calm empty hushed peaceful | quiet mute hush night owl | snow whisper void
chaotic: Tangled in unpredictable noise and disorder | wild loud messy fast confused intense | storm disorder mayhem tangle wild | riot noise spin
hollow: Empty inside behind a solid outer shell | empty light resonant dark open echo | bamboo cave drum shell void | echo bone pipe
agile: Moving with quick, effortless grace and balance | fast nimble flexible light quick athletic | cat gymnast leap dodge swift | dancer fox quick
clumsy: Prone to tripping, dropping, or knocking things over | awkward heavy slow uneven careless noisy | trip drop fumble stumble spill | slip fall bump
cunning: Quietly clever at outsmarting every rival | clever smart sneaky sly sharp strategic | fox trick scheme sly trap | chess mind sharp
vibrant: Bursting with rich color, energy, and life | bright colorful lively bold energetic fresh | color neon jungle festival pulse | glow vivid song
frigid: Bitingly cold enough to numb bare skin | cold icy frozen harsh arctic wintry | ice winter arctic frost chill | snow polar blue
generous: Ready to give freely without keeping score | kind warm open gentle abundant noble | give share charity heart gift | feast grace warm
delicate: Finely crafted and requiring a gentle touch | soft fine thin light fragile graceful | lace orchid glass silk flower | butterfly fine care
invisible: Present in the room yet impossible to see | clear unseen hidden silent ghostly empty | ghost air radar wind vanish | stealth glass hide
magnetic: Pulling metallic objects or attention straight inward | strong pulling invisible attractive scientific metal | magnet iron compass pole force | north metal pull
nocturnal: Coming fully alive only after sunset | dark quiet shadowy silent wild night | owl bat moon night raccoon | stars dark awake

== 2 | A mental or creative action (verb)
sketch: Capture a rough visual idea with quick strokes | artistic quick light visual creative manual | draw pencil paper outline art | line pad ink
compose: Arrange notes or words into a unified work | musical creative calm structured thoughtful artistic | music symphony song write melody | piano score poet
decipher: Unlock the meaning hidden inside strange symbols | clever analytical patient mysterious sharp mental | code puzzle decode secret cipher | riddle read clue
persuade: Shift someone's mind through well-chosen words | verbal clever smooth confident social strategic | convince argue speech charm debate | talk reason win
improvise: Invent a clever solution right on the spot | spontaneous fast creative agile lively bold | jazz invent adapt create spontaneous | stage quick play
rehearse: Practice a performance repeatedly before the curtain rises | rhythmic disciplined patient structured artistic vocal | practice stage theater script drill | actor music play
calculate: Work out an exact numerical result step by step | precise logical analytical scientific accurate mental | math numbers compute formula solve | algebra count logic
explore: Venture into unfamiliar ground to see what lies ahead | curious bold adventurous outdoor active open | discover map journey travel compass | jungle space quest
invent: Design something original that never existed before | creative clever modern original scientific bold | create patent machine idea genius | lab design build
broadcast: Send a signal outward to reach a wide audience | loud wide modern electronic rapid public | radio television signal news tower | voice wave media
navigate: Steer a clear course across open land or sea | strategic accurate outdoor steady alert nautical | map compass steer ship route | stars voyage guide
translate: Carry meaning faithfully from one language to another | verbal precise cultural scholarly thoughtful global | language words dictionary speech text | global book voice
negotiate: Trade offers patiently until both sides agree | calm strategic formal verbal diplomatic patient | deal treaty bargain trade talk | contract peace desk
forgive: Let go of a grudge and move forward in peace | gentle kind warm noble peaceful humble | pardon mercy peace grace heal | heart kind calm
celebrate: Gather in bright spirits to mark a joyful milestone | festive loud lively cheerful warm social | party toast cheer festival cake | music joy dance
ponder: Turn a difficult question slowly over in your mind | quiet slow thoughtful deep calm philosophical | think wonder muse reflect mind | quiet book deep
imagine: Picture entire worlds inside your mind's eye | creative vivid playful dreamy bright open | dream vision fantasy mind idea | art story wonder
inspire: Spark fresh energy or ambition inside someone else | bright uplifting warm noble creative powerful | motivate spark muse dream art | fire light heart

== 2 | A holiday, festival, or event
olympics: Global athletic showcase held every four years | global athletic competitive festive grand historic | torch medal gold stadium race | greece sport flag
carnival: Colorful street celebration of masks, music, and parades | colorful loud festive lively musical tropical | rio mask parade samba float | feather dance feast
halloween: Autumn night of costumes, lanterns, and eerie tales | dark spooky orange playful nocturnal festive | pumpkin ghost costume candy witch | october mask bat
solstice: Turning point of the year with longest day or night | celestial seasonal ancient bright dark solar | summer winter sun longest tilt | june december sky
equinox: Twice-yearly balance when daylight and darkness match | balanced celestial seasonal calm solar natural | spring autumn sun equal day | march september orbit
thanksgiving: Autumn gathering built around a shared roast feast | warm festive autumn abundant family domestic | turkey harvest pie feast autumn | november family table
ramadan: Sacred lunar month of fasting, prayer, and dusk meals | sacred peaceful nocturnal reflective traditional lunar | fast islam crescent mosque prayer | lantern moon feast
hanukkah: Eight-night winter festival celebrating enduring light | warm bright wintry traditional sacred festive | candle eight jewish oil temple | winter light song
christmas: Midwinter celebration of evergreens, gifts, and carols | warm festive wintry bright joyful traditional | tree santa gift snow carol | december star pine
easter: Springtime observance symbolizing renewal and bright eggs | bright festive spring pastel hopeful traditional | egg bunny spring bloom sunday | lily basket dawn
coronation: Solemn ceremony placing a crown on a new monarch | royal grand formal historic ornate ceremonial | crown king queen throne palace | gold robe abbey
marathon: Grueling long-distance footrace testing pure stamina | long tiring athletic outdoor steady historic | run mile race finish stamina | greece track shoes
parade: Festive procession of floats and bands down main street | loud colorful lively public rhythmic festive | march float band crowd street | drum flag banner
banquet: Lavish long-table dinner hosted for honored guests | grand lavish warm abundant formal festive | feast dinner hall table roast | wine crown toast
jubilee: Landmark anniversary celebrated across a whole realm | grand joyful historic festive golden royal | anniversary silver golden royal cheer | celebration crown year
fiesta: Lively plaza celebration bursting with music and color | warm colorful loud festive lively sunny | spain mexico music dance street | guitar lantern joy

== 2 | A famous historical figure
einstein: Wild-haired physicist who reshaped space and time | smart genius scientific wild curly iconic | relativity physics gravity atom genius | equation science brain
shakespeare: Playwright whose verses still echo on every stage | poetic dramatic literary classic british iconic | hamlet sonnet theater bard play | globe stage ink
newton: Mathematician inspired by falling fruit and motion | logical precise scientific classic british brilliant | gravity apple calculus prism physics | optics law math
mozart: Prodigy composer whose melodies danced effortlessly | musical brilliant lively classical graceful iconic | symphony vienna opera piano prodigy | music concert note
picasso: Bold Spanish painter who fractured perspective itself | artistic bold colorful modern creative iconic | painting canvas spain brush abstract | portrait art blue
cleopatra: Charismatic final ruler of ancient Egypt's throne | royal clever glamorous ancient powerful iconic | egypt nile queen pharaoh caesar | gold crown snake
napoleon: Short Corsican general who redrew the map of Europe | ambitious bold military strategic historic fierce | france emperor battle waterloo army | crown cannon march
galileo: Astronomer who pointed a lens skyward and challenged dogma | curious bold scientific optical historic brilliant | telescope jupiter italy stars orbit | lens moon trial
darwin: Naturalist whose island voyage transformed biology | patient observant scientific historic analytical quiet | evolution finch galapagos species voyage | nature biology fossil
tesla: Visionary engineer who tamed alternating electric currents | electric brilliant eccentric modern scientific glowing | electricity coil current lightning motor | spark patent wire
beethoven: Tempestuous composer who wrote symphonies without hearing | passionate loud dramatic classical powerful iconic | symphony piano deaf ninth germany | orchestra music storm
aristotle: Greek thinker who cataloged logic, ethics, and nature | wise logical classical ancient scholarly foundational | greece philosophy plato logic athens | school science scroll
plato: Athenian philosopher who imagined shadows in a cave | wise philosophical ancient classical deep ideal | greece academy socrates cave philosophy | dialogue athens scroll
curie: Pioneering scientist who unlocked glowing atomic mysteries | brave brilliant scientific persistent luminous pioneering | radiation chemistry nobel physics uranium | element lab glow
lincoln: Tall frontier leader who guided a divided nation | tall honest solemn historic noble bearded | president emancipation speech union hat | civil beard law
caesar: Roman commander who crossed the river into history | bold powerful military ancient roman ambitious | rome senate empire general dagger | laurel sword crown
socrates: Street philosopher who taught purely by asking questions | wise humble curious ancient greek sharp | philosophy athens question hemlock wisdom | plato dialogue logic
michelangelo: Master who carved marble giants and painted ceilings | artistic grand patient classical powerful iconic | david marble sculpture fresco chapel | italy chisel paint
gandhi: Quiet leader who shook an empire without violence | peaceful humble thin calm historic noble | india peace nonviolence march salt | freedom cloth soul
mandela: Imprisoned visionary who united a fractured rainbow nation | brave patient noble peaceful forgiving iconic | africa freedom prison president peace | justice hope leader

== 2 | A famous landmark or wonder
colosseum: Elliptical Roman arena built for roaring crowds | ancient grand stony curved historic iconic | rome gladiator arena arch stone | empire ruin crowd
acropolis: High fortified hilltop crowned with classical temples | ancient high rocky stony sunny historic | athens greece parthenon temple hill | marble pillar sky
stonehenge: Prehistoric circle of towering standing stones | ancient mysterious stony circular quiet rugged | england stones solstice circle druid | ancient grass fog
pyramids: Monumental desert tombs aligned with ancient stars | huge triangular ancient sandy desert iconic | egypt giza pharaoh tomb stone | nile desert sphinx
alhambra: Red-walled Moorish palace famed for intricate arches | ornate red historic geometric graceful scenic | spain granada palace courtyard mosaic | arch fountain islam
everest: Highest frozen summit piercing the jet stream | tall high freezing snowy dangerous majestic | mountain himalayas nepal climb summit | snow ice peak
pantheon: Ancient domed sanctuary with an open eye to the sky | domed round classical stony grand quiet | rome dome temple marble ceiling | arch pillar stone
parthenon: Marble temple dedicated to Athens' patron goddess | classical white stony ancient iconic carved | greece athens marble temple athena | pillar ruin hill
kremlin: Walled citadel of red brick and colorful onion domes | grand fortified red historic ornate political | moscow russia fortress dome square | palace tower wall
versailles: Gilded French palace of endless mirrors and gardens | ornate golden grand formal royal lavish | france palace mirrors garden king | chandelier court gold
angkor: Jungle-wrapped temple complex of carved sandstone towers | ancient lush stony intricate sacred mysterious | cambodia temple jungle stone ruin | moat lotus tower
petra: Rose-red ancient city carved straight into canyon cliffs | red rosy desert carved ancient hidden | jordan canyon rock cliff tomb | desert sand arch

== 2 | A river, sea, or geographic region
amazon: Winding tropical giant carrying more fresh water than any other | huge lush wet green wild tropical aquatic | river brazil jungle rainforest canopy | boat fish palm
nile: Ancient northward river sustaining civilizations across arid sands | long historic ancient dry desert warm aquatic | egypt river cairo pyramid delta | camel sand water
sahara: Immense sea of shifting golden dunes under relentless sun | huge dry hot arid sandy golden vast | desert africa dune camel oasis | mirage heat dust
alps: Jagged snow-dusted spine arching across central Europe | tall cold snowy icy scenic mountainous majestic | switzerland mountain ski peak glacier | snow chalet summit
andes: Longest continental mountain range hugging South America's edge | long high rugged rocky cold mountainous scenic | peru mountain peak argentina inca | snow ridge sky
pacific: Deepest and widest body of water on the planet | vast deep blue aquatic endless coastal wild | ocean island wave typhoon reef | sea ship blue
atlantic: Stormy ocean separating the Old World from the New | vast stormy cold deep blue aquatic windy | ocean ship iceberg tide coast | sea voyage wave
mediterranean: Sun-warmed inland sea ringed by ancient olive groves | sunny warm blue historic coastal scenic aquatic | sea greece italy spain island | olive boat sun
antarctica: Frozen southern continent swept by fierce polar winds | cold icy frozen white barren vast polar | ice penguin glacier pole snow | frost arctic wind
thames: Historic tidal waterway curving past royal landmarks | foggy historic dark tidal urban aquatic | london england river bridge tower | boat dock mist
danube: Storied river flowing through ten European capitals | long historic scenic wide graceful aquatic | vienna europe river bridge waltz | castle boat valley
ganges: Sacred wide river winding from snowy peaks to delta | sacred wide warm ancient crowded aquatic | india river temple lotus bath | monsoon delta flow
caribbean: Turquoise tropical basin dotted with palm-fringed islands | warm sunny turquoise tropical festive coastal aquatic | island sea coral beach pirate | palm reef rum
kilimanjaro: Solitary snow-capped giant rising above African plains | tall volcanic snowy scenic majestic high | africa mountain tanzania summit peak | savanna cloud ice

== 3 | A mythological or literary figure
zeus: Sky sovereign wielding crackling bolts from Olympus | powerful loud stormy royal towering mythical | lightning olympus thunder greek eagle | god sky crown
apollo: Radiant patron of music, prophecy, and sunlight | bright golden musical poetic radiant graceful | sun harp oracle greek light | arrow bow laurel
athena: Helmeted strategist born already armed with wisdom | wise strategic sharp armored noble protective | owl wisdom athens shield greek | spear olive war
thor: Boisterous storm guardian swinging a heavy iron weapon | strong loud stormy heavy fierce heroic | hammer thunder lightning norse viking | storm anvil sky
odin: One-eyed wanderer trading sight for forbidden wisdom | wise mysterious ancient dark strategic northern | norse raven valhalla spear magic | rune wolf crow
poseidon: Sea ruler shaking coastlines with a three-pronged staff | fierce aquatic stormy powerful deep wild | trident ocean sea wave earthquake | horse greek blue
hades: Stern keeper of the silent realm beneath the earth | dark cold stern subterranean quiet wealthy | underworld shadow cerberus death greek | gold throne dark
hercules: Demigod hero famed for twelve impossible trials | huge strong heroic muscular fierce legendary | strength labors lion greek hero | club myth brave
achilles: Swift warrior undone by a single unprotected spot | fast fierce proud armored tragic heroic | heel troy warrior spear greek | shield battle armor
medusa: Cursed figure whose direct gaze turns flesh to stone | deadly venomous serpentine stony dark tragic | snakes stone gaze monster greek | mirror shield hair
dracula: Aristocratic shadow presiding over a misty castle | pale dark nocturnal aristocratic eerie gothic | vampire transylvania blood fangs cape | bat coffin night
sherlock: Sharp-eyed sleuth reading whole biographies from dust | clever analytical observant sharp logical british | detective holmes pipe clue magnifying | london mystery hat
hamlet: Brooding prince torn between doubt and vengeance | tragic poetic dark thoughtful indecisive royal | denmark prince skull ghost shakespeare | sword play crown
odysseus: Resourceful voyager taking ten years to reach home | clever cunning patient nautical adventurous heroic | troy ithaca voyage ship siren | bow sea greek
arthur: Legendary monarch who drew royal steel from stone | noble royal heroic legendary medieval brave | camelot sword knight round legend | merlin crown king
merlin: Bearded adviser weaving ancient spells at royal court | wise mysterious bearded magical ancient clever | wizard camelot magic staff arthur | spell dragon mist
frankenstein: Restless scholar whose stitched creation escaped control | dark gothic eerie tragic electric scientific | monster lightning lab doctor bolt | storm horror book
prometheus: Defiant titan who smuggled stolen fire to mortals | bold defiant fiery noble tragic ancient | fire titan olympus eagle chain | flame spark myth
loki: Mischievous shapeshifter who delights in clever chaos | cunning playful sneaky mischievous chaotic clever | norse mischief illusion fire prank | thor myth god

== 3 | A historical era or movement
renaissance: European rebirth of classical art, science, and perspective | artistic bright cultured historic creative classical | italy vinci fresco humanism rebirth | florence marble art
crusade: Medieval expedition marching across lands under banners | medieval fierce armored historic religious long | knight castle jerusalem sword banner | armor march war
exodus: Mass departure of a whole people toward distant promise | long ancient historic arduous collective solemn | desert journey departure escape egypt | staff sea march
revolution: Sudden sweeping upheaval overturning an old order | fierce loud rapid historic bold chaotic | revolt banner freedom change uprising | france crowd spark
reformation: Religious split sparked by nailed theses and printed pages | historic scholarly bold religious contentious european | church luther print thesis protest | bible debate era
inquisition: Stern tribunal hunting forbidden beliefs in shadows | grim dark stern historic fearful secretive | trial heresy spain court dungeon | cloak judge flame
armistice: Formal halt to gunfire signed at the eleventh hour | quiet solemn historic peaceful relieved brief | truce ceasefire treaty peace war | november bell stop
prohibition: Dry decade that drove music and drinks underground | dry secretive jazzy retro illegal urban | twenties jazz alcohol ban bootleg | raid barrel secret
enlightenment: Age of reason placing logic and inquiry above dogma | bright logical scholarly rational progressive historic | reason science philosophy liberty print | thinker light book
baroque: Lavish dramatic style dripping with gold and movement | ornate dramatic lavish grand musical golden | harpsichord opera palace gold ornate | church art rich
medieval: Era of stone keeps, guilds, and illuminated manuscripts | ancient stony dark rugged feudal historic | castle knight feudal sword plague | armor tavern king
antiquity: Distant classical age of temples, scrolls, and empires | ancient classical stony historic timeless grand | rome greece empire marble ruin | scroll myth pillar
colonialism: Global era of distant empires, trade ships, and borders | vast naval political historic contentious global | empire ship trade colony map | spice flag coast
romanticism: Passionate artistic revolt celebrating wild nature and feeling | passionate emotional dramatic poetic wild scenic | poetry storm nature emotion art | melody heart free

== 3 | A field of study or science
algebra: Branch of mathematics balancing unknown symbols and equations | logical abstract precise analytical structured symbolic | equation matrix variable vector solve | math linear proof
geometry: Study of points, angles, curves, and spatial shapes | visual precise spatial structured logical clean | triangle circle angle proof shape | compass line plane
astronomy: Observation of stars, planets, and distant cosmic light | cosmic nocturnal vast optical scientific quiet | telescope star planet galaxy orbit | space nebula moon
biology: Science exploring every living cell, organism, and ecosystem | natural living organic green analytical scientific | cell dna organism life nature | microscope plant gene
chemistry: Study of elements, bonds, and fiery transformations | analytical colorful reactive scientific experimental precise | atom molecule beaker reaction element | acid flask lab
physics: Fundamental laws governing force, light, motion, and energy | logical mathematical exact scientific cosmic deep | gravity energy wave force quantum | newton einstein atom
psychology: Inquiry into perception, memory, emotion, and behavior | human thoughtful analytical caring clinical deep | mind brain memory behavior emotion | therapy dream think
archaeology: Uncovering buried civilizations layer by dusty layer | dusty ancient patient outdoor historic analytical | fossil ruin dig artifact tomb | shovel clay past
philosophy: Deep questioning of truth, meaning, ethics, and existence | thoughtful abstract timeless quiet deep logical | socrates plato ethics reason wisdom | logic mind truth
economics: Analysis of markets, trade, scarcity, and human incentives | analytical numeric global structured strategic modern | market money trade supply inflation | bank graph coin
linguistics: Scientific study of grammar, sound, and living languages | verbal analytical cultural structured subtle global | language syntax speech word dialect | grammar tongue script
botany: Study of roots, petals, forests, and plant life | green natural leafy calm outdoor scientific | plant flower leaf seed tree | fern garden soil
geology: Reading Earth's deep past inside layers of rock | rocky earthy ancient rugged outdoor scientific | rock fossil volcano strata mineral | granite tectonic quake
meteorology: Tracking pressure, clouds, and storms across the sky | windy cloudy dynamic atmospheric scientific predictive | weather forecast radar barometer storm | rain cloud front
cryptography: Art and math of hiding secrets inside ciphers | secretive mathematical sharp logical digital protective | cipher code key secret prime | matrix lock decode
anatomy: Detailed mapping of bones, muscles, and living organs | clinical precise structural biological medical detailed | skeleton muscle organ bone skull | body nerve heart

== 3 | An abstract concept or phenomenon
gravity: Invisible pull keeping planets and footsteps grounded | heavy invisible steady universal downward cosmic | apple orbit weight fall newton | earth pull space
echo: Returning ghost of a sound bouncing off stone | hollow repeating acoustic distant fading eerie | canyon cave sound bounce repeat | voice wall wave
mirage: Shimmering false pool conjured by desert heat | illusory bright hot shimmering deceptive dry | desert heat optical illusion water | sand sun vision
paradox: Statement that contradicts itself yet rings strangely true | clever puzzling logical circular mysterious sharp | logic riddle contradiction loop puzzle | mind truth twist
irony: Sharp gap between what is said and what unfolds | witty sharp clever subtle humorous twisted | sarcasm satire twist contrast humor | story wit fate
karma: Quiet belief that every action circles back to its sender | balanced spiritual circular moral timeless subtle | fate balance destiny cause effect | wheel soul deed
entropy: Steady drift of ordered systems toward scattered disorder | gradual chaotic scientific irreversible cosmic cold | disorder heat physics chaos decay | arrow time energy
symmetry: Exact mirror balance shared across matching halves | balanced geometric clean harmonious visual exact | mirror reflection balance pattern shape | butterfly crystal math
momentum: Unstoppable forward push built from mass and speed | fast heavy moving forceful steady dynamic | speed mass motion push physics | train impact roll
illusion: Clever trick persuading your eyes to see the impossible | deceptive visual magical clever subtle mysterious | magic mirage trick mind shadow | mirror stage eye
destiny: Unseen thread thought to guide a life's final path | mysterious timeless grand poetic solemn inevitable | fate future star path fortune | oracle journey life
rhythm: Repeating pulse that holds music and motion together | steady musical bouncy continuous patterned lively | beat drum tempo pulse dance | heart wave groove
shadow: Dark silhouette stretching wherever light is blocked | dark silent flat shifting cool quiet | light silhouette shade eclipse night | sun ground dark
silence: Complete absence of sound hanging heavy in the air | quiet still empty calm hushed deep | quiet mute hush peace void | night snow library
harmony: Separate voices blending smoothly into one rich chord | smooth peaceful balanced musical gentle sweet | chord music melody peace unity | choir note blend
chaos: Wild unpredictable swirl where every rule breaks down | wild loud messy fast turbulent intense | disorder storm anarchy tangle random | noise spin wild

== 3 | Modern technology or computing
algorithm: Step-by-step mathematical recipe guiding a machine | logical precise structured fast digital analytical | code compute logic sort step | math matrix software
internet: Global web linking billions of screens in milliseconds | vast fast modern global digital wireless | web network browser server email | link cloud online
satellite: Orbiting relay beaming signals back down to Earth | high orbital cosmic metallic modern silent | orbit space signal dish radar | moon radio sky
battery: Compact cell storing chemical power on demand | compact electric heavy portable modern energetic | charge power volt lithium energy | wire cell device
laser: Focused narrow beam of perfectly aligned light | bright sharp narrow precise modern red | beam light optics cut precision | prism lens energy
robot: Programmable machine built to sense and act | metallic electric precise modern mechanical smart | machine sensor gear motor circuit | steel wire arm
silicon: Abundant crystal forming the heart of every microchip | hard gray crystalline modern scientific tiny | chip circuit computer sand crystal | tech processor wafer
quantum: Realm of physics where particles behave like waves | tiny strange scientific abstract modern deep | physics atom particle wave photon | energy spin light
browser: Window that turns raw web code into live pages | digital visual modern interactive fast clean | web internet page link click | screen search tab
firewall: Digital gatekeeper blocking unwanted network traffic | protective digital defensive strong invisible secure | security network block shield filter | guard code safe
database: Structured vault storing millions of searchable records | structured organized vast digital precise fast | table query data server record | matrix index store
compiler: Translator turning human-written code into machine instructions | logical technical precise fast structural digital | code program language syntax build | binary software run
pixel: Single tiny colored square making up a digital picture | tiny square bright colorful digital flat | screen image grid art retro | display color dot
wireless: Transmitting data cleanly through open air without cords | invisible fast modern airy clean mobile | signal radio wave wifi network | air antenna link
== 1 | A famous food or drink
ice cream: Scooped cold sweetness that melts in warm sun | cold sweet creamy frozen soft smooth edible | cone scoop vanilla sundae freezer | dessert summer melt
hot dog: Classic stadium snack tucked into a long bun | warm savory salty long soft edible | mustard ketchup bun stadium sausage | grill baseball snack
french fries: Crisp golden strips dusted with salt | salty crispy crunchy golden hot fried edible | potato ketchup burger fast salt | oil crunch snack
apple pie: Warm spiced orchard slices beneath flaky lattice | sweet warm flaky baked fruity golden edible | crust cinnamon oven autumn vanilla | fruit pastry dessert
peanut butter: Thick nutty spread that sticks to the roof of your mouth | creamy thick salty sweet nutty smooth edible | jelly sandwich toast nut jar | bread spoon snack
grilled cheese: Melted golden comfort pressed between crisp slices | hot warm crispy melted savory golden edible | bread cheddar butter skillet toast | soup melt sandwich
fried rice: Wok-tossed grains crackling with savory flavor | hot savory warm aromatic seasoned fried edible | wok egg soy onion grain | asia dinner bowl
cotton candy: Spun airy clouds of pure sugar on a paper stick | sweet soft light pink fluffy airy edible | carnival sugar fair pink spin | sweet melt stick
maple syrup: Dark amber sap poured generously over morning stacks | sweet thick amber golden sticky warm liquid edible | pancake waffle canada tree sap | breakfast pour bottle
green tea: Earthy emerald brew sipped quietly for calm | warm calm earthy green herbal fragrant liquid edible | herbal leaf japan cup steep | zen mug hot
hot chocolate: Steaming velvety cocoa topped with melting puffs | hot warm sweet rich brown creamy liquid edible | cocoa cream winter mug milk | fire cozy cup
orange juice: Bright morning glass pressed fresh from citrus groves | cold sweet tangy citrus bright fresh liquid edible | breakfast vitamin fruit glass peel | morning sun cup
root beer: Foamy spiced soda often crowned with a cold scoop | sweet cold dark frothy spiced sparkling liquid edible | float soda foam mug vanilla | ice bottle drink
bubble tea: Sweet milky drink hiding chewy pearls at the bottom | sweet cold milky playful soft asian liquid edible | taiwan straw pearl milk tea | cup ice snack
garlic bread: Toasted fragrant slices brushed with herb butter | warm crispy savory aromatic spiced baked edible | pasta toast butter herb loaf | oven slice italian
banana split: Three cold scoops nestled inside a sliced yellow boat | cold sweet fruity creamy colorful rich edible | sundae cherry ice cream whip | dessert bowl spoon

== 1 | A wild creature (multi-word)
polar bear: Massive white hunter stalking across frozen sea ice | huge heavy white cold icy fierce polar aquatic | arctic ice snow paw seal | frost bear north
blue whale: Largest living creature ever to glide through Earth's seas | huge giant massive deep blue gentle aquatic | ocean mammal giant song plankton | sea deep water
sea turtle: Armored ocean voyager returning to sandy beaches | slow armored green scales gentle coastal aquatic | shell ocean beach reef flipper | sand swim marine
red panda: Fluffy rust-colored climber curled high in bamboo branches | small cute fluffy red furry agile terrestrial | bamboo forest tail tree asia | fur climb mammal
bald eagle: Sharp-eyed white-headed raptor soaring above mountain rivers | fierce sharp large soaring feathered flying wild | talon america wingspan sky hawk | feather nest bird
killer whale: Striking black-and-white predator hunting in coordinated pods | huge fast black white fierce smart predatory aquatic | orca ocean pod fin dolphin | sea hunt cold
snow leopard: Ghostly spotted cat prowling high Himalayan cliffs | fast spotted gray white elusive fierce mountainous | mountain cat snow fur peak | stealth rock cold
flying squirrel: Nocturnal forest glider stretching furry wings between trunks | small soft agile gliding nocturnal furry flying | tree glide forest night branch | woods jump fur
king cobra: Hooded forest serpent rising tall when cornered | long venomous poisonous fierce scales deadly wild | snake venom hood jungle fang | reptile hiss scale
honey bee: Striped golden pollinator buzzing from blossom to hive | small yellow striped busy buzzing flying sweet | hive wax nectar flower sting | pollen swarm wing
lady bug: Tiny spotted red beetle welcomed in every garden | small tiny red spotted round gentle flying | garden beetle spots leaf insect | shell luck red
great white: Iconic ocean apex predator slicing silently beneath waves | huge fast fierce sharp gray predatory aquatic | shark fin teeth jaws ocean | bite deep sea

== 1 | A famous place or city
new york: Towering island skyline of yellow cabs and bright marquees | tall crowded fast bright modern loud urban | manhattan broadway subway statue harbor | skyline bridge tower
los angeles: Sunlit Pacific sprawl famed for studio lots and palms | sunny warm sprawling glamorous coastal modern | hollywood beach cinema palm california | film star sun
san francisco: Foggy steep hills linked by clanging cable cars | foggy hilly scenic coastal breezy historic | bay bridge cable california hill | fog tram ocean
las vegas: Neon oasis glittering around the clock in the desert | bright loud neon desert warm lively nocturnal | casino desert strip dice lights | hotel show night
hong kong: Steep harbor towers glowing above busy ferry lanes | crowded bright modern vertical coastal vibrant | harbor skyline island ferry asia | bay neon tower
rio de janeiro: Mountain-ringed bay pulsing with drums and white beaches | sunny colorful lively festive coastal tropical | brazil carnival samba beach statue | ocean dance sun
buenos aires: Grand South American avenues echoing with late-night tango | passionate elegant lively historic cultured scenic | argentina tango plaza steak avenue | dance wine south
mexico city: High-altitude metropolis built atop an ancient island capital | vibrant historic crowded colorful high lively | mexico aztec plaza taco highland | art market sun
cape town: Dramatic flat-topped peak overlooking two meeting oceans | scenic coastal windy sunny mountainous dramatic | africa mountain ocean bay penguin | cliff sea view
united states: Coast-to-coast republic of highways, parks, and skylines | vast diverse modern loud coastal historic | america eagle flag highway congress | canyon city stars
united kingdom: Historic island realm of castles, rain, and royal pageantry | historic rainy cultured royal scenic coastal | britain london crown tea island | castle pub fog
south korea: High-speed peninsula fusing mountain temples with bright neon | modern fast vibrant mountainous coastal asian | seoul palace tech river music | city mountain glow
new zealand: Lush southern islands of fjords, sheep, and green peaks | green scenic wild peaceful mountainous coastal | island fjord sheep kiwi glacier | nature mountain sea
south africa: Sun-drenched southern tip famed for safaris and coastlines | sunny wild diverse scenic coastal rugged | safari lion cape gold diamond | savanna ocean sun
north pole: Frozen Arctic crown where every compass needle points | cold icy frozen snowy polar barren northern | arctic santa ice aurora compass | snow frost winter
south pole: Wind-scoured icy plateau at the very bottom of Earth | cold icy frozen barren windy polar southern | antarctica ice glacier penguin snow | frost cold wind

== 2 | A world wonder or landmark
eiffel tower: Wrought-iron lattice rising gracefully above Parisian rooftops | tall iron metallic historic romantic iconic | paris france iron skyline spire | arch lights view
great wall: Winding stone barrier snaking across misty northern ridges | long ancient stony historic massive rugged | china stone mountain dragon fortress | brick ridge walk
taj mahal: Gleaming white marble mausoleum mirrored in a still pool | white marble ornate romantic symmetric iconic | india dome marble tomb garden | palace ivory love
statue of liberty: Green copper beacon holding a golden flame over the harbor | tall green metallic historic proud iconic | torch harbor nyc freedom copper | crown island boat
golden gate: Rust-red suspension towers piercing coastal morning fog | tall red metallic foggy iconic coastal | bridge bay fog california span | steel cable ocean
mount fuji: Symmetrical snow-dusted volcanic cone framed by cherry blossoms | tall snowy volcanic symmetric scenic iconic | japan volcano peak summit snow | mountain cloud sky
mount olympus: Cloud-wreathed Greek massif once imagined as a divine throne | tall high rocky mythical ancient majestic | greece zeus gods peak summit | cloud myth stone
niagara falls: Thundering horseshoe curtain of white mist between nations | loud wet rushing massive powerful aquatic | waterfall river mist spray boat | cliff water roar
grand canyon: Mile-deep red gorge exposing billions of years of stone | deep wide red rocky arid majestic | arizona river cliff desert gorge | canyon stone sun
leaning tower: White marble bell cylinder famous for its stubborn tilt | white tall tilted historic stony iconic | italy pisa marble bell tilt | column arch stone
big ben: Iconic riverside clock tower chiming across Westminster | tall loud historic gothic accurate metallic | london clock bell parliament thames | ring time tower
great barrier reef: Living underwater mosaic visible even from orbit | colorful vast living aquatic tropical scenic | australia coral ocean fish scuba | sea blue reef
forbidden city: Vast walled palace complex of crimson gates and golden roofs | grand red golden historic ornate royal | china beijing palace emperor gate | courtyard dragon roof
easter island: Remote Pacific volcano slopes watched by giant carved heads | remote ancient stony mysterious oceanic volcanic | pacific statues stone cliff island | ocean face rock
dead sea: Hypersaline desert lake where swimmers float effortlessly | salty dry low buoyant arid aquatic | salt float desert mineral israel | water mud sink
victoria falls: Roaring African cascade known locally as thundering smoke | loud wet tall wild misty aquatic | africa waterfall river mist gorge | rainbow spray roar

== 2 | A sport, game, or ride
table tennis: Blistering spins traded across a sleek indoor tabletop | fast indoor agile quick precise rhythmic | paddle ping pong net ball | table spin serve
ice hockey: High-speed clashes chasing a frozen rubber disc | fast cold icy rough loud physical competitive | puck stick skates rink goalie | ice canada net
figure skating: Graceful leaps and dizzying spins carved into smooth ice | graceful cold icy athletic artistic smooth | blades ice jump spin rink | music dance frost
martial arts: Disciplined combat traditions uniting balance, speed, and focus | disciplined fast agile strong physical traditional | karate judo belt kick dojo | focus strike calm
scuba diving: Weightless exploration breathing calmly beneath ocean reefs | deep wet calm aquatic adventurous clear | tank mask reef ocean coral | fish swim bubble
rock climbing: Gripping tiny stone edges high above the valley floor | high rugged strong athletic steep outdoor | cliff rope chalk harness peak | granite grip height
bungee jumping: Heart-stopping plunge arrested by an elastic cord | fast high wild thrilling daring outdoor | bridge cord jump fall canyon | height rush air
water polo: Exhausting aquatic match played without ever touching bottom | wet tiring athletic physical team aquatic | pool ball swim goal cap | splash pass throw
beach volleyball: Diving digs across warm sun-baked coastal sand | sunny sandy warm athletic outdoor team | net sand spike dive summer | coast sun jump
board game: Tabletop strategy gathered around dice, tokens, and cards | strategic social indoor classic playful wooden | dice cards pawns table turn | family night win
hide and seek: Quiet childhood classic of counting, shadows, and sudden laughs | quiet playful sneaky nostalgic social quick | count seek shadow closet laugh | kids game find
escape room: Ticking clock puzzle where every clue unlocks the exit | puzzling tense clever indoor mysterious timed | lock clue riddle key code | door team solve
roller coaster: Rattling climb followed by stomach-dropping loops and turns | fast loud high thrilling metallic wild | track loop drop park scream | rail speed ride
ferris wheel: Giant glowing vertical ring turning slowly over the skyline | tall slow round bright scenic romantic | carnival wheel cab view lights | park height sky
treasure hunt: Winding trail of cryptic hints leading to a hidden prize | curious adventurous playful mysterious active | map clue gold chest riddle | compass quest find
tug of war: Pure collective grit pulling a single rope across the line | strong physical loud team gritty competitive | rope pull strength team mud | grip heave win

== 2 | An iconic object or creation
electric guitar: Amplified six-string voice that defined rock stages | loud electric metallic sleek modern musical | amp rock solo strings chord | concert stage riff
grand piano: Sweeping glossy lid projecting resonant hammered strings | grand glossy black classical heavy musical | keys ivory concert symphony bench | melody chord music
drum kit: Chrome cymbals and booming shells driving the backbeat | loud rhythmic metallic energetic acoustic musical | snare cymbals sticks beat bass | rock band tempo
music box: Delicate wind-up chest chiming a tiny nostalgic lullaby | small delicate musical nostalgic metallic vintage | wind melody bell gears tune | box song key
fire truck: Flashing red powerhouse racing ladders and hoses to flames | loud red fast heavy urgent protective | siren ladder hose rescue engine | flame water bell
hot air balloon: Colorful fabric dome drifting silently over morning valleys | colorful high quiet buoyant airy scenic | basket flame sky float cloud | wind dawn drift
tree house: Secret wooden hideout nailed high among leafy branches | wooden cozy high playful nostalgic outdoor | branch ladder woods fort plank | leaf climb sky
light bulb: Glass filament globe turning invisible current into daylight | bright glass glowing electric warm iconic | edison lamp switch spark glow | wire bright idea
alarm clock: Persistent bedside bell jolting sleepers into morning | loud persistent rhythmic urgent metallic indoor | wake ring morning clock time | bell dial night
time capsule: Sealed metal vessel buried to speak to future generations | sealed metallic historic nostalgic hidden quiet | bury future letter relic memory | box earth past
crystal ball: Translucent glass sphere prized by theatrical fortune tellers | clear round glass mysterious glowing smooth | fortune future magic vision oracle | mist spell table
magic wand: Slender carved stick flicked to spark sudden enchantments | thin wooden magical playful mysterious light | wizard spell spark charm star | trick hat glow
flying carpet: Woven fairytale rug skimming swiftly above desert domes | woven colorful magical flying graceful light | rug myth desert sky wind | legend weave float
mona lisa: Enigmatic Renaissance portrait famous for an unreadable smile | classic quiet artistic historic subtle iconic | vinci louvre painting smile frame | paris art canvas
starry night: Swirling cobalt sky painted in bold glowing brushstrokes | bright blue swirling artistic iconic nocturnal | gogh painting stars moon cypress | canvas art dream
trojan horse: Hollow wooden gift concealing an ambush inside city walls | huge wooden hollow sneaky ancient historic | troy greece trap wooden siege | myth soldier gate

== 3 | Space, science, or tech
black hole: Collapsed stellar abyss whose gravity traps even light | dark heavy dense cosmic silent extreme space | gravity horizon star void galaxy | cosmos light mass
solar system: Sun-anchored family of orbiting worlds, moons, and belts | cosmic vast orbital circular planetary space | sun planet earth mars orbit | saturn space ring
milky way: Band of hundreds of billions of stars arching overhead | vast luminous starry cosmic nocturnal space | galaxy stars spiral cosmos nebula | night sky arm
big bang: Primordial expansion marking the dawn of space and time | huge explosive ancient fiery cosmic bright space | universe origin cosmos expansion star | physics light dawn
dark matter: Unseen cosmic scaffold holding spinning galaxies together | invisible mysterious heavy cosmic silent scientific | galaxy gravity physics universe void | space mass hidden
shooting star: Brief bright streak vanishing across a midnight sky | fast bright glowing fleeting nocturnal space | meteor streak night wish sky | flash rock cosmos
northern lights: Shimmering curtains of emerald and violet over polar ice | bright colorful glowing polar nocturnal scenic | aurora arctic sky magnetic glow | polar green night
solar eclipse: Rare midday twilight when moon hides sun behind a glowing ring | rare dark circular dramatic celestial solar space | sun moon shadow corona ring | sky dark alignment
space station: Orbiting laboratory circling Earth sixteen times a day | high orbital modern metallic silent scientific space | astronaut orbit nasa module dock | cosmos sky zero
ozone layer: Fragile high-altitude shield absorbing harsh solar rays | protective thin atmospheric invisible scientific high | sky atmosphere sun shield earth | ultraviolet gas air
climate change: Long-term global shift warming oceans and reshaping weather | global warm urgent atmospheric scientific serious | earth carbon ocean glacier weather | storm heat melt
chain reaction: Self-sustaining cascade where each event triggers the next | rapid explosive cascading energetic scientific | domino nuclear spark atom cascade | energy trigger burst
light year: Vast astronomical yardstick measuring distance, not time | vast long distant cosmic fast scientific space | star distance light speed galaxy | cosmos meter space
periodic table: Color-coded wall chart organizing every known chemical element | structured logical scientific colorful iconic | chemistry atom element hydrogen gold | lab chart metal
double helix: Twisted molecular staircase encoding the blueprint of life | twisted spiral microscopic biological scientific | dna gene cell biology strand | code helix life
artificial intelligence: Software systems learning patterns, language, and reasoning | smart modern digital fast logical analytical | machine neural model algorithm data | robot code mind
machine learning: Algorithms improving automatically through statistical experience | logical modern digital predictive analytical smart | data model train neural matrix | vector code graph
virtual reality: Head-mounted digital worlds responding to every turn of your head | modern digital visual glowing interactive futuristic | headset simulation avatar world screen | game cyber lens
video game: Interactive digital arena uniting art, code, and player skill | interactive digital colorful playful modern lively | console controller level pixel score | arcade screen play
search engine: Instant index sorting billions of web pages in a blink | fast digital global smart logical modern | web query link internet page | browser result rank
cloud computing: Distant server farms delivering storage and power on demand | vast modern digital invisible global fast | server internet data network remote | host scale web
open source: Collaborative software whose code anyone can inspect and share | open collaborative modern digital logical free | code linux software license community | share build tool
time machine: Classic sci-fi contraption built to leap across centuries | metallic vintage futuristic mysterious imaginative | clock past future paradox portal | dial gears travel
solar panel: Dark crystalline grid turning sunlit photons into electricity | dark flat clean modern electric sunny | sun energy power roof silicon | green wire light

== 3 | History, culture, or phrase
world war: Global twentieth-century conflict reshaping borders across continents | fierce massive tragic global historic loud | treaty battle trench allied peace | history army map
cold war: Tense decades of espionage, proxy standoffs, and nuclear deterrence | tense secretive icy political historic global | spy missile wall soviet space | treaty shadow era
silk road: Ancient caravan network linking eastern looms to western ports | ancient long exotic scenic historic commercial | caravan spice china trade camel | desert silk gold
roman empire: Classical Mediterranean powerhouse of roads, legions, and arches | grand ancient stony powerful historic classical | rome caesar senate legion marble | colosseum law empire
space race: Fierce mid-century sprint to land footprints on the Moon | fast ambitious historic cosmic modern bold | moon rocket apollo orbit nasa | launch star era
gold rush: Frantic frontier stampede chasing gleaming nuggets in riverbeds | frantic greedy dusty historic adventurous golden | california mine pan nugget shovel | west river wealth
ice age: Frozen prehistoric epoch when glaciers swallowed whole continents | cold icy frozen ancient massive wintry | glacier mammoth frost snow tundra | winter chill stone
stone age: Dawn of human craft shaped from chipped flint and bone | ancient primitive stony rugged prehistoric earthy | flint cave spear fire mammoth | rock tool tribe
iron age: Transformative era when smelted metal replaced softer bronze | hard metallic ancient forged strong historic | forge steel sword anvil smith | furnace ore blade
industrial revolution: Steam-powered upheaval replacing hand looms with roaring factories | loud smoky fast metallic historic modern | steam factory engine coal rail | gear steel city
lunar new year: Lantern-lit spring festival guided by the twelve-animal zodiac | festive red bright colorful traditional lively | dragon lantern red envelope zodiac | spring parade feast
april fools: Lighthearted spring morning dedicated to harmless clever pranks | playful funny sneaky humorous witty bright | prank joke trick laugh spring | april smile hoax
olympic games: Ancient athletic tradition uniting nations under five rings | global athletic festive proud historic grand | torch medal gold stadium sprint | greece ring sport
world cup: Month-long global soccer festival uniting billions of fans | loud festive global athletic passionate lively | soccer goal trophy stadium chant | final match ball
leonardo da vinci: Renaissance polymath sketching flying machines beside immortal portraits | brilliant artistic curious historic creative iconic | renaissance mona painting italy sketch | genius invent art
marie curie: Double-Nobel pioneer who isolated glowing elements in a Paris shed | brave brilliant scientific persistent luminous historic | radiation physics chemistry nobel lab | element glow science
albert einstein: Patent clerk turned physics legend who curved spacetime itself | brilliant iconic scientific clever wild curious | relativity physics gravity atom math | equation light brain
nikola tesla: Brilliant inventor lighting up the modern world with alternating current | electric brilliant visionary modern glowing scientific | coil electricity lightning motor current | spark wire lab
joan of arc: Young French banner-bearer who rallied a kingdom in armor | brave fierce young historic armored noble | france armor banner sword siege | knight faith hero
sherlock holmes: Pipe-smoking Victorian detective solving mysteries from tiny clues | clever analytical observant sharp logical british | detective pipe london clue mystery | violin hat logic
robin hood: Hooded forest outlaw famous for stealing from the rich | brave clever nimble forested legendary noble | sherwood bow arrow gold forest | outlaw green arrow
silver lining: Quiet flash of hope glowing along the edge of dark clouds | hopeful bright subtle comforting poetic warm | cloud hope storm light optimism | shine calm sky
butterfly effect: Tiny flutter today cascading into a distant storm tomorrow | subtle chaotic delicate scientific poetic surprising | chaos wing storm ripple cascade | tiny wind shift
domino effect: One small push toppling an entire chain of waiting pieces | sequential rhythmic cascading predictable chain | tiles fall chain push line | trigger row fall
leap of faith: Bold jump taken without any guarantee of solid ground below | bold brave trusting dramatic hopeful daring | jump trust courage risk cliff | heart jump hope
deja vu: Eerie split-second feeling you have lived this exact moment before | eerie mysterious subtle strange familiar brief | memory moment familiar dream repeat | mind sense weird
rock and roll: Electric backbeat born in the fifties that shook every dance floor | loud electric energetic rebellious lively musical | guitar drums vinyl elvis stage | beat band dance
hip hop: Street-born culture uniting sharp rhymes, turntables, and breakdance | rhythmic urban bold lively modern musical | rap beat mic vinyl dance | rhyme groove bass
heavy metal: Thunderous distorted riffs and soaring vocals forged at full volume | loud heavy fierce dark energetic metallic musical | guitar drums amp leather stage | rock riff thunder
"""


def _parse(text: str) -> list:
    clues, cur = [], None
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("=="):
            level, category = [p.strip() for p in line[2:].split("|", 1)]
            cur = {"category": category, "level": int(level), "targets": {}}
            clues.append(cur)
        else:
            target, rest = line.split(":", 1)
            parts = [p.strip() for p in rest.split("|")]
            if len(parts) >= 4:
                hint_clue, desc, core, loose = parts[0], parts[1], parts[2], parts[3]
            elif len(parts) == 3:
                hint_clue, desc, core, loose = parts[0], "", parts[1], parts[2]
            else:
                hint_clue, desc, core, loose = "", "", parts[0], parts[1] if len(parts) > 1 else ""
            cur["targets"][target.strip().lower()] = {
                "clue": hint_clue,
                "desc": [w.lower() for w in desc.split()],
                "core": [w.lower() for w in core.split()],
                "loose": [w.lower() for w in loose.split()],
            }
    return clues


CLUES = _parse(CLUES_TEXT)


STOP_WORDS = {"of", "the", "and", "in", "on", "to", "a", "an", "da", "de"}


def phrase_tokens(phrase: str) -> list:
    """Split a single- or multi-word phrase into clean lowercase alphabetic tokens."""
    return [tok for tok in phrase.replace("-", " ").lower().split() if tok.isalpha()]


def required_words() -> set:
    """Every component word of all single/multi-word targets, descriptors, and associations."""
    words = set()
    for c in CLUES:
        for target, info in c["targets"].items():
            for tok in phrase_tokens(target):
                if tok not in STOP_WORDS:
                    words.add(tok)
            for grp in (info["desc"], info["core"], info["loose"]):
                for w in grp:
                    for tok in phrase_tokens(w):
                        if tok not in STOP_WORDS:
                            words.add(tok)
    return words


def data_signature() -> str:
    """Fingerprint of the required words, so app.py can tell if setup_data.py must be re-run."""
    return hashlib.md5("\n".join(sorted(required_words())).encode("utf-8")).hexdigest()
