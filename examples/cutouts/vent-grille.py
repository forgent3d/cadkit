"""Vent grilles: three small panels, each with one kind of ventilation pattern (slots, hex, round) cut by vent_grille. World right-handed Z-up, mm; panels on Z=0 side by side along X, outer face on top."""
from build123d import Box, Plane, Pos
from cadkit import Appearance, Body, Model, safe_cut, stand_on, vent_grille

WALL = 2.0          #@ Panel thickness (mm) range=1.2..4 step=0.2
BAR = 1.6           #@ Rib between openings (mm) range=1.2..3 step=0.1
PITCH = 5.0         #@ Opening pitch (mm) range=4..9 step=0.5
PANEL_W = 50.0
PANEL_H = 32.0
WINDOW_W = 42.0
WINDOW_H = 24.0
STEP = 58.0

bodies = []
for i, kind in enumerate(["slots", "hex", "round"]):
    x = (i - 1) * STEP
    plate = stand_on(Pos(x, 0, 0) * Box(PANEL_W, PANEL_H, WALL), 0)
    grille = vent_grille(WINDOW_W, WINDOW_H, WALL, kind=kind, pitch=PITCH, bar=BAR)
    plate = safe_cut(plate, Plane(origin=(x, 0, WALL), x_dir=(1, 0, 0), z_dir=(0, 0, -1)) * grille, label=f"{kind} grille")
    bodies.append(Body(f"{kind}-panel", geometry=plate, appearance=Appearance(color="#9aa3ad", material="plastic")))

model = Model(bodies=bodies)
