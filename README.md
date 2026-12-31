# cadkit

Helpers for [build123d](https://github.com/gumyr/build123d): booleans and fillets that fail with a useful message, readable selectors, named bodies and joints, and ready-made components for 3D printing.

[Forgent3D](https://www.forgent3d.com)'s AI writes its models with cadkit. With this package, those `model.py` files also run on your own computer with stock build123d.

```bash
pip install forgent3d-cadkit
```

The package is called `forgent3d-cadkit`; in code you import it as `cadkit`. It needs Python 3.11 or newer and build123d 0.13 or newer.

## Run a Forgent3D model and export STEP

Save this next to your `model.py` and run it:

```python
import runpy
from build123d import Compound, export_step

model = runpy.run_path("model.py")["model"]
solids = [solid for body in model.bodies for solid in body.geometry.solids()]
export_step(Compound(children=solids), "model.step")
```

Bodies are exported where `model.py` builds them. Forgent3D's app also works out positions from mates and joints; this package records those but doesn't solve them.

## Write a part

```python
from build123d import Axis, Box, Cylinder
from cadkit import Body, Model, safe_cut, safe_fillet

plate = Box(60, 40, 6)
plate = safe_fillet(plate, plate.edges().filter_by(Axis.Z), 4)
plate = safe_cut(plate, Cylinder(5, 20), label="cable hole")

model = Model(bodies=[Body("plate", geometry=plate)])
```

If a cut misses the part or slices it in two, `safe_cut` stops and says so. If a fillet is too large, `safe_fillet` uses the largest one that fits and warns you.

## Components

Snap fits, hinges, buckles, threads, gears, bearing seats, magnet pockets, heat-set insert bosses, T-slot extrusions, lidded boxes and more. Each one has a working example in [`examples/`](https://github.com/forgent3d/cadkit/tree/main/examples).

Clearances are set for FDM printing. Print a small test piece before you rely on a fit.

## What doesn't work here

These parts need Forgent3D's engine and raise `EngineOnlyError`:

- editing meshes (`import_mesh`, `mesh_cut`, `mesh_section` and related functions)
- `scad_part()`, for OpenSCAD parts
- `extrude_sketch()` and picking a region of a `Sketch`

Two components, `snap_pin` and `toolbox_latch`, are left out because they follow designs shared under CC BY-SA.

Results can differ slightly from Forgent3D's, because stock build123d uses a different version of Open CASCADE. The tests compare every example with Forgent3D's own engine and allow 0.2% difference in volume.

## Licence

[Apache-2.0](https://github.com/forgent3d/cadkit/blob/main/LICENSE). The published designs and guides some components are based on are listed in [NOTICE](https://github.com/forgent3d/cadkit/blob/main/NOTICE).
