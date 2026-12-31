"""Dovetail slide: a carriage captured on a dovetail rail that slides along X and cannot lift off. World right-handed Z-up, mm; rail base on Z=0, slide axis along X."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, dovetail_pair, safe_cut, safe_union, stand_on

RAIL_LEN = 120.0     #@ Rail length (mm) range=60..200 step=5
TAIL_W = 12.0        #@ Dovetail width (mm) range=8..24 step=1
TAIL_H = 5.0
BASE_T = 6.0
CAR_LEN = 40.0
CAR_WALL = 6.0

tail, _, _ = dovetail_pair(RAIL_LEN, TAIL_W, TAIL_H)
_, socket, slide = dovetail_pair(CAR_LEN + 2.0, TAIL_W, TAIL_H)   # slide.socket_top_w / .play / .undercut: the numbers

rail = stand_on(Box(RAIL_LEN, TAIL_W * 3, BASE_T), 0)
rail = safe_union(rail, tail.moved(Pos(0, 0, BASE_T)), label="dovetail tail")

# The carriage sits ON the rail's base plane (sliding contact); the socket is `gap` taller than the tail, so the
# tail's top clears the socket ceiling by gap and its flanks by gap at every height (slide.play says how far it lifts).
carriage = stand_on(Box(CAR_LEN, slide.socket_top_w + 2 * CAR_WALL, slide.socket_h + CAR_WALL), BASE_T)
carriage = safe_cut(carriage, socket.moved(Pos(0, 0, BASE_T)), label="dovetail socket")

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
        move=selector.on("carriage").faces().nearest((0, 0, BASE_T)).take(1),
        ref=selector.on("rail").faces().nearest((0, 0, BASE_T)).take(1),
        kind="point",
        # the rail has no end stops: travel keeps the whole carriage on it
        joint=Slider(travel=(-(RAIL_LEN - CAR_LEN) / 2, (RAIL_LEN - CAR_LEN) / 2), axis=(1, 0, 0), drive="sweep"),
    )],
)
# </forgent3d:assembly>
