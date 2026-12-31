"""Magnet pocket: a base with two pockets for disc magnets, one open and one seated under a mating block. World right-handed Z-up, mm; base on Z=0, pockets on the X axis."""
from build123d import Axis, Box, Cylinder, Pos
from cadkit import Appearance, Body, Model, magnet_pocket, safe_cut, stand_on

MAG_D = 6.0        #@ Magnet diameter (mm) range=3..15 step=0.5
MAG_T = 3.0        #@ Magnet thickness (mm) range=1..6 step=0.5
CLEAR = 0.2        #@ Diametral clearance (mm) range=0..0.6 step=0.05
CELL = 24.0         # one pocket per cell; the base is two cells long
BLOCK_T = 8.0
SEAM = 0.6          # daylight between base and mating block so the seam reads
POCKET_X = CELL / 2.0

pocket, _ = magnet_pocket(MAG_D, MAG_T, clearance=CLEAR)

base = stand_on(Box(2 * CELL, CELL, BLOCK_T), 0)
for x in (-POCKET_X, POCKET_X):
    base = safe_cut(base, Pos(x, 0, BLOCK_T) * pocket, label="magnet pocket")   #@ Magnet pockets x2

upper_z = BLOCK_T + SEAM
upper = stand_on(Box(CELL, CELL, BLOCK_T), upper_z).moved(Pos(POCKET_X, 0, 0))
upper = safe_cut(upper, Pos(POCKET_X, 0, upper_z) * pocket.rotate(Axis.X, 180), label="magnet pocket")   # pocket in the DOWNWARD face

magnet = Pos(POCKET_X, 0, BLOCK_T - 0.2 - MAG_T / 2.0) * Cylinder(MAG_D / 2.0, MAG_T)      # seated on the right pocket's floor

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("block", geometry=upper, appearance=Appearance(color="#3d7cc9", material="plastic")),
    Body("magnet", geometry=magnet, appearance=Appearance(color="#5c6670", material="brushed_steel")),
])
