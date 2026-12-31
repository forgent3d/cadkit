"""Aluminium extrusion: a T-slot rail cut to length, standing on its end. World right-handed Z-up, mm; the rail runs along +Z from Z=0, its cross-section centred on the Z axis with the slot faces at X = +-size/2 and Y = +-size/2."""
from cadkit import Appearance, Body, Model, extrusion

SERIES = "2020"   #@ Profile choices=2020,2040,4040,3030
LENGTH = 120.0    #@ Length (mm) range=20..600 step=10

# A bought part: spec.part is its BOM line, and the slot numbers (rail.open / lip / inner / depth)
# are what printed keys, T-nuts and brackets mate with.
rail, spec = extrusion(SERIES, LENGTH)

model = Model(bodies=[
    Body("rail", geometry=rail, appearance=Appearance(color="#c9ccd1", material="anodized_aluminum"), purchased=spec.part),
])
