"""Thin-flap living hinge: two panels joined by a strap along their undersides, thinned at the fold by a round dip and spanning a round-cornered gap, printed in PP standing on an end face. World right-handed Z-up, mm; both panels on Z=0, the fold line along X through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, flap_hinge, safe_union

LENGTH = 40.0      #@ Hinge length (mm) range=20..80 step=2
THICKNESS = 4.0    #@ Panel thickness (mm) range=3..6 step=0.2
WEB = 0.6          #@ Web at the dip (mm) range=0.4..0.8 step=0.1
PANEL_W = 20.0     # how far each panel reaches past its land

# PP (or TPU): the fold lands on the few mm round the dip — hinge.dip is grown from the reference's
# R1.8 until hinge.strain at 180 deg fits PP. The same call with material="PLA" refuses and points
# at circular / toothed / slatted.
hinge, flap = flap_hinge(LENGTH, thickness=THICKNESS, web=WEB, fold=180, material="PP")

# Each panel overlaps its land by 2 mm and stays outside min_panel_offset.
y0 = flap.reach - 2.0
part = hinge
for s in (-1.0, 1.0):
    panel = Pos(0, s * (y0 + PANEL_W / 2.0), THICKNESS / 2.0) * Box(LENGTH, PANEL_W, THICKNESS)
    part = safe_union(part, panel, label="flap hinge panel")

model = Model(bodies=[
    Body("part", geometry=part, appearance=Appearance(color="#e8e2d0", material="plastic")),
])
