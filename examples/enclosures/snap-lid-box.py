"""Snap-lid box: an open box and a lid whose inner skirt clicks into a groove below the rim. World right-handed Z-up, mm; box base on Z=0, centered in XY, lid shown lifted above the rim in its seated orientation."""
from build123d import Cylinder, Pos
from cadkit import Appearance, Body, Model, safe_cut, snap_lid_box

LENGTH = 60.0    #@ Box length (mm) range=40..120 step=5
WIDTH = 40.0     #@ Box width (mm) range=30..90 step=5
HEIGHT = 25.0    #@ Box height (mm) range=15..60 step=1
WALL = 2.4
LID_T = 2.4
PORT_D = 8.0
LIFT = 10.0      # demo only: how far the lid floats above the rim

box, lid, spec = snap_lid_box(LENGTH, WIDTH, HEIGHT, wall=WALL, lid_thickness=LID_T)   # spec.seat / .skirt_reach / .groove_z

# Feature cuts go in afterwards, in the part's own frame: a round port through the +X wall.
port = Pos(LENGTH / 2.0, 0, HEIGHT / 2.0) * Cylinder(PORT_D / 2.0, WALL * 3.0, rotation=(0, 90, 0))
box = safe_cut(box, port, label="cable port")

# Seated = spec.seat (flip the lid, plate on the rim); the demo lifts it LIFT mm so the fit reads.
lid_posed = Pos(0, 0, LIFT) * (spec.seat * lid)

model = Model(bodies=[
    Body("box", geometry=box, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("lid", geometry=lid_posed, appearance=Appearance(color="#3d7cc9", material="plastic")),
])
