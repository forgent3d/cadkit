"""Nut traps: one hex pocket a nut drops into from the top, one it slides into from the side through a slot, each with its bolt hole running out of the bottom. World right-handed Z-up, mm; block on Z=0, the side slot opens on the +X face."""
from build123d import Box, Pos
from cadkit import Appearance, Body, Model, nut_trap, safe_cut, stand_on

SCREW = "M4"          #@ Screw size choices=M2,M2.5,M3,M4,M5,M6
BLOCK_T = 12.0        #@ Block height (mm) range=10..20 step=1
TRAP_X = 8.0          #@ Trap centre from the block end (mm) range=7..12 step=0.5
BLOCK_W, BLOCK_D = 40.0, 20.0

block = stand_on(Box(BLOCK_W, BLOCK_D, BLOCK_T), 0)
drop_in = nut_trap(SCREW, bolt_len=BLOCK_T)
block = safe_cut(block, drop_in.moved(Pos(-BLOCK_W / 2.0 + TRAP_X, 0, BLOCK_T)), label="drop-in nut trap")  #@ Drop-in trap
side = nut_trap(SCREW, slot=TRAP_X + 2.0, bolt_len=BLOCK_T)
block = safe_cut(block, side.moved(Pos(BLOCK_W / 2.0 - TRAP_X, 0, BLOCK_T / 2.0 + 2.0)), label="side-slot nut trap")  #@ Side-slot trap

model = Model(bodies=[
    Body("block", geometry=block, appearance=Appearance(color="#5aa36b", material="plastic")),
])
