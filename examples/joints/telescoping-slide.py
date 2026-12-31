"""Telescoping slide: a drawer on two printed full-extension runners, each a slider between a channel on the cabinet wall and one on the drawer side. World right-handed Z-up, mm; the cabinet opens toward -Y with its mouth at y=0 and its floor on z=0; the drawer is shown half out (the sliders a quarter), so each stage can run a quarter of the travel either way — closed to fully out when both run together."""
from build123d import Box, Pos
from cadkit import Appearance, Body, By, Model, safe_cut, safe_union, selector, stand_on, telescoping_slide

LENGTH = 130.0      #@ Runner length (mm) range=80..250 step=10
DRAWER_W = 80.0     #@ Drawer width (mm) range=50..200 step=5
DRAWER_H = 40.0     #@ Drawer height (mm) range=25..100 step=5
WALL = 3.0
DWALL = 1.6
FRONT_T = 5.0
FLOOR_GAP = 1.0

fixed_r, moving_r, slider_r, spec = telescoping_slide(LENGTH, side=1)
fixed_l, moving_l, slider_l, _ = telescoping_slide(LENGTH, side=-1)
x_m = DRAWER_W / 2 + spec.band                   # each runner's mid-plane
z_r = WALL + FLOOR_GAP + spec.half_height + 1.0  # runner centre height
inner_w = 2 * (x_m + spec.band)                 # the cabinet's walls meet the fixed channels

# CABINET: open at the front (y=0), walls carrying the fixed channels.
cab = Box(inner_w + 2 * WALL, LENGTH + WALL, DRAWER_H + 2 * WALL + 2 * FLOOR_GAP).moved(
    Pos(0, (LENGTH + WALL) / 2, (DRAWER_H + 2 * WALL + 2 * FLOOR_GAP) / 2))
cab = safe_cut(cab, Box(inner_w, LENGTH + 1, DRAWER_H + 2 * FLOOR_GAP).moved(
    Pos(0, (LENGTH - 1) / 2, WALL + (DRAWER_H + 2 * FLOOR_GAP) / 2)), label="cabinet bay")
cab = safe_union(cab, fixed_r.moved(Pos(x_m, 0, z_r)), fixed_l.moved(Pos(-x_m, 0, z_r)), label="fixed channels")

# DRAWER: a tray with the moving channels on its sides and a front that closes their front ends.
drawer = stand_on(Box(DRAWER_W, spec.moving_length, DRAWER_H), WALL + FLOOR_GAP).moved(Pos(0, spec.moving_length / 2, 0))
drawer = safe_cut(drawer, stand_on(Box(DRAWER_W - 2 * DWALL, spec.moving_length - 2 * DWALL, DRAWER_H),
                                   WALL + FLOOR_GAP + DWALL).moved(Pos(0, spec.moving_length / 2, 0)), label="tray")
drawer = safe_union(drawer, moving_r.moved(Pos(x_m, 0, z_r)), moving_l.moved(Pos(-x_m, 0, z_r)), label="moving channels")
front = Box(inner_w, FRONT_T, DRAWER_H + 2 * FLOOR_GAP).moved(
    Pos(0, -FRONT_T / 2, WALL + (DRAWER_H + 2 * FLOOR_GAP) / 2))
drawer = safe_union(drawer, front, label="drawer front")

# shown half out: the drawer spec.stage out, each slider half of that — every stage mid-run
half = Pos(0, -spec.stage / 2, 0)
drawer = Pos(0, -spec.stage, 0) * drawer
ANCHOR = {"anchor": selector.faces().order_by(By.area().desc()).take(1)}
LOOK = lambda c: Appearance(color=c, material="plastic")
model = Model(bodies=[
    Body("cabinet", geometry=cab, appearance=LOOK("#9aa3ad"), features=ANCHOR),
    Body("slider_right", geometry=half * slider_r.moved(Pos(x_m, 0, z_r)), appearance=LOOK("#2e3135"), features=ANCHOR),
    Body("slider_left", geometry=half * slider_l.moved(Pos(-x_m, 0, z_r)), appearance=LOOK("#2e3135"), features=ANCHOR),
    Body("drawer", geometry=drawer, appearance=LOOK("#3d7cc9"), features=ANCHOR),
])

# <forgent3d:assembly>
# Assembly state — shared by AI and the Forgent3D assembly editor.
# Managed block: the editor rewrites only this block on every save.
from cadkit import Assembly, Slider, mate, selector

assembly = Assembly(model=model, connections=[
    mate(
        id="conn-slider-right",
        move=selector.on("slider_right").feature("anchor").take(1),
        ref=selector.on("cabinet").feature("anchor").take(1),
        kind="point",
        joint=Slider(travel=(-spec.stage / 2, spec.stage / 2), axis=(0, -1, 0), drive="sweep", speed=20),
    ),
    mate(
        id="conn-slider-left",
        move=selector.on("slider_left").feature("anchor").take(1),
        ref=selector.on("cabinet").feature("anchor").take(1),
        kind="point",
        joint=Slider(travel=(-spec.stage / 2, spec.stage / 2), axis=(0, -1, 0), drive="sweep", speed=20),
    ),
    mate(
        id="conn-drawer",
        move=selector.on("drawer").feature("anchor").take(1),
        ref=selector.on("slider_right").feature("anchor").take(1),
        kind="point",
        joint=Slider(travel=(-spec.stage / 2, spec.stage / 2), axis=(0, -1, 0), drive="sweep", speed=20),
    ),
])
# </forgent3d:assembly>
