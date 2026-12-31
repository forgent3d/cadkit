"""Lip-lid box: an open box whose rim steps down to an inner lip, and a flush lid that drops over it. World right-handed Z-up, mm; box base on Z=0, centered in XY, finger notch on the -X side, lid shown lifted above the lip in its seated orientation."""
from build123d import Pos
from cadkit import Appearance, Body, Model, lip_lid_box

LENGTH = 60.0    #@ Box length (mm) range=40..120 step=5
WIDTH = 40.0     #@ Box width (mm) range=30..90 step=5
HEIGHT = 25.0    #@ Box height (mm) range=15..60 step=1
LIP_H = 1.5      #@ Lip height (mm) range=0.8..4 step=0.1
WALL = 3.0
LID_T = 2.4
LIFT = 10.0         # demo only: how far the lid floats above the lip

box, lid, spec = lip_lid_box(LENGTH, WIDTH, HEIGHT, wall=WALL, lid_thickness=LID_T, lip_height=LIP_H)

# Seated = spec.seat (flip the lid so its skirt edge lands on the step); the demo lifts it LIFT mm so the fit reads.
lid_posed = Pos(0, 0, LIFT) * (spec.seat * lid)

model = Model(bodies=[
    Body("box", geometry=box, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("lid", geometry=lid_posed, appearance=Appearance(color="#f2a65a", material="plastic")),
])
