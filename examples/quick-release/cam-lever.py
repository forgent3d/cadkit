"""Cam lever: a GN 927.2-style clamping lever with an eccentric cam head on a threaded stud, clamping a plate to a base block. World right-handed Z-up, mm; the clamped plate's top on Z=0 with the stud's axis on Z, the pivot along X above it, the lever shown closed (clamping) with its handle along +Y; it opens by swinging up about the pivot."""
from build123d import Box, Cylinder, Pos
from cadkit import Appearance, Body, Model, cam_lever, safe_cut, stand_on

SIZE = "63"        #@ Lever length l1 (mm) choices=44,63,82,101
PLATE_T = 8.0      #@ Clamped plate thickness (mm) range=3..20 step=1
BASE_T = 20.0

# The datasheet row for SIZE gives the cam (Ø d3, eccentric by h), the contact plate (Ø d5)
# and the pivot height l3; lever.stroke = how far the plate is let go at 90° open.
lever, stud, plate, pin, spec = cam_lever(int(SIZE), stud_length=PLATE_T + 15.0)

# The clamped plate: a clearance hole for the stud. The base: the stud screws into it (the
# plain hole stands for the tapped thread).
part = stand_on(Box(60, 40, PLATE_T), -PLATE_T).moved(Pos(0, 8, 0))
part = safe_cut(part, stand_on(Cylinder(spec.hole_d / 2.0, PLATE_T + 2.0), -PLATE_T - 1.0), label="stud hole")
base = stand_on(Box(80, 50, BASE_T), -PLATE_T - BASE_T).moved(Pos(0, 8, 0))
base = safe_cut(base, stand_on(Cylinder(spec.thread / 2.0, BASE_T), -PLATE_T - BASE_T + 2.0), label="tapped hole")

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("part", geometry=part, appearance=Appearance(color="#e8e4da", material="plastic")),
    Body("plate", geometry=plate, appearance=Appearance(color="#c9ccd1", material="metal")),
    Body("stud", geometry=stud, appearance=Appearance(color="#c9ccd1", material="metal")),
    Body("lever", geometry=lever, appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("pin", geometry=pin, appearance=Appearance(color="#c9ccd1", material="metal")),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-lever",
        move=selector.on("lever").faces().nearest((0, 0, spec.pivot_z + spec.lever_bore_r)).take(1),
        ref=selector.on("pin").faces().nearest((0, 0, spec.pivot_z + spec.pin_r)).take(1),
        kind="point",
        joint=Hinge(range=(0, spec.open_angle), axis=(1, 0, 0), pos=(0, 0, spec.pivot_z), drive="sweep", speed=60),
    )],
)
# </forgent3d:assembly>
