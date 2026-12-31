"""Dovetail slide joint: a carriage captured on a dovetail rail, sliding along X between a fixed end stop and a sprung barb that clicks into a groove in the tail. World right-handed Z-up, mm; the sliding plane on Z=0 with the rail's base plate under it, slide axis along X, the carriage shown at rest against the -X end stop."""
from cadkit import Appearance, Body, Model, dovetail_slide_joint

RAIL_LEN = 140.0     #@ Rail length (mm) range=90..240 step=5
TAIL_W = 12.0        #@ Dovetail width (mm) range=8..20 step=1
GAP = 0.4            #@ Sliding clearance (mm) range=0.2..0.5 step=0.05
CAR_LEN = 40.0       #@ Carriage length (mm) range=28..60 step=2

# The joint's own numbers: slide.travel (all the rail allows here), slide.play (the lift before the
# flanks touch), slide.engagement (what the barb still catches with the carriage lifted).
rail, carriage, slide = dovetail_slide_joint(RAIL_LEN, TAIL_W, 5.0, carriage_len=CAR_LEN, gap=GAP)

model = Model(bodies=[
    Body("rail", geometry=rail, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("carriage", geometry=carriage, appearance=Appearance(color="#f2a65a", material="plastic")),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Slider, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-carriage",
        # one point on the sliding plane beside the tail, on both the carriage's underside and the rail's base
        move=selector.on("carriage").faces().nearest((slide.rest_x + CAR_LEN / 2, slide.carriage_w / 2 - 1, 0)).take(1),
        ref=selector.on("rail").faces().nearest((slide.rest_x + CAR_LEN / 2, slide.carriage_w / 2 - 1, 0)).take(1),
        kind="point",
        # rest = against the end stop; +travel = the barb at the groove's far end
        joint=Slider(travel=(0, slide.travel), axis=(1, 0, 0), drive="sweep"),
    )],
)
# </forgent3d:assembly>
