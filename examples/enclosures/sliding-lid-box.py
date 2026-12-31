"""Sliding-lid box: a box with dovetail rails along its rims and a lid that slides in from one end and clicks home. World right-handed Z-up, mm; box base on Z=0, centered in XY, lid seated closed and free to slide open along +X."""
from cadkit import Appearance, Body, Model, Q, selector, sliding_lid_box

LENGTH = 60.0    #@ Box length (mm) range=40..120 step=5
WIDTH = 40.0     #@ Box width (mm) range=30..80 step=5
HEIGHT = 25.0    #@ Box height (mm) range=14..60 step=1

box, lid, spec = sliding_lid_box(LENGTH, WIDTH, HEIGHT)

# The detent is the joint's anchor: each lid peg's base ring sits on its dimple's mouth ring.
box_body = Body("box", geometry=box, appearance=Appearance(color="#9aa3ad", material="plastic"), features={
    "dimple": selector.edges().where(Q.curve("circle")).where(Q.radius(spec.dimple_r))
              .where(Q.center("z", spec.rim_z)).all(),
})
lid_body = Body("lid", geometry=spec.seat * lid, appearance=Appearance(color="#f2a65a", material="plastic"), features={
    "peg": selector.edges().where(Q.curve("circle")).where(Q.radius(spec.peg_r))
           .where(Q.center("z", spec.rim_z)).all(),
})
model = Model(bodies=[box_body, lid_body])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Slider, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-lid",
        move=selector.on("lid").feature("peg").nearest((spec.detent_x, spec.detent_y, spec.rim_z)).take(1),
        ref=selector.on("box").feature("dimple").nearest((spec.detent_x, spec.detent_y, spec.rim_z)).take(1),
        kind="circular",
        joint=Slider(travel=(0, spec.travel), axis=(1, 0, 0), drive="sweep"),
    )],
)
# </forgent3d:assembly>
