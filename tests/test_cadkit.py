import ast
import json
import runpy
from pathlib import Path

import build123d
import cadkit
import pytest
from build123d import Axis, Box, Cylinder, export_step, import_step

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = sorted((ROOT / "examples").rglob("*.py"))
# mm3 per body (or for the whole model, when it is one body), as Forgent3D's own engine builds the same file
EXPECTED = json.loads((ROOT / "tests" / "volumes.json").read_text(encoding="utf-8"))


def volumes(model):
    out = {}
    for body in model.bodies:
        geometry = body.geometry if isinstance(body.geometry, (list, tuple)) else [body.geometry]
        out[body.name] = sum(shape.volume for shape in geometry)
    return out


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example_matches_the_engine(path):
    built = volumes(runpy.run_path(str(path))["model"])
    expected = EXPECTED[path.relative_to(ROOT / "examples").as_posix()]
    if not isinstance(expected, dict):
        built = sum(built.values())
    assert built == pytest.approx(expected, rel=2e-3)


def test_every_public_name_is_there():
    assert [name for name in cadkit.__all__ if not hasattr(cadkit, name)] == []


def test_imports_only_what_stock_build123d_has():
    tree = ast.parse(Path(cadkit.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "build123d" for a in n.names}
    assert [name for name in sorted(names) if not hasattr(build123d, name)] == []


def test_shell_leaves_a_wall_and_an_open_top():
    from cadkit._stock import shell

    box = Box(40, 30, 20)
    cup = shell(box, [box.faces().sort_by(Axis.Z)[-1]], -2)
    assert cup.volume == pytest.approx(40 * 30 * 20 - 36 * 26 * 18)


def test_a_capped_fillet_warns():
    box = Box(10, 10, 4)
    with pytest.warns(UserWarning):
        assert cadkit.safe_fillet(box, box.edges().filter_by(Axis.Z), 50).volume < box.volume


def test_engine_only_parts_say_so():
    from cadkit._stock import EngineOnlyError

    with pytest.raises(EngineOnlyError, match="Forgent3D's engine"):
        cadkit.import_mesh("part.stl")
    with pytest.raises(EngineOnlyError):
        cadkit.scad_part("part.scad")


def test_withheld_components_say_why():
    with pytest.raises(ImportError, match="CC BY-SA"):
        from cadkit import snap_pin  # noqa: F401


def test_step_round_trip(tmp_path):
    part = cadkit.safe_cut(Box(20, 20, 5), Cylinder(3, 20), label="hole")
    export_step(part, tmp_path / "part.step")
    assert import_step(tmp_path / "part.step").volume == pytest.approx(part.volume)
