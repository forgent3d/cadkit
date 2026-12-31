"""Port cutouts: a flat panel with two rows of standard connector and control openings cut by port_cutout. World right-handed Z-up, mm; panel on Z=0 with its outer face on top, ports in rows along X."""
from build123d import Box, Plane
from cadkit import Appearance, Body, Model, port_cutout, safe_cut, stand_on

WALL = 2.5          #@ Panel thickness (mm) range=1.5..4 step=0.5
CLEAR = 0.4         #@ Opening clearance per side (mm) range=0..1 step=0.1
PANEL_W = 190.0
PANEL_H = 84.0

# (kind, x, y): plug / connector openings on the top row, mains / fan / controls below.
PORTS = [
    ("usb-c", -82.0, 22.0), ("usb-a", -66.0, 22.0), ("micro-usb", -50.0, 22.0),
    ("hdmi", -33.0, 22.0), ("rj45", -11.0, 22.0), ("dc-5.5", 8.0, 22.0),
    ("audio-3.5", 21.0, 22.0), ("sma", 32.0, 22.0), ("led-5", 42.0, 22.0),
    ("button-12", 57.0, 22.0), ("oled-0.96", 80.0, 22.0),
    ("iec-c14", -66.0, -20.0), ("fan-40", -14.0, -20.0), ("rocker-kcd1", 18.0, -20.0),
    ("toggle-6", 38.0, -20.0), ("micro-sd", 55.0, -20.0), ("sd", 75.0, -8.0), ("button-16", 75.0, -28.0),
]

panel = stand_on(Box(PANEL_W, PANEL_H, WALL), 0)
for kind, x, y in PORTS:
    cutter = Plane(origin=(x, y, WALL), x_dir=(1, 0, 0), z_dir=(0, 0, -1)) * port_cutout(kind, WALL, clearance=CLEAR)
    panel = safe_cut(panel, cutter, label=kind)

model = Model(bodies=[
    Body("panel", geometry=panel, appearance=Appearance(color="#9aa3ad", material="plastic")),
])
