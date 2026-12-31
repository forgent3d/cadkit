"""Heat-set insert bosses: a base plate carries two bosses with brass inserts melted in, and a lid floating above it drops screws through matching clearance holes into them. World right-handed Z-up, mm; base plate on Z=0, bosses on the X axis."""
from build123d import Box, Pos
from cadkit import Appearance, Body, HEAT_SET_INSERTS, Model, heat_set_boss, heat_set_insert, safe_cut, safe_union, stand_on

SCREW = "M3"          #@ Screw size choices=M2,M2.5,M3,M4,M5,M6
LENGTH = "standard"   #@ Insert length choices=standard,short
STATE = "installed"   #@ Inserts choices=installed,ready
BOSS_X = 16.0         #@ Boss offset from centre (mm) range=10..22 step=1
LID_GAP = 4.0         #@ Lid lift above the bosses (mm) range=0..8 step=0.5
BASE_W, BASE_D, BASE_T = 60.0, 30.0, 3.0
LID_T = 3.0
LIFT = 3.0            # "ready": the inserts float this far above the boss mouths

# Short inserts exist for M3 / M4 / M5 only; the others fall back to their standard length.
length = LENGTH if LENGTH in HEAT_SET_INSERTS[SCREW] else "standard"
insert, ins = heat_set_insert(SCREW, length=length)
boss_h = ins.hole_depth + 2.0           # the helper's default: insert length + 1 mm hole + 2 mm floor
# "installed" shows the part AFTER the inserts went in (knurl-wide bore, so the brass shows no clash);
# "ready" is the boss you PRINT — a plain hole narrower than the knurl, the inserts waiting above it.
boss, clearance = heat_set_boss(SCREW, length=length, height=boss_h, installed=STATE == "installed")

base = stand_on(Box(BASE_W, BASE_D, BASE_T), 0)
lid_z = BASE_T + boss_h + LID_GAP
lid = stand_on(Box(BASE_W, BASE_D, LID_T), lid_z)
top = BASE_T + boss_h + (0.0 if STATE == "installed" else LIFT)
inserts = None
for x in (-BOSS_X, BOSS_X):
    base = safe_union(base, stand_on(boss, BASE_T).moved(Pos(x, 0, 0)), label="insert boss")  #@ Heat-set bosses x2
    lid = safe_cut(lid, stand_on(clearance, lid_z - 1.0).moved(Pos(x, 0, 0)), label="screw clearance")  #@ Clearance holes x2
    placed = Pos(x, 0, top) * insert
    inserts = placed if inserts is None else inserts + placed

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("lid", geometry=lid, appearance=Appearance(color="#3d7cc9", material="plastic")),
    Body("inserts", geometry=inserts, appearance=Appearance(color="#c9a227", material="polished_metal"), purchased=ins.part),
])
