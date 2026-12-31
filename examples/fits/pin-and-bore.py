"""Pin and bore: a lever turning on a through pin, its base located on a foot plate by two pegs in blind sockets. World right-handed Z-up, mm; foot plate on Z=0, pivot axis on Z through the origin, pegs on the Y axis."""
from build123d import Box, Cylinder, Pos
from cadkit import Appearance, Body, Model, pin_and_bore, safe_cut, safe_union, stand_on

FITS = {"snug": "snug", "running": "running", "loose": "loose"}   # press fits are for parts that never turn
FIT = "running"      #@ Pivot fit
PIN_D = 8.0          #@ Pin diameter (mm) range=4..16 step=0.5
PEG_D = 6.0          #@ Peg diameter (mm) range=3..10 step=0.5
PEG_H = 4.0          #@ Peg height (mm) range=2..5 step=0.5
FOOT_T = 6.0
BASE_T = 6.0
ARM_T = 8.0
ARM_LIFT = 2.0       # a thrust collar under the arm: it turns on the collar, not dragging on the base
PEG_Y = PIN_D * 0.9 + PEG_D                  # clear of the thrust collar by half a peg
BASE_W = max(PIN_D * 5, 2 * (PEG_Y + PEG_D))

# Pivot: a running pin in a through bore (the bore overshoots 2 mm each end, cut clean through the arm).
pin, bore, pivot = pin_and_bore(PIN_D, BASE_T + ARM_LIFT + ARM_T + 4.0, fit=FITS[FIT], lead_in=0.8)
# Locating: snug pegs in blind sockets (0.25 mm past the seam and past the peg tip).
peg, socket, locate = pin_and_bore(PEG_D, PEG_H, fit="snug", through=None, lead_in=0.6)

foot = stand_on(Box(BASE_W, BASE_W, FOOT_T), 0)
base_z = FOOT_T
base = stand_on(Box(BASE_W, BASE_W, BASE_T), base_z)
for y in (-PEG_Y, PEG_Y):
    foot = safe_union(foot, stand_on(peg, base_z).moved(Pos(0, y, 0)), label="locating peg")  #@ Locating pegs x2
    base = safe_cut(base, stand_on(socket, base_z - 0.25).moved(Pos(0, y, 0)), label="peg socket")  #@ Blind sockets x2

base = safe_union(base, stand_on(pin, base_z), label="pivot pin")
# A pin carries nothing along its own axis: the arm rests on this collar, and lifts straight off
# the pin (a drop-on pivot) — to hold it down, end the pin in a snap_pin head or a cap.
collar = stand_on(Cylinder(PIN_D * 0.9, ARM_LIFT + 1.0), base_z + BASE_T - 1.0)
base = safe_union(base, collar, label="thrust collar")

arm_z = base_z + BASE_T + ARM_LIFT
arm = stand_on(Box(PIN_D * 8, PIN_D * 2.2, ARM_T), arm_z).moved(Pos(PIN_D * 2.5, 0, 0))
arm = safe_cut(arm, stand_on(bore, arm_z - 2.0), label="pivot bore")

model = Model(bodies=[
    Body("foot", geometry=foot, appearance=Appearance(color="#5aa36b", material="plastic")),
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("arm", geometry=arm, appearance=Appearance(color="#f2a65a", material="plastic")),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-arm",
        move=selector.on("arm").faces().nearest((0, 0, arm_z)).take(1),
        ref=selector.on("base").faces().nearest((0, 0, arm_z)).take(1),
        kind="point",
        joint=Hinge(range=(0, 360), axis=(0, 0, 1), pos=(0, 0, arm_z), drive="spin", speed=45),
    )],
)
# </forgent3d:assembly>
