"""Screw holes, four kinds side by side in one plate: clearance, countersunk, counterbore and self-tap pilot, all head-side up. World right-handed Z-up, mm; plate on Z=0, holes along the X axis."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, safe_cut, screw_hole, stand_on

SCREW = "M4"          #@ Screw size choices=M2,M2.5,M3,M4,M5,M6
PLATE_T = 8.0         #@ Plate thickness (mm) range=8..15 step=0.5
PITCH = 16.0          #@ Hole pitch (mm) range=14..24 step=1
PLATE_D = 24.0
KINDS = ("clearance", "countersunk", "counterbore", "self-tap")

plate = stand_on(Box(PITCH * 4.0, PLATE_D, PLATE_T), 0)
for i in range(4):
    kind = KINDS[i]
    x = (i - 1.5) * PITCH
    plate = safe_cut(plate, screw_hole(SCREW, PLATE_T, kind=kind).moved(Pos(x, 0, PLATE_T)), label=kind)  #@ Screw holes x4

model = Model(bodies=[
    Body("plate", geometry=plate, appearance=Appearance(color="#9aa3ad", material="plastic")),
])
