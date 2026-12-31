"""Twin leaf snap: a block pressed straight down into a box's pocket, clicked in by two short outward-bowed leaf springs along the bottom of one long face while its plain face bears on the opposite wall. World right-handed Z-up, mm; the box's top face on Z=0, the block centred on the origin with its long side along X and its leaves on the +Y face, pushed in along -Z and seated; a second copy beside it, +Y, stands on Z=0 as printed, turned so its leaves face -Y."""
from build123d import Axis, Box, Pos, Rot
from cadkit import Appearance, Body, Model, safe_cut, safe_fillet, twin_leaf_snap

LENGTH = 40.0     #@ Block length (mm) range=36..50 step=1
WIDTH = 16.0      #@ Block width (mm) range=12..24 step=1
BUMP = 1.4        #@ Leaf bulge (mm) range=1.2..1.6 step=0.1
LEAF = 1.0        #@ Leaf thickness (mm) range=0.8..1.2 step=0.1
HEIGHT = 14.0
FLOOR = 2.0       # box material under the pocket

# Both parts print as shown (block on its bottom, box mouth-up): every leaf bends along its layers.
# Seated, the leaves have pushed the block onto the plain -Y wall; all the side clearance is on +Y.
# Each leaf is a circular arc bowing outward; its belly is the catch. snap.strain is the root strain
# at the most it can bend (the block's end stubs meet the wall); snap.clearance is the air left behind it then.
insert, pocket, snap = twin_leaf_snap(LENGTH, WIDTH, HEIGHT, bump=BUMP, leaf=LEAF)

y0, y1 = snap.pocket_y
x1 = LENGTH / 2.0 + snap.gap + snap.wall_room
ya, yb = y0 - snap.wall_room, y1 + snap.wall_room
bz = snap.depth + FLOOR
box = Pos(0, (ya + yb) / 2.0, -bz / 2.0) * Box(2.0 * x1, yb - ya, bz)
box = safe_fillet(box, box.edges().filter_by(Axis.Z), 2.0)
box = safe_cut(box, pocket, label="pocket")

# Beside it, the block as it goes on the printer (snap.print_pose: bottom on the bed), turned
# half round so its leaf face looks back at the box: the two bowed leaves, free over their whole
# length with open recess behind and between them, and the 45° chamfer over them in view.
printed = Pos(0, yb + WIDTH / 2.0 + 8.0, 0) * Rot(Z=180) * (snap.print_pose * insert)

model = Model(bodies=[
    Body("box", geometry=box, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("block", geometry=insert, appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("block (as printed)", geometry=printed, appearance=Appearance(color="#f2a65a", material="plastic")),
])
