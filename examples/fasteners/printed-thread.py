"""Printed bolt and nut: a hex-head bolt and its hex nut, both printed, laid out side by side as on the bed. World right-handed Z-up, mm; bed on Z=0, bolt axis on Z through the origin, nut on the +X side."""
import math
from build123d import BuildSketch, Pos, RegularPolygon, extrude
from cadkit import Appearance, Body, Model, safe_cut, safe_union, thread_pair

MAJOR_D = 12.0       #@ Thread diameter (mm) range=8..30 step=1
PITCH = 2.0          #@ Pitch (mm) range=1.25..4 step=0.25
SHANK = 20.0         #@ Thread length (mm) range=10..60 step=1
CLEARANCE = 0.3      # per flank, printed nut over printed screw
HEAD_H = 0.7 * MAJOR_D
NUT_H = 0.9 * MAJOR_D
ACROSS_FLATS = 1.6 * MAJOR_D


def hex_prism(height):
    with BuildSketch() as hexagon:
        RegularPolygon(ACROSS_FLATS / math.sqrt(3), 6)       # circumradius from the across-flats size
    return extrude(hexagon.sketch, amount=height)


screw, _, _, _ = thread_pair(MAJOR_D, PITCH, SHANK, clearance=CLEARANCE)
bolt = safe_union(hex_prism(HEAD_H), screw.moved(Pos(0, 0, HEAD_H - 0.4)), label="bolt shank")

# The nut is its own thread_pair the length of the nut: the same call, built in the nut's own frame,
# so its ridge meshes with any screw of this diameter and pitch threaded through it.
_, bore, ridge, _ = thread_pair(MAJOR_D, PITCH, NUT_H, clearance=CLEARANCE)
nut = safe_cut(hex_prism(NUT_H), bore, label="nut bore")
nut = safe_union(nut, ridge, label="nut thread")
nut = nut.moved(Pos(ACROSS_FLATS * 1.5, 0, 0))

model = Model(bodies=[
    Body("bolt", geometry=bolt, appearance=Appearance(color="#3d7cc9", material="plastic")),
    Body("nut", geometry=nut, appearance=Appearance(color="#f2a65a", material="plastic")),
])
