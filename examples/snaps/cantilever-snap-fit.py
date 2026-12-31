"""Cantilever snap-fit with its slot: two tapered arms snap into grooves hidden in a cap's blind slot, the cap shown lifted off or snapped home on a base plate. World right-handed Z-up, mm; base plate on Z=0, the arms rising along Z either side of the origin, barbs facing out along ±Y."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, cantilever_snap, safe_cut, safe_union, stand_on

ARM_LEN = 22.0       #@ Arm length (mm) range=20..30 step=1
HOOK = 1.0           #@ Barb depth (mm) range=1..1.6 step=0.1
RETURN = "90"        #@ Return face (deg) choices=90,60,45
GAP = 0.3            #@ Print clearance (mm) range=0.2..0.5 step=0.05
STATE = "apart"      #@ Cap choices=apart,snapped
WIDTH = 6.0
THICK = 1.6
SPACING = 8.0        # the two barb faces, back to back
BASE_T = 3.0
ROOF = 3.0           # cap material over the slot top

# The pair: B can shift only GAP sideways (snap.lateral_slop), so each barb keeps HOOK - GAP of catch.
# RETURN 90 is a flat ledge — permanent; 60 / 45 slope the return face so the cap pulls off again
# (snap.pull_ratio = how much harder than pushing on). snap.strain is the arm root's, pushing on.
arms, slot, snap = cantilever_snap(ARM_LEN, width=WIDTH, thickness=THICK, hook=HOOK, gap=GAP,
                                   retention_angle=float(RETURN), pair=SPACING)

base = stand_on(Box(30.0, 30.0, BASE_T), 0)
base = safe_union(base, arms.moved(Pos(0, 0, BASE_T)), label="snap arms")

# Snapped, the cap rests on the plate (seat=0 in the helper's frame); the slot opens in its underside only,
# so nothing of the catch shows outside (the cap is drawn clear). "apart" lifts it clear of the arms.
cap_h = snap.tip_z + GAP + ROOF
cap = stand_on(Box(WIDTH + 2 * GAP + 10.0, SPACING + 2 * (HOOK + GAP) + 10.0, cap_h), BASE_T)
cap = safe_cut(cap, slot.moved(Pos(0, 0, BASE_T)), label="snap slot")
if STATE == "apart":
    cap = Pos(0, 0, snap.tip_z + 6.0) * cap

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("cap", geometry=cap, appearance=Appearance(color="#f2a65a", material="glass_clear")),
])
