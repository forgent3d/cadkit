"""What cadkit needs beyond stock build123d.

Inside Forgent3D, cadkit runs on an engine that adds a few functions to build123d. Here each one is either written
with stock build123d or raises EngineOnlyError, so nothing quietly returns a wrong shape.
"""


class SelectionError(ValueError):
    """A selector matched nothing usable."""


class TopologyError(SelectionError):
    """The geometry kernel could not build what was asked."""


class ShapeListElementError(SelectionError, AttributeError):
    """An attribute was read through a selection that is not exactly one element."""


class EngineOnlyError(NotImplementedError):
    """This part of cadkit needs Forgent3D's engine."""


def shell(part, faces, thickness, tol=1e-6):
    """Hollow a solid, leaving `faces` open. A negative thickness grows the wall inward."""
    from build123d import Kind, offset

    before = part.volume
    out = offset(part, amount=thickness, openings=list(faces), kind=Kind.INTERSECTION)
    # OCCT can report success and hand back the solid untouched, usually when a wall was filleted first
    if not out.volume > 0 or abs(out.volume - before) <= max(1e-9, before * 1e-9):
        raise TopologyError("shell left the solid unchanged: hollow it before rounding the walls it opens into")
    return out


def _feature_site():
    """Where in the source a feature was written: only the Forgent3D editor reads it."""
    return None


def _engine_only(what):
    def missing(*_args, **_kwargs):
        raise EngineOnlyError(f"{what} needs Forgent3D's engine and is not available on stock build123d")

    return missing


_meshes = _engine_only("Editing triangle meshes (import_mesh, mesh_cut, mesh_section, ...)")
mesh_as_solid = mesh_boolean = mesh_bounds = mesh_deviation_raw = mesh_info = mesh_load = _meshes
mesh_measure = mesh_mirror = mesh_section_loops = mesh_transform = _meshes

_made_of_sketches = sketch_profiles = _engine_only("extrude_sketch()")
sketch_region = _engine_only("Picking a region of a Sketch")
__f3d_scad_part__ = _engine_only("scad_part()")
__f3d_handed__ = _engine_only("shown_shapes() / exported_shapes()")
