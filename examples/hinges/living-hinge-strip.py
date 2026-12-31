"""Grooved living hinge strip: two panels printed in one piece with the strip that joins them, its web thinned by parallel bend grooves whose count is sized so the fold fits the chosen material's strain budget. World right-handed Z-up, mm; both panels on Z=0, the fold line along X through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, grooved_hinge, safe_union

MATERIAL = "PETG"   #@ Material choices=PLA,PETG,PP
FOLD = 180.0        #@ Fold angle (deg) range=45..180 step=15
WEB = 0.5           #@ Web thickness (mm) range=0.3..0.8 step=0.05
LENGTH = 40.0       #@ Hinge length (mm) range=20..80 step=2
THICKNESS = 3.0
PANEL_W = 24.0      # how far each panel reaches past its land

# hinge.grooves comes from the strain budget: PP folds 180 deg on a couple of grooves, PETG needs a dozen
# or more, PLA more again (hinge.strain <= hinge.max_strain). Fold it undersides together.
hinge, strip = grooved_hinge(LENGTH, thickness=THICKNESS, web=WEB, fold=FOLD, material=MATERIAL)

# Each panel overlaps its land by 2 mm and stays outside min_panel_offset.
y0 = strip.reach - 2.0
part = hinge
for s in (-1.0, 1.0):
    panel = Pos(0, s * (y0 + PANEL_W / 2.0), THICKNESS / 2.0) * Box(LENGTH, PANEL_W, THICKNESS)
    part = safe_union(part, panel, label="hinge panel")

model = Model(bodies=[
    Body("part", geometry=part, appearance=Appearance(color="#e8e2d0", material="plastic")),
])
