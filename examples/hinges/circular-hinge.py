"""Circular living hinge: two panels joined by a thin ring standing over the fold, open only where it meets them, which spreads the fold and springs back flat, printed in PLA standing on an end face. World right-handed Z-up, mm; both panels on Z=0, the fold line along X through the origin, the ring above it."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, circular_hinge, safe_union

LENGTH = 30.0      #@ Hinge length (mm) range=16..60 step=2
FOLD = 90.0        #@ Rated fold (deg) range=30..180 step=15
STRIP = 0.8        #@ Ring wall (mm) range=0.6..1.2 step=0.1
THICKNESS = 5.0
PANEL_W = 20.0

# radius=None: the smallest ring that folds FOLD degrees inside PLA's 2% — hinge.radius / hinge.strain.
# Its opening is FOLD degrees wide: folded undersides-together it closes at FOLD (the stop).
hinge, ring = circular_hinge(LENGTH, thickness=THICKNESS, strip=STRIP, fold=FOLD, material="PLA")

y0 = ring.reach - 2.0
part = hinge
for s in (-1.0, 1.0):
    panel = Pos(0, s * (y0 + PANEL_W / 2.0), THICKNESS / 2.0) * Box(LENGTH, PANEL_W, THICKNESS)
    part = safe_union(part, panel, label="circular hinge panel")

model = Model(bodies=[
    Body("part", geometry=part, appearance=Appearance(color="#7fb3d5", material="plastic")),
])
