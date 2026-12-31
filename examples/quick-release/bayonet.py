"""Bayonet: a twist-lock cap whose three spherical pins drop down a canister's entry shafts, turn along round channels and click over a detent into the locked spot. World right-handed Z-up, mm; canister mouth on Z=0 with its body below, axis on Z, the cap shown at the entry angle with its pins at the foot of the entry shafts (turn it clockwise by the sweep to lock it; it lifts straight off as shown)."""
from build123d import Cylinder
from cadkit import Appearance, Body, Model, bayonet, safe_chamfer, safe_cut, safe_union, stand_on

DIAMETER = 30.0   #@ Interface diameter (mm) range=16..60 step=1
PINS = 3          #@ Pins range=2..4 step=1
PIN_R = 1.5       #@ Pin radius (mm) range=0.5..3 step=0.25
SWEEP = 30.0      #@ Turn to lock (deg) range=20..60 step=5
HEIGHT = 10.0     #@ Coupling height (mm) range=6..20 step=1
WALL = 2.4
CANISTER_H = 30.0
CAP_T = 6.0       # cap plate thickness above the shoulder

# The plug tube goes on the cap's underside; the cutter makes the canister's mouth. The helper builds
# the pair LOCKED; the cap is shown turned back to the entry angle (spec.entry). Locking turns it
# clockwise seen from above; the last 2 * spec.notch_angle degrees push each pin over its detent
# post (the click — interference by design), so the demo joint stops short of them.
plug, socket_cut, spec = bayonet(DIAMETER, pins=PINS, pin_r=PIN_R, sweep=SWEEP, height=HEIGHT)

# CANISTER: a cup solid out past the channels, its bore running on down to the floor.
od = max(spec.socket_od_min, 2.0 * (spec.channel_outer_r + WALL))
can = stand_on(Cylinder(od / 2.0, CANISTER_H), -CANISTER_H)
can = safe_cut(can, socket_cut, label="bayonet socket")
can = safe_cut(can, stand_on(Cylinder(spec.bore_r, CANISTER_H - WALL + spec.bore_z), -CANISTER_H + WALL),
               label="cavity")

# CAP: a plate on the shoulder plane with the plug tube under it.
cap = stand_on(Cylinder(od / 2.0 + 1.0, CAP_T), spec.shoulder_z)
cap = safe_chamfer(cap, cap.edges().group_by()[-1], 1.2)
cap = safe_union(cap, plug, label="bayonet plug")

model = Model(bodies=[
    Body("canister", geometry=can, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("cap", geometry=spec.entry * cap, appearance=Appearance(color="#3d7cc9", material="plastic")),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Hinge, mate, selector

assembly = Assembly(
    model=model,
    connections=[mate(
        id="conn-cap",
        move=selector.on("cap").faces().nearest((spec.bore_r + 1.0, 0, spec.shoulder_z)).take(1),
        ref=selector.on("canister").faces().nearest((spec.bore_r + 1.0, 0, 0)).take(1),
        kind="point",
        joint=Hinge(range=(0, round(spec.sweep - 2.0 * spec.notch_angle, 1)), axis=(0, 0, -1), pos=(0, 0, 0), drive="sweep", speed=30),
    )],
)
# </forgent3d:assembly>
