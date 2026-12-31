"""Gear pair: a pinion driving a wheel on two posts at their exact centre distance, involute teeth with the backlash a printed pair needs. World right-handed Z-up, mm; base plate on Z=0, the pinion's axis on Z through the origin, the wheel's axis on +X."""
from build123d import Cylinder, Pos, Rot, SlotCenterToCenter, extrude
from cadkit import Appearance, Body, Model, fit_clearance, gear_mesh, safe_union, spur_gear, stand_on

MODULE = 2.0         #@ Module (mm) range=1.5..4 step=0.25 group=Teeth
PINION_TEETH = 14    #@ Pinion teeth range=12..30 step=1 group=Teeth
WHEEL_TEETH = 36     #@ Wheel teeth range=16..60 step=1 group=Teeth
BACKLASH = 0.1       #@ Backlash per gear (mm) range=0.05..0.3 step=0.05 group=Teeth
WIDTH = 8.0          #@ Face width (mm) range=4..20 step=1 group=Dimensions
SHAFT_D = 6.0        #@ Post diameter (mm) range=3..10 step=0.5 group=Dimensions
TURN = 0.0           #@ Pinion angle (°) range=0..360 step=5 group=Dimensions
PLATE_T = 4.0
COLLAR_H = 1.0       # the gears turn on collars, not on the plate

bore = SHAFT_D + fit_clearance("running")
pinion, p = spur_gear(MODULE, PINION_TEETH, WIDTH, bore=bore, backlash=BACKLASH)
wheel, w = spur_gear(MODULE, WHEEL_TEETH, WIDTH, bore=bore, backlash=BACKLASH)
# Where the wheel stands and how far it is turned for the pinion's angle; mesh.distance is where its post goes.
place, mesh = gear_mesh(p, w, angle=0, turn=TURN)

base = extrude(Pos(mesh.distance / 2, 0) * SlotCenterToCenter(mesh.distance, SHAFT_D * 3), PLATE_T)
for x in (0.0, mesh.distance):
    collar = stand_on(Cylinder(SHAFT_D * 0.9, COLLAR_H + 1.0), PLATE_T - 1.0)
    post = stand_on(Cylinder(SHAFT_D / 2, WIDTH + COLLAR_H + 2.0), PLATE_T - 1.0)
    base = safe_union(base, collar.moved(Pos(x, 0, 0)), post.moved(Pos(x, 0, 0)), label="post")  #@ Posts x2

gear_z = PLATE_T + COLLAR_H
model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("pinion", geometry=pinion.moved(Pos(0, 0, gear_z) * Rot(0, 0, TURN)), appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("wheel", geometry=wheel.moved(Pos(0, 0, gear_z) * place), appearance=Appearance(color="#5aa36b", material="plastic")),
])
