"""Side-release buckle: an hourglass strap buckle (after ITW Nexus' Classic SR) whose latch's two arm buttons spring out into the body's waist and let go when squeezed. World right-handed Z-up, mm; both parts print flat as shown (body on Z=0, the latch's plug riding in its channel), the buckle axis is X with the body's mouth on X=0 and the latch coming in from -X, centred on Y=0."""
from cadkit import Appearance, Body, Model, side_release_buckle

STRAP = 25.0      #@ Webbing width (mm) range=15..40 step=1
STRAP_T = 2.0     #@ Webbing thickness (mm) range=1..4 step=0.5
LEAD = 30.0       #@ Button lead angle (deg) range=20..45 step=5

# Built latched: the arms (shortest that stays inside PLA's 2% going in) have sprung their heads out
# into the waist. buckle.engagement / .release / .strain / .squeeze_force say how it holds and feels.
male, female, buckle = side_release_buckle(STRAP, strap_t=STRAP_T, lead=LEAD)

model = Model(bodies=[
    Body("female", geometry=female, appearance=Appearance(color="#2f3640", material="plastic")),
    Body("male", geometry=male, appearance=Appearance(color="#f2a65a", material="plastic")),
])
