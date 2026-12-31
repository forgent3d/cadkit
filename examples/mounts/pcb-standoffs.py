"""PCB standoffs: a plate with bored posts under a Raspberry Pi's mounting holes and the board resting on them. World right-handed Z-up, mm; plate on Z=0, board centred over the origin."""
from build123d import Box, Pos
from cadkit import Appearance, Body, MOUNT_PATTERNS, Model, hole_pattern, safe_cut, safe_union, stand_on, standoffs

BOARD = "rpi"        #@ Board choices=rpi,rpi-zero,arduino-uno
SEAT = "self-tap"    #@ Screw seat choices=self-tap,heat-set,through
POST_H = 6.0         #@ Standoff height (mm) range=3..15 step=0.5
PLATE_T = 3.0
MARGIN = 6.0
PCB_T = 1.6

board_w, board_d = MOUNT_PATTERNS[BOARD]["size"]
place = Pos(-board_w / 2.0, -board_d / 2.0, PLATE_T)          # board's lower-left corner, centred on the plate

posts, holes = standoffs(BOARD, height=POST_H, kind=SEAT, below=PLATE_T + 1.0)
plate = stand_on(Box(board_w + 2 * MARGIN, board_d + 2 * MARGIN, PLATE_T), 0)
plate = safe_union(plate, place * posts, label="standoffs")
plate = safe_cut(plate, place * holes, label="screw holes")      # the screws continue through the plate

pcb_z = PLATE_T + POST_H
pcb = stand_on(Box(board_w, board_d, PCB_T), pcb_z)
pcb = safe_cut(pcb, Pos(-board_w / 2.0, -board_d / 2.0, pcb_z + PCB_T) * hole_pattern(BOARD, depth=PCB_T + 1.0, bore=False),
               label="board holes")

model = Model(bodies=[
    Body("plate", geometry=plate, appearance=Appearance(color="#9aa3ad", material="plastic")),
    Body("pcb", geometry=pcb, appearance=Appearance(color="#2e8b57", material="plastic")),
])
