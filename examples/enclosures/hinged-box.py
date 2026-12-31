"""Hinged box: a base and a lid tray joined by a print-in-place barrel hinge, printed open side by side and snapped shut by a front clip. World right-handed Z-up, mm; base centred in XY with its floor on Z=0 and its hinge along the +Y back edge, lid printed open beside it in +Y and closed by a half turn about the hinge axis."""
from cadkit import Appearance, Body, Model, Q, hinged_box, selector

LENGTH = 90.0    #@ Box length (mm) range=50..160 step=5
WIDTH = 60.0     #@ Box width (mm) range=40..120 step=5
HEIGHT = 30.0    #@ Base height (mm) range=20..80 step=1
LID_H = 14.0     #@ Lid height (mm) range=10..30 step=1

base, lid, parts, spec = hinged_box(LENGTH, WIDTH, HEIGHT, lid_height=LID_H, hinge="print-in-place", latch="clip")

# The captured pin rides on the base's leaf; the lid's knuckles turn round it.
model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic"), features={
        "pin": selector.faces().where(Q.surface("cylinder")).where(Q.radius(spec.hinge.pin_r)).all(),
    }),
    Body("lid", geometry=lid, appearance=Appearance(color="#3d7cc9", material="plastic"), features={
        "bore": selector.faces().where(Q.surface("cylinder")).where(Q.radius(spec.hinge.bore_r)).all(),
    }),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-lid",
        move=selector.on("lid").feature("bore").nearest((0, spec.axis_y, spec.axis_z)).take(1),
        ref=selector.on("base").feature("pin").nearest((0, spec.axis_y, spec.axis_z)).take(1),
        kind="cylindrical",
        joint=Hinge(range=spec.open_range, axis=(1, 0, 0), drive="sweep", speed=60),
    )],
)
# </forgent3d:assembly>
