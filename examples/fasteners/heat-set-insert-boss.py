"""Ribbed heat-set insert bosses: four gusseted bosses on a base plate take brass inserts, and a cover plate held above them drops screws through matching clearance holes. World right-handed Z-up, mm; base plate on Z=0, the bosses on the corners of a square centred on the Z axis."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, heat_set_insert, ribbed_heat_set_boss, safe_cut, safe_union, stand_on

SCREW = "M3"          #@ Insert size choices=M2,M2.5,M3,M4,M5
HEIGHT = 16.0         #@ Boss height (mm) range=13..40 step=1
RIBS = "4"            #@ Ribs choices=0,3,4,6
STATE = "installed"   #@ Inserts choices=installed,ready
PITCH = 40.0          # boss centres on a PITCH x PITCH square
BASE_T = 3.0
COVER_T = 3.0
COVER_GAP = 4.0       # the cover floats this far above the bosses so the screw path reads

insert, ins = heat_set_insert(SCREW)
# "installed": the bosses as they are after the inserts melted in (knurl-wide bores, no clash with the brass);
# "ready": the bosses you PRINT — holes narrower than the knurl — with the inserts waiting above them.
boss, clearance, spec = ribbed_heat_set_boss(SCREW, height=HEIGHT, ribs=int(RIBS), installed=STATE == "installed")

side = PITCH + 2.0 * spec.footprint_r + 6.0        # room for every rib inside the plate
lift = 0.0 if STATE == "installed" else ins.L + 2.0  # "ready": each insert's tip 2 mm above its boss mouth
base = stand_on(Box(side, side, BASE_T), 0)
cover_z = BASE_T + HEIGHT + COVER_GAP + lift
cover = stand_on(Box(side, side, COVER_T), cover_z)
insert_top = BASE_T + HEIGHT + lift
inserts = None
for x in (-PITCH / 2.0, PITCH / 2.0):
    for y in (-PITCH / 2.0, PITCH / 2.0):
        base = safe_union(base, stand_on(boss, BASE_T).moved(Pos(x, y, 0)), label="ribbed boss")  #@ Ribbed bosses x4
        cover = safe_cut(cover, stand_on(clearance, cover_z - 1.0).moved(Pos(x, y, 0)), label="screw clearance")  #@ Clearance holes x4
        placed = Pos(x, y, insert_top) * insert
        inserts = placed if inserts is None else inserts + placed

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("cover", geometry=cover, appearance=Appearance(color="#3d7cc9", material="plastic")),
    Body("inserts", geometry=inserts, appearance=Appearance(color="#c9a227", material="polished_metal"), purchased=ins.part),
])
