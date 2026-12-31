"""Pin hinge: two panels with alternating knuckles joined by a separate pin pushed through after printing, its split tail snapped out past the far knuckle. World right-handed Z-up, mm; both panels on Z=0, hinge axis along X through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, Q, pin_hinge, safe_union, selector

HINGE_LEN = 40.0     #@ Hinge length (mm) range=24..90 step=2
KNUCKLES = 4         #@ Knuckles range=2..7 step=1
PIN_D = 3.0          #@ Pin diameter (mm) range=1.75..4 step=0.25
LEAF_T = 3.0
LEAF_W = 10.0
PANEL_W = 16.0

leaf_a, leaf_b, pin, hinge = pin_hinge(HINGE_LEN, leaf_w=LEAF_W, leaf_t=LEAF_T, pin_d=PIN_D, knuckles=KNUCKLES)

panel_a = Pos(0, -(LEAF_W - 2.0 + PANEL_W / 2.0), LEAF_T / 2.0) * Box(HINGE_LEN, PANEL_W, LEAF_T)
panel_b = Pos(0, +(LEAF_W - 2.0 + PANEL_W / 2.0), LEAF_T / 2.0) * Box(HINGE_LEN, PANEL_W, LEAF_T)
panel_a = safe_union(panel_a, leaf_a, label="hinge leaf A")
panel_b = safe_union(panel_b, leaf_b, label="hinge leaf B")

model = Model(bodies=[
    Body("panel_a", geometry=panel_a, appearance=Appearance(color="#9aa3ad", material="plastic"), features={
    "bore": selector.faces().where(Q.surface("cylinder")).where(Q.radius(hinge.bore_r)).all(),
}),
    Body("panel_b", geometry=panel_b, appearance=Appearance(color="#3d7cc9", material="plastic"), features={
    "bore": selector.faces().where(Q.surface("cylinder")).where(Q.radius(hinge.bore_r)).all(),
}),
    # Pushed home: the head against the -X knuckle, the split tail sprung out past the +X one.
    Body("pin", geometry=pin, appearance=Appearance(color="#d9a441", material="metal")),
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
        ref=selector.on("panel_a").feature("bore").nearest((0, 0, hinge.axis_z)).take(1),
        kind="cylindrical",
        joint=Hinge(range=(0, 175), axis=(1, 0, 0), drive="sweep", speed=60),
    )],
)
# </forgent3d:assembly>
