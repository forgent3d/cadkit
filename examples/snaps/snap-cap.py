"""Snap cap: a round jar with a push-on cap, the annular snap joint — a 45° V bead round the jar under the rim clicks into a matching V groove inside the cap's skirt. World right-handed Z-up, mm; jar base on Z=0, axis on Z, cap shown lifted above the rim in its seated orientation."""
from build123d import Cylinder, Pos
from cadkit import Appearance, Body, Model, safe_cut, safe_union, snap_cap, stand_on

DIAMETER = 40.0   #@ Jar diameter (mm) range=32..90 step=1
HEIGHT = 50.0     #@ Jar height (mm) range=20..120 step=1
BEAD = 0.8        #@ Bead height (mm) range=0.7..0.9 step=0.1
WALL = 2.0
FLOOR = 2.0
LIFT = 10.0       # demo only: how far the cap floats above the rim

jar = stand_on(Cylinder(DIAMETER / 2.0, HEIGHT), 0)
jar = safe_cut(jar, stand_on(Cylinder(DIAMETER / 2.0 - WALL, HEIGHT), FLOOR), label="cavity")

# The cap fits the jar you built: add its bead ring to the jar's outer wall, seat the cap with spec.seat.
# The skirt is as thick as the jar wall and the groove sits near its mouth, as in the reference joint.
bead, cap, spec = snap_cap(DIAMETER, HEIGHT, wall=WALL, bead=BEAD)
jar = safe_union(jar, bead, label="snap bead")
cap_posed = Pos(0, 0, LIFT) * (spec.seat * cap)

model = Model(bodies=[
    Body("jar", geometry=jar, appearance=Appearance(color="#e8e4da", material="plastic")),
    Body("cap", geometry=cap_posed, appearance=Appearance(color="#3d7cc9", material="plastic")),
])
