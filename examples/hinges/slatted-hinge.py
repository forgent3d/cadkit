"""Slatted living hinge: a flat plate whose band of staggered round-ended slots lets the slats twist so it rolls through 180 degrees, printed flat in PLA. World right-handed Z-up, mm; the plate on Z=0, the fold line along X through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, safe_union, slatted_hinge

LENGTH = 40.0      #@ Hinge length (mm) range=24..100 step=2
FOLD = 180.0       #@ Rated fold (deg) range=45..180 step=15
SLAT = 0.8         #@ Slat width (mm) range=0.6..1.6 step=0.1
THICKNESS = 2.0
PANEL_W = 20.0

# rows=None: the fewest slot rows whose slats twist FOLD degrees inside PLA's 2% — hinge.rows / hinge.strain.
hinge, lattice = slatted_hinge(LENGTH, thickness=THICKNESS, slat=SLAT, fold=FOLD, material="PLA")

y0 = lattice.reach - 2.0
part = hinge
for s in (-1.0, 1.0):
    panel = Pos(0, s * (y0 + PANEL_W / 2.0), THICKNESS / 2.0) * Box(LENGTH, PANEL_W, THICKNESS)
    part = safe_union(part, panel, label="slatted hinge panel")

model = Model(bodies=[
    Body("part", geometry=part, appearance=Appearance(color="#a3c585", material="plastic")),
])
