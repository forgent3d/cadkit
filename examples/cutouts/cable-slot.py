"""Cable passages: a plate with a keyhole, a grommet hole, an open charging slot and a zip-tie anchor cut by cable_slot and zip_tie_slots, and a dock block whose press-in cable_channel runs down its 45° back, round the heel and out along the underside. World right-handed Z-up, mm; both on Z=0, keyhole opens at the plate's +Y edge, the slot at its -Y edge; the dock stands at +X, its sloped back facing +Y."""
from build123d import Box, Plane, Polygon, Pos, extrude
from cadkit import Appearance, Body, Model, cable_channel, cable_slot, safe_cut, stand_on, zip_tie_slots

WALL = 3.0          #@ Plate thickness (mm) range=1.5..5 step=0.5
CABLE_D = 6.0       #@ Keyhole cable diameter (mm) range=3..10 step=0.5
SLOT_W = 12.0       #@ Charging slot width (mm) range=6..20 step=1
CORD_D = 3.0        #@ Dock cable diameter (mm) range=2..5 step=0.5
PLATE_W = 90.0
PLATE_H = 60.0
EDGE_IN = 9.0       # hole centre inset from the edge the cable enters through

plate = stand_on(Box(PLATE_W, PLATE_H, WALL), 0)

# keyhole opening at the +Y edge: origin EDGE_IN in from y=+PLATE_H/2, neck toward +Y
keyhole = cable_slot(CABLE_D, WALL, kind="keyhole", depth=EDGE_IN)
plate = safe_cut(plate, Plane(origin=(-25, PLATE_H / 2 - EDGE_IN, 0), x_dir=(1, 0, 0), z_dir=(0, 0, 1)) * keyhole, label="keyhole")

# charging slot opening at the -Y edge: x_dir flipped so local +Y points at -Y
slot = cable_slot(SLOT_W, WALL, kind="slot", depth=EDGE_IN)
plate = safe_cut(plate, Plane(origin=(-25, -PLATE_H / 2 + EDGE_IN, 0), x_dir=(-1, 0, 0), z_dir=(0, 0, 1)) * slot, label="charging slot")

# grommet hole for the same cable, in the middle of the plate
plate = safe_cut(plate, Plane(origin=(10, 14, 0), x_dir=(1, 0, 0), z_dir=(0, 0, 1)) * cable_slot(CABLE_D, WALL, kind="grommet"), label="grommet hole")

# zip-tie anchor: two slots, tie runs along Y
plate = safe_cut(plate, Plane(origin=(28, -10, 0), x_dir=(1, 0, 0), z_dir=(0, 0, 1)) * zip_tie_slots(WALL), label="zip-tie anchor")

# dock block, side view in YZ: front at DOCK_FRONT, vertical heel at DOCK_BACK, 45° back from the heel up to the top
DOCK_X = 75.0
DOCK_W = 30.0
DOCK_FRONT = -30.0
DOCK_BACK = 30.0
HEEL_H = 25.0
DOCK_H = 60.0
SLOPE = DOCK_BACK + HEEL_H      # the back is the plane y + z = SLOPE
dock = Pos(DOCK_X - DOCK_W / 2, 0, 0) * extrude(
    Plane.YZ * Polygon((DOCK_FRONT, 0), (DOCK_BACK, 0), (DOCK_BACK, HEEL_H), (SLOPE - DOCK_H, DOCK_H), (DOCK_FRONT, DOCK_H), align=None),
    amount=DOCK_W)

# the cable's centre runs CORD_IN under each face in turn: back, heel, underside
CORD_IN = 0.8 * CORD_D + 1.0
back = SLOPE - CORD_IN * 2 ** 0.5
heel = DOCK_BACK - CORD_IN
channel = cable_channel(
    [(DOCK_X, back - DOCK_H, DOCK_H), (DOCK_X, heel, back - heel), (DOCK_X, heel, CORD_IN), (DOCK_X, DOCK_FRONT, CORD_IN)],
    CORD_D, out=(0, 1, 1), depth=CORD_IN, bend=2 * CORD_D + 1, collar=(CORD_D + 2.5, 10))
dock = safe_cut(dock, channel, label="cable channel")

model = Model(bodies=[
    Body("plate", geometry=plate, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("dock", geometry=dock, appearance=Appearance(color="#c9ced4", material="plastic")),
])
