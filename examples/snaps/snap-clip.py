"""Snap clip: a pair of tapered cantilever hooks on a base plate clicked through the windows of a cover plate that they latch in place. World right-handed Z-up, mm; base plate on Z=0, the clips rising along Z either side of the origin, barbs facing out along ±Y."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, safe_cut, safe_union, snap_clip, stand_on

ARM_LEN = 16.0       #@ Arm length (mm) range=16..24 step=1
HOOK = 1.2           #@ Barb depth (mm) range=0.8..1.3 step=0.1
THICK = 1.6          #@ Arm thickness (mm) range=1.2..2 step=0.2
WIDTH = 6.0
SPACING = 8.0        # the two arms' barb faces, back to back
BASE_T = 4.0
CATCH_T = 3.0
POST = 4.0           # corner posts the cover rests on

# Each arm is the Bayer cantilever: tapered to half its thickness at the tip, the hook a 90° ledge,
# a flat land and a 30° lead-in ramp (clip.barb_h tall); clip.strain is its root strain on the way in.
# One plate clip never holds alone: its window must leave room behind the arm for the barb to
# pass, so the cover could slide toward the barb and lift off. pair= puts two arms back to back,
# and each blocks the other's escape (clip.lateral_slop = gap, under clip.engagement).
# For a clip hanging from a lid along the inside of a box wall use catch="wall" instead.
hook, window, clip = snap_clip(ARM_LEN, width=WIDTH, thickness=THICK, hook=HOOK, catch_t=CATCH_T, pair=SPACING)

base = stand_on(Box(30.0, 22.0, BASE_T), 0)
base = safe_union(base, hook.moved(Pos(0, 0, BASE_T)), label="snap clips")

# The cover's top face sits at clip.catch_top_z (= ledge - gap): the barbs have just clicked
# through and latched. It rests on four posts, so it can neither drop down the arms nor rattle.
cover_z0 = BASE_T + clip.catch_top_z - CATCH_T
for x in (-11.0, 11.0):
    for y in (-7.0, 7.0):
        post = Pos(x, y, 0) * stand_on(Box(POST, POST, cover_z0 - BASE_T + 1.0), BASE_T - 1.0)
        base = safe_union(base, post, label="cover post")
cover = stand_on(Box(30.0, 22.0, CATCH_T), cover_z0)
cover = safe_cut(cover, window.moved(Pos(0, 0, BASE_T)), label="catch windows")

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("cover", geometry=cover, appearance=Appearance(color="#f2a65a", material="plastic")),
])
