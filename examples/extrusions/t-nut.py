"""T-nuts: a slide-in nut and a drop-in nut clamped in two slots of a short aluminium extrusion. World right-handed Z-up, mm; the rail runs along +Z from Z=0, centred on the Z axis; the slide-in nut sits in the +Y face slot, the drop-in nut in the +X face slot, both threads on the faces' centre lines at Z=20."""
from build123d import Pos, Rot
from cadkit import Appearance, Body, Model, extrusion, t_nut

SERIES = "2020"   #@ Profile choices=2020,3030
Z = 20.0
LENGTH = 40.0

rail, rs = extrusion(SERIES, LENGTH)
W, H = rs.size
# t_nut builds in the slot frame (face y=0, metal y<0, slot along Z): carry it onto each face.
slide, ss = t_nut(SERIES, kind="slide")
drop, ds = t_nut(SERIES, kind="drop-in")
slide = Pos(0, H / 2.0, Z) * slide                 # +Y face
drop = Pos(W / 2.0, 0, Z) * Rot(Z=-90) * drop      # +X face: the slot frame's +Y turned onto +X

steel = Appearance(color="#8a9099", material="brushed_steel")
model = Model(bodies=[
    Body("rail", geometry=rail, appearance=Appearance(color="#c9ccd1", material="anodized_aluminum"), purchased=rs.part),
    Body("slide_nut", geometry=slide, appearance=steel, purchased=ss.part),
    Body("drop_in_nut", geometry=drop, appearance=steel, purchased=ds.part),
])
