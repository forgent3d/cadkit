"""Print-in-place hinge: two panels joined by interleaved knuckles around a captured pin, printed flat as one piece. World right-handed Z-up, mm; both panels on Z=0, hinge axis along X through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, Q, pip_hinge, safe_union, selector

HINGE_LEN = 40.0     #@ Hinge length (mm) range=24..90 step=2
KNUCKLES = 3         #@ Knuckles (odd) range=3..7 step=2
GAP = 0.3            #@ Print gap (mm) range=0.2..0.4 step=0.05
LEAF_T = 3.0
LEAF_W = 10.0
PANEL_W = 16.0       # how far each panel reaches beyond the leaf

leaf_a, leaf_b, hinge = pip_hinge(HINGE_LEN, leaf_w=LEAF_W, leaf_t=LEAF_T, gap=GAP, knuckles=KNUCKLES)   # hinge.axis_z / .pin_r / .bore_r

# Each panel overlaps its leaf by 2 mm and stays clear of the axis; the leaf is what crosses the seam.
panel_a = Pos(0, -(LEAF_W - 2.0 + PANEL_W / 2.0), LEAF_T / 2.0) * Box(HINGE_LEN, PANEL_W, LEAF_T)
panel_b = Pos(0, +(LEAF_W - 2.0 + PANEL_W / 2.0), LEAF_T / 2.0) * Box(HINGE_LEN, PANEL_W, LEAF_T)
panel_a = safe_union(panel_a, leaf_a, label="hinge leaf A")
panel_b = safe_union(panel_b, leaf_b, label="hinge leaf B")

model = Model(bodies=[
    Body("panel_a", geometry=panel_a, appearance=Appearance(color="#9aa3ad", material="plastic"), features={
    "pin": selector.faces().where(Q.surface("cylinder")).where(Q.radius(hinge.pin_r)).all(),   # A carries the captured pin
}),
    Body("panel_b", geometry=panel_b, appearance=Appearance(color="#3d7cc9", material="plastic"), features={
    "bore": selector.faces().where(Q.surface("cylinder")).where(Q.radius(hinge.bore_r)).all(),
}),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-panel_b",
        move=selector.on("panel_b").feature("bore").nearest((0, 0, hinge.axis_z)).take(1),
        ref=selector.on("panel_a").feature("pin").nearest((0, 0, hinge.axis_z)).take(1),
        kind="cylindrical",
        joint=Hinge(range=(0, 175), axis=(1, 0, 0), drive="sweep", speed=60),
    )],
)
# </forgent3d:assembly>
