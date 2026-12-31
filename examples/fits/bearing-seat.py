"""Bearing seat: a housing block with a ball bearing seated in its pocket and a printed axle running in it. World right-handed Z-up, mm; housing on Z=0, bearing axis on Z through the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, bearing, bearing_seat, safe_cut, stand_on

BEARING = "608"      #@ Bearing choices=608,625,626,688,695,6000,6001,6200,6800,623,624,MR105,MR115
FIT = "slip"         #@ Seat fit choices=press,slip,loose
HOUSING_T = 12.0     #@ Housing thickness (mm) range=10..20 step=0.5

# The bought bearing and its printed seat share one frame (top face at z=0, going down): one Pos lands both.
# "press" seats the ring 0.05 mm a side tight on purpose, so it reads as a body interference.
ring, part = bearing(BEARING)
lip = HOUSING_T - part.width                 # material left under the outer race; the bore exits through it
seat, axle, _ = bearing_seat(BEARING, fit=FIT, shoulder=lip)

housing = stand_on(Box(part.outer_d + 16.0, part.outer_d + 16.0, HOUSING_T), 0)
housing = safe_cut(housing, Pos(0, 0, HOUSING_T) * seat, label="bearing seat")

model = Model(bodies=[
    Body("housing", geometry=housing, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("bearing", geometry=Pos(0, 0, HOUSING_T) * ring, appearance=Appearance(color="#5c6670", material="brushed_steel"),
         purchased=part.part),
    Body("axle", geometry=stand_on(axle, 0), appearance=Appearance(color="#f2a65a", material="plastic")),
])
