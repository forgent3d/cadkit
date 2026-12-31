"""Toothed living hinge: two panels joined by a thin ring standing over the fold, its inside scalloped into round notches so it bends at many thin webs between stiff teeth, printed in PETG standing on an end face. World right-handed Z-up, mm; both panels on Z=0, the fold line along X through the origin, the ring above it."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, safe_union, toothed_hinge

LENGTH = 30.0      #@ Hinge length (mm) range=16..60 step=2
FOLD = 90.0        #@ Rated fold (deg) range=30..180 step=15
NOTCH = 0.6        #@ Notch radius (mm) range=0.4..0.8 step=0.1
STRIP = 1.2        # ring wall at the teeth; the web at a notch is STRIP - NOTCH
THICKNESS = 5.0
PANEL_W = 20.0

# radius=None: the smallest ring whose webs fold FOLD degrees inside PETG's 3% — hinge.radius,
# hinge.notches / hinge.strain. Folded undersides-together its opening closes at FOLD (the stop).
hinge, teeth = toothed_hinge(LENGTH, thickness=THICKNESS, strip=STRIP, notch=NOTCH, fold=FOLD, material="PETG")

y0 = teeth.reach - 2.0
part = hinge
for s in (-1.0, 1.0):
    panel = Pos(0, s * (y0 + PANEL_W / 2.0), THICKNESS / 2.0) * Box(LENGTH, PANEL_W, THICKNESS)
    part = safe_union(part, panel, label="toothed hinge panel")

model = Model(bodies=[
    Body("part", geometry=part, appearance=Appearance(color="#f2a65a", material="plastic")),
])
