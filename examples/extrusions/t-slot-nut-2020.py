"""Printed T-slot nuts for 2020: two slide-in nuts clamped in a short EU-standard 2020 rail, one with a self-tapping pilot hole and one carrying a captive M3 hex nut. World right-handed Z-up, mm; the rail runs along +Z from Z=0, centred on the Z axis; the tapped nut sits in the -Y face slot and the nut-trap one in the +X face slot, both screw axes on the faces' centre lines at Z=20."""
from build123d import Pos, Rot
from cadkit import Appearance, Body, Model, eu_extrusion, printed_t_nut

SCREW = "M5"         #@ Screw size choices=M3,M4,M5
NUT_LEN = 12.0       #@ Nut length (mm) range=10..20 step=1
GAP = 0.2            #@ Slot clearance (mm) range=0.1..0.4 step=0.05
Z = 20.0
LENGTH = 40.0

rail, rs = eu_extrusion("2020", LENGTH)
W, H = rs.size
# Both build in the slot frame (face y=0, metal y<0, slot along Z): carry each onto its face. The tapped
# one takes any of M3 / M4 / M5; a captive hex nut fits under the lips only in M3 (nut.nut_part = its BOM line).
tapped, tap = printed_t_nut("2020", screw=SCREW, hold="tap", length=NUT_LEN, gap=GAP)
trapped, trap = printed_t_nut("2020", screw="M3", hold="nut", length=NUT_LEN, gap=GAP)
tapped = Pos(0, -H / 2.0, Z) * Rot(Z=180) * tapped       # -Y face: the slot frame's +Y turned onto -Y
trapped = Pos(W / 2.0, 0, Z) * Rot(Z=-90) * trapped      # +X face: the slot frame's +Y turned onto +X

model = Model(bodies=[
    Body("rail", geometry=rail, appearance=Appearance(color="#c9ccd1", material="anodized_aluminum"), purchased=rs.part),
    Body("tapped_nut", geometry=tapped, appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("nut_trap_nut", geometry=trapped, appearance=Appearance(color="#3d7cc9", material="plastic")),
])
