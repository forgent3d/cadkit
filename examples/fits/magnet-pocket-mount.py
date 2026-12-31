"""Magnet pocket mount: a plate holds two neodymium disc magnets without glue, pressed into crush-rib blind pockets with an eject hole under each, or slid into side slots under a thin skin past a pinch. World right-handed Z-up, mm; plate on Z=0, the seats on the X axis, side slots opening on the -Y face."""
from build123d import Box, Cylinder, Pos, Rot
from cadkit import Appearance, Body, Model, magnet_mount, safe_cut, stand_on

MAGNET = "6x3"        #@ Magnet size (mm) choices=6x2,6x3,8x3,10x2
STYLE = "blind"       #@ Seat choices=blind,side
STATE = "installed"   #@ Magnets choices=installed,ready
PLATE_T = 6.0
PLATE_W = 24.0        # along Y: the side slots run from the -Y face, the eject holes to the +Y face
SEAT_X = 14.0         # seat centres at x = +-SEAT_X

plate = stand_on(Box(2 * SEAT_X + 20.0, PLATE_W, PLATE_T), 0)
if STYLE == "blind":
    # Pressed in, the crush ribs hold the magnet; a pin through the hole underneath pushes it out again.
    seat, mag = magnet_mount(MAGNET, style="blind", back=PLATE_T, installed=STATE == "installed")
    place = Pos(0, 0, PLATE_T)
    seated_z = PLATE_T - mag.depth + mag.magnet_t / 2.0
    ready = Pos(0, 0, PLATE_T + 2.0 + mag.magnet_t / 2.0)
else:
    # Slid in from the -Y face, clicked past the pinch; the magnet pulls through mag.skin of plastic.
    seat, mag = magnet_mount(MAGNET, style="side", slot_len=PLATE_W / 2.0, back=PLATE_W / 2.0)
    place = Pos(0, 0, PLATE_T) * Rot(Z=-90)            # the helper's +X (slot) onto -Y
    seated_z = PLATE_T + mag.floor_z + mag.magnet_t / 2.0
    ready = Pos(0, -PLATE_W / 2.0 - mag.magnet_d / 2.0 - 2.0, seated_z)

magnets = None
for x in (-SEAT_X, SEAT_X):
    plate = safe_cut(plate, Pos(x, 0, 0) * place * seat, label="magnet seat")   #@ Magnet seats x2
    pose = Pos(x, 0, seated_z) if STATE == "installed" else Pos(x, 0, 0) * ready
    one = pose * Cylinder(mag.magnet_d / 2.0, mag.magnet_t)
    magnets = one if magnets is None else magnets + one

model = Model(bodies=[
    Body("plate", geometry=plate, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("magnets", geometry=magnets, appearance=Appearance(color="#5c6670", material="polished_metal"), purchased=mag.part),
])
