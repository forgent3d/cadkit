"""Button clasp: a block pushed down into a box's pocket until the round button on its slot-freed bottom beam pops into a dimple in the pocket wall. World right-handed Z-up, mm; the box's pocket floor on Z=0 with the pocket centred on the origin, the block seated in it on Z=0 with its clasp face toward -Y; a second block beside it, +X, stands as it prints (on Z=0, clasp face toward -Y)."""
from build123d import Axis, Box, Pos
from cadkit import Appearance, Body, Model, button_clasp, safe_cut, safe_fillet, safe_union

WIDTH = 30.0      #@ Block length along the beam (mm) range=24..40 step=1
BUMP = 1.6        #@ Button height (mm) range=1.2..2 step=0.1
RELEASE = 45.0    #@ Button flank angle (deg) range=30..45 step=5
DEPTH = 16.0      # block depth (Y)
HEIGHT = 16.0     # block height
FLOOR = 3.0

# The block prints standing as shown: the beam along its bottom edge bends in the bed plane,
# along its layers (2% strain budget), and the 45° chamfer over it prints without support.
# snap.strain / snap.insert_force / snap.pull_force say how the click feels.
relief, buttons, pocket, snap = button_clasp((WIDTH, DEPTH), bump=BUMP, release=RELEASE)


def block():
    b = Pos(0, 0, HEIGHT / 2.0) * Box(WIDTH, DEPTH, HEIGHT)
    b = safe_fillet(b, b.edges().filter_by(Axis.Z).filter_by_position(Axis.Y, 0, DEPTH), 1.5)
    b = safe_cut(b, relief, label="beam slot")
    return safe_union(b, buttons, label="button")


# BOX (B): the pocket (A + gap, lead-in chamfer at the mouth, the dimple in its -Y wall).
side = snap.wall_room + 2.0
bx, by = WIDTH + 2.0 * snap.gap + 2.0 * side, DEPTH + 2.0 * snap.gap + 2.0 * side
box = Pos(0, 0, (snap.depth - FLOOR) / 2.0) * Box(bx, by, snap.depth + FLOOR)
box = safe_fillet(box, box.edges().filter_by(Axis.Z), 3.0)
box = safe_cut(box, pocket, label="pocket")

# Beside it, the same block as it goes on the printer: the slot, the beam and its button.
printed = Pos(bx / 2.0 + 6.0 + WIDTH / 2.0, 0, 0) * block()

model = Model(bodies=[
    Body("box", geometry=box, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("block", geometry=block(), appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("block (as printed)", geometry=printed, appearance=Appearance(color="#f2a65a", material="plastic")),
])
