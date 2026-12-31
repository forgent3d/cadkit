"""Drop-and-slide lock: a box that sets down on a base 8 mm to the left of its place and slides right onto four dovetail keys, clicking home. World right-handed Z-up, mm; the interface is z=0 (the base's top face, the box's bottom face), the slide runs along +X; the box is shown at its drop-in spot (it lifts straight off there) and slides +X to lock, the last spec.click_land mm over the click."""
from build123d import Box, Pos
from cadkit import Appearance, Body, By, Model, drop_slide_lock, safe_cut, safe_union, selector, stand_on

SLIDE = 8.0       #@ Slide to lock (mm) range=8..20 step=1
KEY_LENGTH = 7.0  #@ Key length (mm) range=5..12 step=0.5
GAP = 0.15        #@ Flank clearance (mm) range=0.1..0.4 step=0.05
WIDTH = 100.0
DEPTH = 80.0
BASE_T = 8.0
BOX_H = 30.0
FLOOR = 8.0       # box floor under its cavity: holds the tracks and the click beam

# Four keys on two rows; station 0 (front-left) is the datum: tight stop, tight front row.
stations = [(-25, -22), (25, -22), (-25, 22), (25, 22)]
keys, key_cut, track_cut, track_add, spec = drop_slide_lock(
    stations, slide=SLIDE, key_length=KEY_LENGTH, gap=GAP, click=(0, 0))

base = stand_on(Box(WIDTH, DEPTH, BASE_T), -BASE_T)
base = safe_union(base, keys, label="dovetail keys")
base = safe_cut(base, key_cut, label="click groove")

box = stand_on(Box(WIDTH, DEPTH, BOX_H), 0)
box = safe_cut(box, stand_on(Box(WIDTH - 6, DEPTH - 6, BOX_H), FLOOR), label="cavity")
box = safe_cut(box, track_cut, label="tracks")
box = safe_union(box, track_add, label="click bump")
box = spec.drop_in * box                           # shown where it sets down; the slide takes it home

ANCHOR = {"anchor": selector.faces().order_by(By.area().desc()).take(1)}
model = Model(bodies=[
    Body("base", geometry=base, appearance=Appearance(color="#9aa3ad", material="plastic"), features=ANCHOR),
    Body("box", geometry=box, appearance=Appearance(color="#3d7cc9", material="plastic"), features=ANCHOR),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Slider, mate, selector

assembly = Assembly(model=model, connections=[
    mate(
        id="conn-slide",
        move=selector.on("box").feature("anchor").take(1),
        ref=selector.on("base").feature("anchor").take(1),
        kind="point",
        joint=Slider(travel=(0, spec.click_free - 0.2), axis=(1, 0, 0), drive="sweep", speed=4),
    ),
])
# </forgent3d:assembly>
