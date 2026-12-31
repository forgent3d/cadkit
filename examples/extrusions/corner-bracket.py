"""Extrusion corner bracket: a printed L bracket keyed into the slots of a horizontal rail and a post standing on it, bolted through two T-nuts. World right-handed Z-up, mm; the rail runs along +Y with its top slot face on Z=0, the post stands on it along +Z with its front slot face on Y=0, both centred on X=0; the bracket sits in the inside corner at the origin."""
from build123d import Pos, Rot
from cadkit import Appearance, Body, Model, extrusion, extrusion_bracket, t_nut

SERIES = "2020"   #@ Profile choices=2020,3030
RAIL_L = 120.0    #@ Rail length (mm) range=60..300 step=10
POST_L = 100.0    #@ Post length (mm) range=60..300 step=10

rail, rs = extrusion(SERIES, RAIL_L)
post, ps = extrusion(SERIES, POST_L)
W, H = rs.size
# Rail: laid along +Y (Rot X=-90 takes the extrusion's Z to +Y), its top slot face on Z=0, under the post.
rail = Pos(0, -H, -W / 2.0) * Rot(X=-90) * rail
# Post: standing on the rail's top face, its +Y slot face on Y=0.
post = Pos(0, -H / 2.0, 0) * post

# The bracket is printed (no purchased flag); bracket.screw_part says which screws go through it.
bracket, nut_poses, spec = extrusion_bracket(SERIES)
nut, ns = t_nut(SERIES, kind="drop-in")

alu = Appearance(color="#c9ccd1", material="anodized_aluminum")
steel = Appearance(color="#8a9099", material="brushed_steel")
model = Model(bodies=[
    Body("rail", geometry=rail, appearance=alu, purchased=rs.part),
    Body("post", geometry=post, appearance=alu, purchased=ps.part),
    Body("bracket", geometry=bracket, appearance=Appearance(color="#f2a65a", material="plastic")),
    Body("nut_rail", geometry=nut_poses[0] * nut, appearance=steel, purchased=ns.part),
    Body("nut_post", geometry=nut_poses[1] * nut, appearance=steel, purchased=ns.part),
])
