"""Ball and socket: a posable ball joint whose slotted printed lip snaps over the ball and holds a pose. World right-handed Z-up, mm; base plate on Z=0, joint axis on Z through the origin."""
from build123d import Box, Cylinder, Pos
from cadkit import Appearance, Body, Model, ball_and_socket, safe_add, safe_cut, stand_on

BALL_D = 16.0        #@ Ball diameter (mm) range=8..30 step=1
GAP = 0.25           #@ Socket clearance (mm) range=0.15..0.5 step=0.05
BASE_T = 5.0
WALL = 1.6           # cup material outside the fingers' relief

stud, socket, joint = ball_and_socket(BALL_D, gap=GAP)
ball_z = BASE_T + joint.center_z                    # the ball centre, read off the helper's spec

base = stand_on(Box(BALL_D * 2.5, BALL_D * 2.5, BASE_T), 0)
base = safe_add(base, stud.moved(Pos(0, 0, BASE_T)), label="ball stud")

cup_r = joint.outer_r + WALL                         # fingers + relief + an outer skin
cup_z0 = BASE_T + BALL_D * 0.35 + 1.0              # clear of the base: the cup only touches the ball
cup = stand_on(Cylinder(cup_r, ball_z + cup_r - cup_z0), cup_z0)
cup = safe_cut(cup, socket.moved(Pos(0, 0, BASE_T)), label="ball socket")

model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("cup", geometry=cup, appearance=Appearance(color="#3d7cc9", material="plastic")),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-cup",
        move=selector.on("cup").faces().nearest((0, 0, ball_z)).take(1),
        ref=selector.on("base").faces().nearest((0, 0, ball_z)).take(1),
        kind="point",
        joint=Hinge(range=(-30, 30), axis=(1, 0, 0), pos=(0, 0, ball_z), drive="sweep", speed=30),
    )],
)
# </forgent3d:assembly>
