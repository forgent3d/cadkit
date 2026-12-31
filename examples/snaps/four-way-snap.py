"""Four-way snap: a hollow square tenon pushed into a block's socket, a button on each of its four triangular tongues clicked into a dimple. World right-handed Z-up, mm; the block's top face on Z=0 with the socket centred on the origin, the tenon pushed in along -Z and seated; a second copy beside it, +X, stands in its print pose on Z=0."""
from build123d import Axis, Box, Pos, Rot
from cadkit import Appearance, Body, Model, four_way_snap, safe_cut, safe_fillet

SOCKET = 28.0        #@ Socket size (mm) range=24..40 step=1
BUMP = 0.9           #@ Button height (mm) range=0.8..1.0 step=0.1
THICK = 1.6          #@ Wall thickness (mm) range=1.2..2 step=0.2

# Prints lying on its side (snap.print_pose * plug): every tongue then bends along its layers.
# The helper refuses a tongue whose click would strain it past 2% (snap.strain says how close).
plug, socket, snap = four_way_snap(SOCKET, thickness=THICK, bump=BUMP)

side = SOCKET + 2.0 * (snap.wall_room + 2.0)
block = Pos(0, 0, -(snap.depth + 3.0) / 2.0) * Box(side, side, snap.depth + 3.0)
block = safe_fillet(block, block.edges().filter_by(Axis.Z), 3.0)
block = safe_cut(block, socket, label="socket")

# Beside it, the same tenon as it goes on the printer: snap.print_pose lays the insertion axis
# flat and stands the tube on one chamfered corner (z=0), so the four walls lean 45° in a diamond
# and every tongue's lower edge rises from its V notch — nothing starts in mid-air. Turned to
# face the viewer with its tongues and set to the block's right.
printed = Rot(Z=180) * (snap.print_pose * plug)
bb = printed.bounding_box()
printed = Pos(side / 2.0 + 8.0 - bb.min.X, -(bb.min.Y + bb.max.Y) / 2.0, 0) * printed

model = Model(bodies=[
    Body("block", geometry=block, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("tenon", geometry=plug, appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("tenon (as printed)", geometry=printed, appearance=Appearance(color="#f2a65a", material="plastic")),
])
