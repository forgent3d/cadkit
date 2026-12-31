"""cadkit: safe booleans and fillets, selectors, named bodies and joints, and printable components for build123d.

Generated from Forgent3D's own source; see CONTRIBUTING.md before editing.
"""
from cadkit._stock import SelectionError, ShapeListElementError, TopologyError, __f3d_handed__, __f3d_scad_part__

__version__ = "0.1.0"

# ---- core.py ----


from build123d import (
    Axis, Compound, Part, ShapeList, Vector,
)


# --------------------------------------------------------------------------- #
# Build notes — the structured channel out of cadkit                          #
# --------------------------------------------------------------------------- #


_CADKIT_NOTES = []


def _note(code: str, message: str, label: str = None) -> None:
    _CADKIT_NOTES.append({
        "code": str(code),
        "message": str(message),
        "label": None if label is None else str(label),
    })


def _solid_count(obj) -> int:
    """Number of solids in `obj`. A ShapeList sums over its members. Never raises
    (a validity probe must not be able to break a build)."""
    if isinstance(obj, ShapeList):
        return sum(_solid_count(s) for s in obj)
    solids = getattr(obj, "solids", None)
    if callable(solids):
        try:
            return len(solids())
        except Exception:
            return 1
    return 1


def _sever_hint(main, tool) -> str:
    """Why did a cut leave MORE solids than it started with?

    Overwhelmingly one cause: the cutter is bigger than the stock it cuts. A
    Ø32 counterbore on a 20 mm long lug does not make a pocket — it saws the
    lug in two. Bbox-level only (never raises, never claims more than it
    measured): it reports the axes along which the tool covers main's entire
    extent, which is exactly the "passes clean out of both sides" condition.
    """
    try:
        a = _as_part(main).bounding_box()
        b = _as_part(tool).bounding_box()
    except Exception:
        return ""
    spans = []
    for name, amin, amax, bmin, bmax in (
        ("X", a.min.X, a.max.X, b.min.X, b.max.X),
        ("Y", a.min.Y, a.max.Y, b.min.Y, b.max.Y),
        ("Z", a.min.Z, a.max.Z, b.min.Z, b.max.Z),
    ):
        if bmin <= amin and bmax >= amax:
            spans.append(f"{name} (tool {bmax - bmin:.2f} mm vs main {amax - amin:.2f} mm)")
    if not spans:
        return ""
    return (
        " The cutter covers main's WHOLE extent along " + ", ".join(spans) +
        ", i.e. it exits both sides there and severs the body instead of pocketing it. "
        "If that was NOT intended it is a DIMENSION problem, not a boolean-syntax one: shrink "
        "the feature, or grow the stock around it (a Ø D feature needs >= D + 2x wall across "
        "its axis); changing the cut direction / offset cannot fix it. If dividing `main` IS "
        "the intent — a split cut dividing a clamshell case or a two-piece print leaves two "
        "disjoint pieces by design, and no placement makes that not so — say so with "
        "`safe_cut(..., allow_split=True)`, which keeps checking that the cut leaves a solid "
        "behind and actually removes material. (allow_multibody= is a different statement: it "
        "describes what `main` already is, and still refuses the split.)"
    )


def _bbox_debug(pairs) -> str:
    """`Debug: main_bbox=...; tool_bbox=...` for whichever operands were passed.
    Takes a LIST of (name, obj) — the dialect has no *args (spec §3.3)."""
    parts = [_bbox_summary(obj, name) for name, obj in pairs if obj is not None]
    return f" Debug: {'; '.join(parts)}" if parts else ""


def _operand_solids_note(main, tool) -> str:
    notes = []
    for name, obj in [("main", main), ("tool", tool)]:
        if obj is None:
            continue
        try:
            k = _solid_count(obj)
        except Exception:
            continue
        if k > 1:
            notes.append(f"`{name}` was ALREADY {k} solids before this op")
    if not notes:
        return ""
    return (
        " Root cause: " + "; ".join(notes) +
        " — so this is NOT a placement error. extrude(both=True) and multi-face "
        "sketches return UNFUSED prisms by design (build123d parity); check "
        "len(x.solids()) on the operands. Extrude one-directionally, or fuse the "
        "operand first."
    )


def _multibody_escape_hatch(op: str, main, tool) -> str:
    """Offer ``allow_multibody=True`` only when an operand is ACTUALLY multi-body.

    The flag suppresses the "exactly one solid" postcondition. That is right
    when `main` is a legitimately disjoint assembly body, and catastrophic
    otherwise: on a single-body part it welds the very defect the guard just
    caught into the model, permanently and silently. The old text offered it
    unconditionally, level with the real diagnosis — and a caller who cannot
    tell the two causes apart takes the one that makes the error go away.

    So decide here, where the operands are in hand, instead of asking the
    caller to: if neither operand had more than one solid, this part is NOT
    multi-body and the flag is the wrong answer — say that outright.
    """
    counts = []
    for obj in (main, tool):
        if obj is None:
            continue
        try:
            counts.append(_solid_count(obj))
        except Exception:
            return ""  # cannot tell — offer nothing rather than the wrong thing
    if not counts:
        return ""
    if max(counts) > 1:
        return (
            f" Since an operand IS already multi-body, allow_multibody=True is legitimate here:"
            f" it keeps {op}() checking that this feature connects, without demanding the whole"
            f" part be one solid."
        )
    return (
        " Note: every operand here was a SINGLE solid, so allow_multibody=True is not the fix —"
        " it would only stop this check from reporting the split, leaving the part broken in a"
        " way nothing downstream re-checks."
    )


def _result_solids_note(obj) -> str:
    try:
        if isinstance(obj, ShapeList):
            solids = []
            for member in obj:
                solids.extend(_as_part(member).solids())
        else:
            solids = list(_as_part(obj).solids())
    except Exception:
        return ""
    if len(solids) < 2:
        return ""
    rows = []
    for index, solid in enumerate(solids[:6], start=1):
        try:
            volume = f"{solid.volume:.1f} mm3"
        except Exception:
            volume = "volume unavailable"
        rows.append(f"  #{index} {volume} {_bbox_summary(solid, 'bbox')}")
    if len(solids) > 6:
        rows.append(f"  ... {len(solids) - 6} more")
    return (
        " The pieces it left (compare them before choosing a fix — comparable"
        " volumes = a real severance to fix, a sliver = a near-miss face to"
        " extend, unrelated bboxes = an operand that was already multi-body):\n"
        + "\n".join(rows)
    )


def _assert_intact(obj, *, op: str, label: str | None = None, expect: int | None = None,
                   main=None, tool=None):
    """Postcondition for a mutating op. Cheap by design: counts solids, no BREP
    validity check.

    - A `ShapeList` result is *always* a failure: a boolean produced disjoint
      pieces. Caught regardless of `expect`.
    - `expect=1` (join/build ops) additionally requires exactly one solid, so a
      cut that splits the body or a fuse that drops a piece is caught too.
    - `expect=None` (modify/create ops) only flags the ShapeList case, to avoid
      false positives on helpers that may legitimately yield a shell or surface.
    """
    ctx = f" label={label!r};" if label else ""
    if isinstance(obj, ShapeList):
        n = _solid_count(obj)
        raise TopologyError(
            f"{op}():{ctx} produced {n} disconnected solids (a ShapeList), expected one "
            f"connected body. The bounding boxes overlapped but the solids don't actually "
            f"interpenetrate — a bevel or rotation likely removed the real contact face. "
            f"Fix: give the pieces real overlap (move `sub` deeper, or raise min_overlap); "
            f"or assemble the part with Compound([...]) instead of {op}()."
            + _operand_solids_note(main, tool)
            + _multibody_escape_hatch(op, main, tool)
            + _result_solids_note(obj)
        )
    if expect is not None:
        n = _solid_count(obj)
        if n != expect:
            hint = _sever_hint(main, tool) if (n > expect and main is not None and tool is not None) else ""
            raise TopologyError(
                f"{op}():{ctx} left {n} solid(s), expected {expect}. Read the pieces listed "
                f"below before deciding what to change: either they genuinely don't connect "
                f"(give them real overlap), or an OPERAND was already multi-solid, which is "
                f"routine and correct."
                + _operand_solids_note(main, tool)
                + _multibody_escape_hatch(op, main, tool)
                + hint + _bbox_debug([("main_bbox", main), ("tool_bbox", tool)])
                + _result_solids_note(obj)
            )
    return obj


def _require_nonempty(label: str, items: ShapeList, hint: str, part=None) -> ShapeList:
    if len(items) == 0:
        msg = f"{label} returned 0 results."
        if part is not None:
            bbox = _as_part(part).bounding_box()
            msg += f" Part BBox: X[{bbox.min.X:.2f}, {bbox.max.X:.2f}] Y[{bbox.min.Y:.2f}, {bbox.max.Y:.2f}] Z[{bbox.min.Z:.2f}, {bbox.max.Z:.2f}]."
        msg += f" Hint: {hint}"
        raise SelectionError(msg)
    return items


def _from_cadquery(value):
    hook = globals().get("__f3d_cq_geometry__")
    return value if hook is None else hook(value)


def _as_part(obj) -> Part | Compound:
    if hasattr(obj, "part") and not isinstance(obj, (Part, Compound)):
        return obj.part  # BuildPart context
    return obj


# --------------------------------------------------------------------------- #
# Axis helpers                                                                #
# --------------------------------------------------------------------------- #


def _axis_index(axis) -> str:
    """Map an Axis (Axis.X / Axis.Y / Axis.Z, or any unit-direction-bearing object)
    to the attribute name 'X' / 'Y' / 'Z' used for point access and position filters.
    Raises SelectionError when the axis is not aligned with a principal direction.
    """
    if axis is Axis.X:
        return "X"
    if axis is Axis.Y:
        return "Y"
    if axis is Axis.Z:
        return "Z"
    direction = getattr(axis, "direction", None)
    if direction is None and isinstance(axis, (tuple, list)) and len(axis) == 3:
        direction = Vector(*axis)
    if direction is None:
        raise SelectionError(f"_axis_index(): cannot interpret axis {axis!r}")
    d = direction.normalized() if hasattr(direction, "normalized") else Vector(direction).normalized()
    best = max((("X", abs(d.X)), ("Y", abs(d.Y)), ("Z", abs(d.Z))), key=lambda kv: kv[1])
    if best[1] < 0.999:
        raise SelectionError(
            f"_axis_index(): axis is not aligned with a principal direction "
            f"(X/Y/Z components: {d.X:.3f}, {d.Y:.3f}, {d.Z:.3f}). "
            "Pass Axis.X, Axis.Y, or Axis.Z."
        )
    return best[0]


def _axis_direction(axis) -> Vector:
    """Unit Vector along the given axis (Axis or 3-tuple)."""
    if hasattr(axis, "direction"):
        d = axis.direction
        return d.normalized() if hasattr(d, "normalized") else Vector(d).normalized()
    if isinstance(axis, (tuple, list)) and len(axis) == 3:
        return Vector(*axis).normalized()
    raise SelectionError(f"_axis_direction(): cannot interpret axis {axis!r}")


def _label_context(label: str | None) -> str:
    return f" label={label!r};" if label else ""

def _ensure_shapelist(x) -> ShapeList:
    if isinstance(x, ShapeList):
        return x
    if isinstance(x, (list, tuple)):
        return ShapeList(x)
    return ShapeList([x])


def _bbox_summary(obj, label: str = "bbox") -> str:
    try:
        bb = _as_part(obj).bounding_box()
        return (
            f"{label}=X[{bb.min.X:.2f},{bb.max.X:.2f}] "
            f"Y[{bb.min.Y:.2f},{bb.max.Y:.2f}] "
            f"Z[{bb.min.Z:.2f},{bb.max.Z:.2f}]"
        )
    except Exception as exc:
        return f"{label}=unavailable({exc})"


def _edge_context(edges) -> str:
    items = list(edges)
    if not items:
        return "edge_count=0"
    lengths = []
    centers = []
    for edge in items[:20]:
        try:
            lengths.append(float(edge.length))
        except Exception:
            pass
        try:
            c = edge.center()
            centers.append((float(c.X), float(c.Y), float(c.Z)))
        except Exception:
            pass
    pieces = [f"edge_count={len(items)}"]
    if lengths:
        pieces.append(f"edge_length_range=[{min(lengths):.3f},{max(lengths):.3f}]")
    if centers:
        xs, ys, zs = zip(*centers)
        pieces.append(
            "edge_center_bbox="
            f"X[{min(xs):.2f},{max(xs):.2f}] "
            f"Y[{min(ys):.2f},{max(ys):.2f}] "
            f"Z[{min(zs):.2f},{max(zs):.2f}]"
        )
    if len(items) > 20:
        pieces.append("edge_sample=first_20")
    return ", ".join(pieces)


def _safe_op_context(op_name: str, part, edges, amount: float, factor: float, label: str | None = None) -> str:
    label_text = f" label={label!r};" if label else ""
    return (
        f"{op_name} context:{label_text} requested={amount:.3f}, factor={factor:.3f}, "
        f"{_bbox_summary(part, 'part_bbox')}, {_edge_context(edges)}"
    )

# ---- operations.py ----


from build123d import Compound, Part, Pos, chamfer, fillet
from cadkit._stock import shell
from build123d import offset as _offset_solid


def _takes_cadquery(op):
    import functools

    def cq_arg(value):
        return value if isinstance(value, (list, tuple)) else _from_cadquery(value)

    @functools.wraps(op)
    def run(*args, **kwargs):
        return op(*map(cq_arg, args), **{k: cq_arg(v) for k, v in kwargs.items()})
    return run


def _guard_join(result, *, op: str, label: str | None, allow_multibody: bool, base, tool=None,
                allow_split: bool = False):
    if allow_split:
        return _assert_cut_split(result, op=op, label=label, base=base, tool=tool)
    if not allow_multibody:
        return _assert_intact(result, op=op, label=label, expect=1, main=base, tool=tool)
    before, after = _solid_count(base), _solid_count(result)
    if after > before:
        raise TopologyError(
            f"{op}():{_label_context(label)} changed the solid count {before} -> {after}; "
            f"the feature did not truly connect to `main` (a floating add, or a cut that "
            f"carved a piece loose). Place it so it fuses with / bores into an existing solid "
            f"without spawning a disconnected body."
            + (" If this cut is MEANT to divide `main` into separate pieces, that is what"
               " allow_split=True says — allow_multibody= describes `main`, not the cut."
               if op == "safe_cut" else "")
            + (_sever_hint(base, tool) if tool is not None else "")
            + _bbox_debug([("main_bbox", base), ("tool_bbox", tool)])
        )
    return result


def _assert_cut_split(result, *, op: str, label: str | None, base, tool=None):
    """Postcondition for a cut declared with ``allow_split=True``.

    The solid count is no longer evidence of anything — that is the whole point
    of the flag — so check the two things that still hold for EVERY cut,
    splitting or not: it left a solid behind, and it took material away. A
    cutter that misses entirely (the usual real mistake once the count check is
    off) fails the second one."""
    if _solid_count(result) == 0:
        raise TopologyError(
            f"{op}():{_label_context(label)} removed EVERYTHING — the cut left no solid at all. "
            f"The cutter fully contains `main`; shrink it or reposition it."
            + _bbox_debug([("main_bbox", base), ("tool_bbox", tool)])
        )
    before, after = _volume_of(base), _volume_of(result)
    if before is not None and after is not None and after >= before - 1e-9:
        raise TopologyError(
            f"{op}():{_label_context(label)} removed NO material (volume {before:.3f} -> {after:.3f} mm^3). "
            f"With allow_split=True the solid-count check is off, so this is the check that caught it: the "
            f"cutter does not actually overlap `main`'s material, even though their bounding boxes do."
            + _bbox_debug([("main_bbox", base), ("tool_bbox", tool)])
        )
    return result


def _volume_of(obj):
    """Volume, or None when it cannot be read. Never raises: callers are error
    paths and postconditions, and a failed measurement must not become the
    failure being reported."""
    try:
        return float(_as_part(obj).volume)
    except Exception:
        return None


def _as_plain_part(p) -> Part:
    """Re-wrap `p` as a plain Part for probe operations.

    build123d's `max_fillet` re-instantiates `self.__class__` internally, which
    crashes on primitive subclasses (`Box.__init__() missing 2 required
    positional arguments`) — a Box/Cylinder-typed part would make the probe
    blow up before it ever measured anything.
    """
    try:
        if type(p) is not Part and getattr(p, "wrapped", None) is not None:
            return Part(p.wrapped)
    except Exception:
        pass
    return p

def safe_fillet(part, edges, radius: float, *, factor: float = 0.9, optional: bool = False, label: str | None = None) -> Part:
    """Apply a fillet capped to `min(radius, max_fillet(edges) * factor)`.

    Use this instead of `fillet(edges, r)` when `r` may be larger than the
    geometry can support. Returns a new `Part`.

    Pass ``optional=True`` to make the rounding BEST-EFFORT: if it cannot be
    applied (empty selection, a radius the geometry can't support, a degenerate
    seam) the ORIGINAL part is returned unchanged with a one-line stderr note,
    instead of aborting the whole build. This is the safe way to add cosmetic /
    print-prep detail as the LAST step — a failed selector can never lose the
    rest of the model. Leave it False (default) for a load-bearing/functional
    radius you want a hard error on if it can't be made.
    """
    p = _as_part(part)
    try:
        edges = _ensure_shapelist(edges)
        _require_nonempty("safe_fillet(edges=…)", edges, "empty edge selection")

        # Fast path: try the requested radius directly. If it works, we avoid
        # the expensive max_fillet binary search (which can take 20 iterations).
        try:
            return fillet(edges, radius=radius)
        except Exception:
            pass  # Radius too large or topology issue; fall back to safe probe

        try:
            upper = _as_plain_part(p).max_fillet(list(edges), tolerance=0.1, max_iterations=20) * factor
        except Exception as exc:  # build123d raises generic Exception for degenerate edges
            context = _safe_op_context("safe_fillet", p, edges, radius, factor, label)
            raise SelectionError(
                f"safe_fillet(): max_fillet failed ({exc}).\n"
                f"  Debug: {context}\n"
                "  Common causes:\n"
                "  1. Selection includes BOTH inner and outer rim of a hollow wall — the "
                "two fillets collide. Pick only one rim, or use a radius < wall_thickness/2.\n"
                "  2. Selection includes a seam edge from a prior boolean (e.g. handle/body "
                "join). Fillet the bodies BEFORE fusing them.\n"
                "  3. A previously-added sub-part is only tangent to the body. Re-add it "
                "with safe_add(..., min_overlap >= 1.0, label='...').\n"
                "  4. This radius belongs on the OUTSIDE of a walled part, but the cavity "
                "already exists so only the wall is left to round. Round the solid OUTER shape "
                "at the full radius first, then hollow it once with safe_shell() — the matching "
                "inner radius (outer - wall) falls out of the offset and is never authored."
            ) from exc
        r = min(radius, upper)
        if r <= 0:
            context = _safe_op_context("safe_fillet", p, edges, radius, factor, label)
            raise SelectionError(f"safe_fillet(): computed radius {r} <= 0; edge set is too thin. {context}")
        if r < radius:
            # A silently shrunken radius reads as "R12 applied" while the part
            # carries R5.4 — surface the cap as a real diagnostic, not a hidden
            # precision loss (see `_note`: a print here gates nothing).
            _note(
                "fillet-capped",
                f"safe_fillet:{_label_context(label)} requested radius {radius} exceeds what "
                f"the geometry supports; capped to {round(r, 3)} (max_fillet*{factor}). If the drawing "
                f"requires the full radius, reshape the neighbourhood instead of accepting the cap. "
                f"On a part with a stated wall thickness this cap usually means the wall is supposed "
                f"to WRAP the feature: round the solid OUTER shape at the full radius, then hollow "
                f"once with safe_shell() — the inner radius is derived (outer - wall), never authored.",
                label,
            )
        return fillet(edges, radius=r)
    except Exception as exc:
        if optional:
            _note(
                "fillet-skipped",
                f"safe_fillet:{_label_context(label)} optional rounding skipped, part "
                f"returned unchanged — {exc}",
                label,
            )
            return p
        raise


def safe_chamfer(part, edges, distance: float, *, factor: float = 0.9, optional: bool = False, label: str | None = None) -> Part:
    """Apply a chamfer capped to `min(distance, max_fillet(edges) * factor)`.

    `max_fillet` is reused as a topology-safety probe — chamfers share the
    same degeneracy modes as fillets at the BREP level.

    Pass ``optional=True`` for BEST-EFFORT behaviour (see ``safe_fillet``): on any
    failure the original part is returned unchanged with a stderr note rather than
    aborting the build. Use it for cosmetic / print-prep chamfers added last.
    """
    def _run():
        p = _as_part(part)
        try:
            edges_ = _ensure_shapelist(edges)
            _require_nonempty("safe_chamfer(edges=…)", edges_, "empty edge selection")

            # Fast path: try the requested distance directly
            try:
                return chamfer(edges_, length=distance)
            except Exception:
                pass  # Distance too large or topology issue; fall back to safe probe

            try:
                upper = _as_plain_part(p).max_fillet(list(edges_), tolerance=0.1, max_iterations=20) * factor
            except Exception as exc:
                context = _safe_op_context("safe_chamfer", p, edges_, distance, factor, label)
                raise SelectionError(
                    f"safe_chamfer(): max_fillet probe failed ({exc}). "
                    "See safe_fillet() for common topological causes. "
                    f"Debug: {context}"
                ) from exc
            d = min(distance, upper)
            if d <= 0:
                context = _safe_op_context("safe_chamfer", p, edges_, distance, factor, label)
                raise SelectionError(f"safe_chamfer(): computed distance {d} <= 0. {context}")
            if d < distance:
                # Same visibility rule as safe_fillet: a capped distance must
                # leave a diagnostic, never a silent precision loss.
                _note(
                    "chamfer-capped",
                    f"safe_chamfer:{_label_context(label)} requested distance {distance} exceeds "
                    f"what the geometry supports; capped to {round(d, 3)} (max_fillet*{factor}).",
                    label,
                )
            return chamfer(edges_, length=d)
        except Exception as exc:
            if optional:
                _note(
                    "chamfer-skipped",
                    f"safe_chamfer:{_label_context(label)} optional chamfer skipped, part "
                    f"returned unchanged — {exc}",
                    label,
                )
                return p
            raise
    return _assert_intact(_run(), op="safe_chamfer", label=label, expect=None)


# --------------------------------------------------------------------------- #
# Safe booleans                                                               #
# --------------------------------------------------------------------------- #


class _Overlap:
    """bbox overlap along X/Y/Z, plus the derived minimum axis (the seam that
    limits whether two shapes truly interpenetrate). Plain class, computed once
    in ``__init__`` — no dataclass / @property (cadkit dialect: neither is
    allowed; the values are immutable in practice, callers never mutate dx/dy/dz)."""

    def __init__(self, dx: float, dy: float, dz: float):
        self.dx = dx
        self.dy = dy
        self.dz = dz
        self.min_axis = min(dx, dy, dz)
        values = {"X": dx, "Y": dy, "Z": dz}
        self.min_axis_name = min(values, key=values.get)


def _bbox_overlap(a, b) -> _Overlap:
    return _box_overlap(a.bounding_box(), b.bounding_box())


def _box_overlap(ba, bb) -> _Overlap:
    """`_bbox_overlap` over boxes already read. A pairwise loop reads each box
    ONCE and compares here: every `bounding_box()` is a K_Metrics call, and the
    kernel memo's query LRU cannot absorb n² re-reads cycling over n bodies."""
    return _Overlap(
        dx=min(ba.max.X, bb.max.X) - max(ba.min.X, bb.min.X),
        dy=min(ba.max.Y, bb.max.Y) - max(ba.min.Y, bb.min.Y),
        dz=min(ba.max.Z, bb.max.Z) - max(ba.min.Z, bb.min.Z),
    )


_SEAM_TOUCH_TOL = 1e-6
_SEAM_MIN_DEPTH = 0.02
_SEAM_REL_DEPTH = 0.02
_SAFE_ADD_MIN_OVERLAP = 1.0
_SAFE_CUT_MIN_THROUGH = 0.1


def _axis_span(bbox, axis):
    if axis == "X":
        return bbox.min.X, bbox.max.X
    if axis == "Y":
        return bbox.min.Y, bbox.max.Y
    return bbox.min.Z, bbox.max.Z


def _seam_target(shape, requested: float, default: float) -> float:
    """How deep this particular seam has to be.

    A flat 1.0 mm is scale-blind: it is a third of a 3 mm wall and nothing at
    all on a 2 m frame, and production's 0.8/0.9 mm "failures" were that
    blindness rather than bad geometry. Scale it off the feature's own smallest
    dimension, floored at OCCT-tolerance territory and capped at what the
    caller asked for. An EXPLICIT `min_overlap=`/`min_through=` is honoured as
    written — only the default is the engine's to choose.
    """
    if requested != default:
        return requested
    bb = shape.bounding_box()
    smallest = min(bb.max.X - bb.min.X, bb.max.Y - bb.min.Y, bb.max.Z - bb.min.Z)
    return max(_SEAM_MIN_DEPTH, min(requested, _SEAM_REL_DEPTH * smallest))


def _embed_direction(main_p, sub_p, axis) -> float:
    """Which way `sub` must travel to go DEEPER into `main` along `axis`.

    +1 / -1, or 0 when `sub` already spans `main` on this axis (nothing to
    deepen — that is a through feature, not a seam)."""
    m0, m1 = _axis_span(main_p.bounding_box(), axis)
    s0, s1 = _axis_span(sub_p.bounding_box(), axis)
    if s0 >= m1 - _SEAM_TOUCH_TOL:
        return -1.0
    if s1 <= m0 + _SEAM_TOUCH_TOL:
        return 1.0
    if s0 > m0:
        return -1.0
    if s1 < m1:
        return 1.0
    return 0.0


def _embed_into(main_p, sub_p, axis, depth: float):
    """`sub` grown `depth` mm deeper into `main`, as `(healed, refusal)`.

    `refusal` is "spill" when the added material would land outside `main`
    (the defect this guard exists for) and "not-applicable" when there is
    nothing to deepen along this axis.

    The proof and the repair are the same boolean: sweep `sub` along the mating
    axis, take what the sweep ADDED, and ask how much of it falls outside
    `main`. Nothing outside ⇒ the contact patch is fully supported (the sound
    case above) and the grown `sub` fuses to exactly the same outer shape.
    Anything outside ⇒ the seam is a partial overhang or a line/point contact,
    which is the case that really does break a later fillet, so the caller
    keeps its error.

    Costs two booleans and runs ONLY on the path that was about to raise —
    the deep-seam happy path is untouched (booleans are the engine's cost
    hotspot)."""
    if depth <= 0:
        return None, "not-applicable"
    direction = _embed_direction(main_p, sub_p, axis)
    if direction == 0.0:
        return None, "not-applicable"
    step = direction * depth
    offset = Pos(step, 0, 0) if axis == "X" else (Pos(0, step, 0) if axis == "Y" else Pos(0, 0, step))
    moved = sub_p.moved(offset)
    added = moved - sub_p
    added_volume = _volume_of(added)
    if added_volume <= 0:
        return None, "not-applicable"
    spill = added - main_p
    if _volume_of(spill) > max(1e-9, 1e-4 * added_volume):
        return None, "spill"
    return sub_p + moved, None


def _cut_through_axes(main_p, tool_p) -> list:
    ba, bt = main_p.bounding_box(), tool_p.bounding_box()
    out = []
    for axis in ("X", "Y", "Z"):
        m0, m1 = _axis_span(ba, axis)
        t0, t1 = _axis_span(bt, axis)
        if t0 <= m0 + _SEAM_TOUCH_TOL and t1 >= m1 - _SEAM_TOUCH_TOL:
            out.append(axis)
    return out


def safe_add(
    main,
    sub,
    *,
    min_overlap: float = 1.0,
    label: str | None = None,
    allow_multibody: bool = False,
) -> Part:
    """Add `sub` to `main`, enforcing >= `min_overlap` mm of interpenetration.

    A seam that is only tangent where the contact patch is NOT fully supported
    (a lug hanging off an edge, a cylinder resting line-to-face) makes BREP a
    later fillet cannot round. A flush seam that IS fully supported is sound —
    measured, not assumed; see the table above `_SEAM_TOUCH_TOL`.

    So a short seam is not refused on sight. When the parts already touch, the
    other two axes mate, and `sub` can be grown deeper into `main` with every
    bit of the added material landing INSIDE `main` (`_embed_into` proves it
    with a boolean), the engine grows it and records a `seam-embedded` note:
    the result is the same outer shape, and `sub`'s nominal outer face never
    moves. When the added material would spill outside — the unsupported
    contact that really is a defect — it raises as before. A GAP is never
    closed: reaching across one moves a dimensioned position, which is the
    author's call.

    `min_overlap` is the TARGET depth; left at its default the engine scales it
    to the feature (`_seam_target`), because 1.0 mm is a third of a 3 mm wall
    and nothing on a 2 m frame. Pass it explicitly to pin it. Pass `label` to name
    the feature in rebuild/tool errors.

    Pass ``allow_multibody=True`` when `main` is a legitimately multi-body part
    (an assembly body of several disjoint solids): the default guard requires
    the result to be one connected solid, which would reject such a `main`
    outright — instead only the added feature failing to connect (a floating
    add that grows the solid count) is caught.
    """
    main_p = _as_part(main)
    sub_p = _as_part(sub)
    overlap = _bbox_overlap(main_p, sub_p)
    target = _seam_target(sub_p, min_overlap, _SAFE_ADD_MIN_OVERLAP)
    if overlap.min_axis >= target:
        return _guard_join(
            main_p + sub_p, op="safe_add", label=label,
            allow_multibody=allow_multibody, base=main_p, tool=sub_p,
        )

    axis = overlap.min_axis_name
    axis_overlap = {"X": overlap.dx, "Y": overlap.dy, "Z": overlap.dz}
    others_mate = all(v >= target for k, v in axis_overlap.items() if k != axis)
    shortfall = target - overlap.min_axis

    # The seam is short. If the two already TOUCH and the other axes mate, the
    # edit this error used to ask for is one the engine can make and prove:
    # embed `sub` deeper and check the added material stayed inside `main`
    # (see _embed_into). A GAP is never closed — reaching across one moves a
    # dimensioned position, and that is the author's decision, not ours.
    refusal = None
    if others_mate and overlap.min_axis >= -_SEAM_TOUCH_TOL:
        healed, refusal = _embed_into(main_p, sub_p, axis, shortfall)
        if healed is not None:
            _note(
                "seam-embedded",
                f"safe_add:{_label_context(label)} seam along {axis} was "
                f"{overlap.min_axis:.3f} mm; `sub` was grown {shortfall:.3f} mm deeper into `main` "
                f"(the added material is entirely inside `main`, so the outer shape is unchanged). "
                f"Write the deeper mating dimension into model.py to make it explicit.",
                label,
            )
            return _guard_join(
                main_p + healed, op="safe_add", label=label,
                allow_multibody=allow_multibody, base=main_p, tool=sub_p,
            )

    if refusal == "spill":
        # Deepening cannot fix this one, so do not ask for it: the engine just
        # tried. The contact patch itself is the problem.
        hint = (
            f"`sub` touches `main` along {axis}, but the CONTACT PATCH IS NOT FULLY SUPPORTED — "
            f"the engine tried to embed `sub` {shortfall:.3f} mm deeper for you and the added "
            f"material would stick out of `main`. That is a feature hanging off an edge, or a "
            f"line/point contact (a cylinder resting on a face, two boxes meeting at a corner) — "
            f"no seam depth fixes it, and it is the join that really does leave BREP a later "
            f"fillet cannot round. Land sub's whole mating face ON `main` (move it inboard, or "
            f"widen `main` under it); if the overhang is the design, the two must still meet over "
            f"a real face, not an edge"
        )
    elif not others_mate:
        hint = (
            f"`sub` is short on more than one axis, so it is misplaced rather than merely "
            f"shallow — re-derive its position from `main`'s real dimensions (it needs "
            f">= {shortfall:.3f} mm more reach along {axis}, and the other short axes need fixing too)"
        )
    elif overlap.min_axis <= 0:
        # Ample on the other two axes but zero/negative here: the bodies only TOUCH
        # (or don't quite reach) along `axis` — a tangent seam with no shared volume.
        # This is the classic orthogonal-cylinder / face-flush case. The boolean has
        # nothing to fuse; lowering min_overlap will NOT help because there is no
        # interpenetration to keep. `sub` must actually grow into `main`.
        gap = -overlap.min_axis
        touch = "grazes (tangent, zero shared volume)" if gap == 0 else f"falls {gap:.3f} mm short of"
        hint = (
            f"`sub` {touch} `main` along {axis} — they line up on the other two axes but do "
            f"not interpenetrate here, so there is no volume to fuse. EMBED `sub` into `main`: "
            f"grow its mating dimension along {axis} so it reaches >= {target:.3f} mm INTO "
            f"`main` (move >= {shortfall:.3f} mm), keeping sub's nominal outer/exposed face where "
            f"the design puts it — do NOT shift a dimensioned position, and do NOT lower "
            f"min_overlap (a tangent join makes degenerate BREP that later fillets/rebuilds cannot recover)"
        )
    else:
        # They already interpenetrate along `axis`, just not deep enough.
        hint = (
            f"`sub` interpenetrates `main` by only {overlap.min_axis:.3f} mm along {axis}; deepen "
            f"the seam to >= {target:.3f} mm by growing sub's mating dimension into `main` "
            f"(>= {shortfall:.3f} mm more), keeping its nominal outer face where the design puts it"
        )
    raise SelectionError(
        f"safe_add():{_label_context(label)} bbox overlap is only {overlap.min_axis:.3f} mm "
        f"(dx={overlap.dx:.3f}, dy={overlap.dy:.3f}, dz={overlap.dz:.3f}); "
        f"limiting_axis={axis}; needs >= {target:.3f} mm. {hint}. "
        f"Debug: {_bbox_summary(main_p, 'main_bbox')}; {_bbox_summary(sub_p, 'sub_bbox')}"
    )


def safe_cut(main, tool, *, min_through: float = 0.1, optional: bool = False,
             label: str | None = None, allow_multibody: bool = False,
             allow_split: bool = False) -> Part:
    """Subtract `tool` from `main`, enforcing the cutter pokes through by
    `min_through` mm on every bbox axis that can carry a sliver.

    Catches a cutter that barely grazes the material — the result has a
    zero-thickness sliver that fillets and rebuilds can't recover from. An axis
    the cutter passes CLEAN THROUGH is not such an axis: its bbox overlap is
    `main`'s own thickness, so measuring against it made features thinner than
    the threshold uncuttable (`_cut_through_axes`). Like `safe_add`'s, the
    default threshold scales to the cutter (`_seam_target`); pass
    `min_through=` explicitly to pin it. Pass `label` to name the feature in
    rebuild/tool errors.

    Pass ``optional=True`` for a CONDITIONAL relief cut (e.g. a hinge's
    ``keep_out`` envelope): when the cutter doesn't reach `main` at all, the
    original part is returned unchanged with a one-line stderr note instead of
    raising — "already clear" is a success for such cuts. Leave it False
    (default) for a feature cut (hole/window/pocket) that MUST remove material.

    Pass ``allow_multibody=True`` when `main` is a legitimately multi-body part
    (an assembly body of several disjoint solids): the default guard requires
    the result to be one connected solid, which would reject such a `main`
    outright — instead only a cut that FRAGMENTS the body (raising the solid
    count) is caught.

    Pass ``allow_split=True`` when THIS CUT is meant to divide `main` into
    separate pieces — a split cut that divides a clamshell case or a two-piece
    print legitimately leaves two disjoint solids, and no placement makes
    that not so. This is a different statement from ``allow_multibody`` (which
    describes what `main` already IS, and still refuses a count increase), and
    it is the one to reach for when the split is the intent. The cut is then
    still checked for leaving a solid behind and for actually removing
    material — do not fall back to a bare ``-``, which checks nothing.
    """
    a, b = _as_part(main), _as_part(tool)
    overlap = _bbox_overlap(a, b)
    # An axis the cutter passes clean through carries no sliver risk, and its
    # bbox overlap is `main`'s own thickness — measuring the cutter with it
    # makes a thin feature uncuttable (see _cut_through_axes).
    through = _cut_through_axes(a, b)
    axis_overlap = {"X": overlap.dx, "Y": overlap.dy, "Z": overlap.dz}
    gated = {k: v for k, v in axis_overlap.items() if k not in through}
    penetration = min(gated.values()) if gated else overlap.min_axis
    target = _seam_target(b, min_through, _SAFE_CUT_MIN_THROUGH)
    if penetration < target:
        if optional:
            _note(
                "cut-skipped",
                f"safe_cut:{_label_context(label)} optional cutter does not reach "
                f"`main` (bbox penetration {penetration:.3f} mm < {target:.3f} mm); "
                "skipped — main returned unchanged.",
                label,
            )
            return a
        if overlap.min_axis < 0:
            raise SelectionError(
                f"safe_cut():{_label_context(label)} cutter does not intersect `main` "
                f"(nearest bbox gap {-overlap.min_axis:.3f} mm); move the cutter/part "
                f"{target - overlap.min_axis:.3f} mm closer, or pass optional=True "
                "if this cut is conditional (a relief that may legitimately clear). "
                f"Debug: {_bbox_summary(a, 'main_bbox')}; {_bbox_summary(b, 'tool_bbox')}"
            )
        raise SelectionError(
            f"safe_cut():{_label_context(label)} cutter only penetrates {penetration:.3f} mm "
            f"along {min(gated, key=gated.get) if gated else overlap.min_axis_name}; "
            f"extend it by >= {target - penetration:.3f} mm to avoid a zero-thickness sliver"
            + (f" (it already passes clean through on {', '.join(through)})" if through else "")
            + ". "
            f"Debug: {_bbox_summary(a, 'main_bbox')}; {_bbox_summary(b, 'tool_bbox')}"
        )
    return _guard_join(a - b, op="safe_cut", label=label, allow_multibody=allow_multibody, base=a, tool=b,
                       allow_split=allow_split)


def safe_shell(part, open_faces, thickness: float, *, label: str | None = None) -> Part:
    """Hollow `part` inward to a wall `thickness` mm thick, opening `open_faces`.

    THE way to build anything that carries a stated wall thickness — a moulded
    tray, a housing, a cover, a sheet-metal-style pressing. Build the OUTSIDE
    solid complete first (every outer radius, every recess the wall has to
    follow), then hollow it once here.

    Every INNER radius is then derived by the offset and must not be authored:
    an R25 outside bottom comes back R19 under a 6 mm wall, an R55 outside
    corner comes back R49, an R12 rounded slot comes back R6, and a clearance
    the wall wraps comes back one wall LARGER (an R15 tube pocket leaves an R21
    face inside). Two tells that you want this helper and are not using it: you
    are writing an inner radius that equals `outer -/+ thickness`, or you are
    building the cavity as a second solid to subtract. A hand-built cavity
    carries those radii only where you remembered them, and silently punches
    THROUGH the wall wherever an outer recess is deeper than `thickness` —
    nothing downstream re-checks that, because the part still builds, still
    measures right on every outside dimension, and still passes every check
    written against the drawing's callouts.

    `open_faces` are faces OF `part`, selected after the last outer feature
    (`part.faces().filter_by(Axis.Z).sort_by(Axis.Z)[-1]` is the open top of a
    tray); they become the mouth of the shell. A literal `[]` is a SEALED hollow
    — a float, a hollow ball: the same wall with no mouth. (A selection that
    came back empty is not that: it is refused, because a selector that matched
    nothing must not quietly seal the part.) `thickness` is the wall; a shell
    only ever hollows inward, so its sign is ignored — `-2` is the 2 mm wall
    build123d's own `offset(amount=-2)` would leave.

    ORDER: hollow BEFORE rounding edges that run into a face being opened (OCCT
    cannot offset a wall whose removed face already carries a blend), and cut
    what must pierce the finished wall — bolt holes, slots — AFTER.
    """
    p = _as_part(part)
    # `[]` written out is a sealed hollow on purpose; an empty selection is a selector that matched nothing.
    sealed = open_faces is None or (type(open_faces) in (list, tuple) and len(open_faces) == 0)
    faces = ShapeList() if sealed else _ensure_shapelist(open_faces)
    if not sealed:
        _require_nonempty(
            "safe_shell(open_faces=…)", faces,
            "name the face(s) the shell opens through — this selection matched none, and a shell with no "
            "mouth is a sealed void; when a sealed hollow IS the part, pass `[]` itself",
            p,
        )
    t = abs(float(thickness))
    if t == 0:
        raise SelectionError(
            f"safe_shell():{_label_context(label)} thickness is 0 — pass the wall thickness the drawing states."
        )
    box = p.bounding_box()
    span = min(box.size.X, box.size.Y, box.size.Z)
    if 2 * t >= span:
        raise SelectionError(
            f"safe_shell():{_label_context(label)} a {t:.3f} mm wall leaves no cavity: the part's "
            f"smallest overall dimension is {span:.3f} mm, so two walls already meet or overlap. "
            f"Either the wall was misread, or this solid is not the one meant to be hollowed. "
            f"Debug: {_bbox_summary(p, 'part_bbox')}"
        )
    try:
        hollowed = p - _offset_solid(p, amount=-t) if sealed else shell(p, list(faces), -t)
    except Exception as exc:
        raise TopologyError(
            f"safe_shell():{_label_context(label)} could not hollow this solid to a {t:.3f} mm "
            f"wall — {exc}. Two things to check, in this order: (1) ORDER — a fillet/chamfer that "
            f"already runs into one of the opened faces leaves the offset nothing to work with, so "
            f"shell first and round after; (2) the recess a wall has to follow belongs to the OUTER "
            f"solid, cut BEFORE this call, not carved out of the finished wall afterwards. "
            f"Debug: {_bbox_summary(p, 'part_bbox')}"
        ) from exc
    return _assert_intact(hollowed, op="safe_shell", label=label, expect=1, main=p)


def _union_member_report(items) -> str:
    """Name the member(s) whose joint is actually open, and by how much.

    "N disconnected solids" is true but unactionable on a 4-member part: it
    never says WHICH seam failed. Bbox-level pairwise probe (cheap, never
    raises) — a member whose BEST overlap against every other member is <= 0 is
    floating, or merely TANGENT. Tangency is the dominant authoring slip and the
    hardest to see in code, because a seam written as `-half_l + LUG_L` lands
    exactly on the neighbour's face and reads as correct.
    """
    try:
        best = []
        for i, p in enumerate(items):
            pair = None
            for j, q in enumerate(items):
                if i != j:
                    ov = _bbox_overlap(_as_part(p), _as_part(q)).min_axis
                    if pair is None or ov > pair[0]:
                        pair = (ov, j)
            best.append(pair)
        lines = []
        for i, pair in enumerate(best):
            if pair is not None and pair[0] <= 0:
                how = (
                    "only TOUCHES (tangent, zero shared volume)" if pair[0] == 0
                    else f"is {-pair[0]:.3f} mm CLEAR of"
                )
                lines.append(
                    f"member[{i}] {how} its nearest neighbour member[{pair[1]}] "
                    f"({_bbox_summary(items[i], 'bbox')})"
                )
    except Exception:
        return ""
    if not lines:
        return ""
    return (
        " Open joint(s): " + "; ".join(lines) +
        ". A seam sitting exactly ON a neighbour's face is NOT a connection — grow that member "
        "~0.5-1 mm INTO its neighbour, keeping its nominal outer face where the design puts it."
    )


def _collect_members(parts, *, op: str, label: str | None) -> list:
    """Flatten the ``*args`` bag both call shapes produce, dropping ``None``.

    ``f([a, b, c])`` and ``f(a, b, c)`` must behave identically, and a
    ``.solids()`` selection must count as the list form.
    """
    members = []
    for arg in parts:
        # An iterable argument is the list form (incl. a `.solids()` selection);
        # anything else is a single member.
        if isinstance(arg, (list, tuple, ShapeList)):
            members.extend(arg)
        else:
            members.append(arg)
    items = [p for p in members if p is not None]
    if not items:
        raise SelectionError(f"{op}():{_label_context(label)} no parts to {op.replace('safe_', '')}")
    return items


def _fuse_all(items):
    """Fuse a bag of members. Says NOTHING about connectivity — the caller asserts
    that (``safe_union`` demands one solid, ``group`` deliberately does not).

    BALANCED-TREE fuse — fuse pairs, then pairs of pairs, … instead of the naive
    ``a + b + c …`` which re-fuses (and the ``+`` op re-cleans) an ever-growing
    solid each step. On a big lattice/truss the boolean cost is the dominant
    build cost; keeping each fuse between similar-sized shapes (a balanced tree)
    measured ~2.2x faster than linear AND ~2x faster than a single all-at-once
    fuse on the real 80-member crane tower (27s -> 12.5s). Clean once at the end.
    Falls back to linear ``+`` if a fuse raises, so robustness/behavior on errors
    is unchanged.
    """
    if len(items) == 1:
        return _as_part(items[0])
    try:
        layer = [_as_part(p) for p in items]
        while len(layer) > 1:
            layer = [
                (layer[i].fuse(layer[i + 1]) if i + 1 < len(layer) else layer[i])
                for i in range(0, len(layer), 2)
            ]
        result = layer[0]
        try:
            result = result.clean()
        except Exception:
            pass
        return result
    except Exception:
        result = _as_part(items[0])
        for p in items[1:]:
            result = result + _as_part(p)
        return result


def _member_bbox(p):
    """(minX, minY, minZ, maxX, maxY, maxZ) of a member, or None if unreadable."""
    try:
        b = _as_part(p).bounding_box()
        return (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)
    except Exception:
        return None


def _boxes_touch(a, b, tol: float = 1e-6) -> bool:
    """True unless the two boxes are provably APART. Unreadable box -> True (fuse
    it, never silently leave a real joint unfused). Coincident faces count as
    touching, so a member seated exactly on its neighbour still fuses."""
    if a is None or b is None:
        return True
    for axis in range(3):
        if min(a[axis + 3], b[axis + 3]) < max(a[axis], b[axis]) - tol:
            return False
    return True


def _fuse_nary(items):
    """One BOP run over the whole bag: `first + Compound(rest)`. The dialect
    expands a Compound tool through get_top_level_shapes(), so this reaches the
    kernel as a single n-ary K_Fuse instead of len(items)-1 pairwise ones."""
    try:
        head = _as_part(items[0])
        result = head + Compound(children=[_as_part(p) for p in items[1:]])
        try:
            result = result.clean()
        except Exception:
            pass
        return result
    except Exception:
        return _fuse_all(items)


def _explode_solids(items):
    """Members flattened to their individual solids (a member that yields none —
    or refuses — stays whole, so nothing is ever dropped)."""
    out = []
    for p in items:
        try:
            pieces = list(_as_part(p).solids())
        except Exception:
            pieces = []
        out.extend(pieces if len(pieces) > 1 else [p])
    return out


def _fuse_clusters(items):
    items = _explode_solids(items)
    if len(items) < 2:
        return _fuse_all(items)
    boxes = [_member_bbox(p) for p in items]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if find(i) != find(j) and _boxes_touch(boxes[i], boxes[j]):
                parent[find(i)] = find(j)
    clusters = {}
    for i in range(len(items)):
        clusters.setdefault(find(i), []).append(items[i])
    if len(clusters) == 1:
        return _fuse_all(items)
    solids = []
    for members in clusters.values():
        fused = _fuse_all(members) if len(members) < 3 else _fuse_nary(members)
        try:
            solids.extend(fused.solids())
        except Exception:
            solids.append(fused)
    return Compound(children=solids)


def group(*parts, label: str | None = None) -> Part:
    """Fuse members into ONE BODY'S GEOMETRY without requiring them to connect.

    The `Body` this feeds is one APPEARANCE GROUP, not one part. Use it when the
    members are separated ON PURPOSE and what holds them together is material or
    colour rather than geometry — the rubber feet under a base, every
    decorative inlay, a set of glazing panes.

    WHY THIS EXISTS. `Appearance` hangs off a `Body`, so anything that needs its
    own colour has to be its own `Body`. That used to collide head-on
    with `safe_union`: colouring one material separately meant its own `Body`,
    and its pieces were genuinely disjoint solids — so `safe_union` rejected
    them and the run split them into FIVE bodies, then spent most of its rebuild
    budget cutting each one against the rest to keep `body-interference` quiet.
    Every bit of that was paid to get past a check that was asking the right
    question of the wrong thing.

    Nothing new is being unlocked downstream: a `Body` already accepts several
    disjoint solids, and `detectBodyInterference` skips a body against itself, so
    grouped members never clash with each other. They are still checked against
    every OTHER body. The only thing missing was a helper willing to produce one.

    THE LINE AGAINST `safe_union`, and it is not a soft one. `safe_union` is for
    a PART: its members are meant to touch, so a gap is a defect and it says so.
    `group` cannot tell a deliberate gap from a mistake, so it does not look —
    which means reaching for it because `safe_union` complained converts a real
    bug into a silently wrong model. If the members are supposed to be one
    connected thing, the gap is the finding; go fix the placement.

        base = safe_union(plate, column, rib, boss)        # one part — must connect
        feet = group(foot_fl, foot_fr, foot_rl, foot_rr)   # one colour — need not

    Ordering is irrelevant here as it is in `safe_union` — the whole bag fuses at
    once, and members that DO touch merge into a single solid on the way.
    """
    return _fuse_clusters(_collect_members(parts, op="group", label=label))


@_takes_cadquery
def safe_union(*parts, label: str | None = None) -> Part:
    """Fuse MANY overlapping members into one connected solid, order-independently.

    Both call shapes work: the canonical list form ``safe_union([a, b, c])`` and
    the loose form ``safe_union(a, b, c)`` — the latter is what everyone reaches
    for with two or three bodies. (``*args`` is a cadkit-mode-only dialect
    feature, spec §3.3; model.py still can't declare one.)

    safe_add() adds a single `sub` that must already touch `main`, so for a truss /
    lattice / frame it forces you to add members in a valid dependency order — a
    chord that only connects through the uprights has to go in AFTER them, which is
    easy to get wrong (add the two parallel chords first and the second one touches
    nothing -> SelectionError). safe_union() takes the WHOLE bag of members at once,
    fuses them, and validates only that the FINAL result is a single connected body,
    so the order you list them in does not matter. A member that connects only
    through a shared neighbour is fine — the fuse sees them all together.

    Build each member with real overlap at its joints (e.g.
    beam_between(a, b, r, overlap=r)). Raises if the fused result is still more than
    one solid — that is a genuine gap (some member reaches nothing), not an ordering
    artifact; fix that member's placement. (A design that is GENUINELY several
    separate parts belongs in separate ``Body(...)`` entries — do not wrap
    disconnected solids in a Compound to get past this check.)
    """
    items = _collect_members(parts, op="safe_union", label=label)
    result = _fuse_all(items)
    n = _solid_count(result)
    if n != 1:
        raise TopologyError(
            f"safe_union():{_label_context(label)} fused {len(items)} members but the result is "
            f"{n} disconnected solids, not one connected body. At least one member does not overlap "
            f"any other (even via a shared neighbour). Fix the placement: give each member real "
            f"overlap at its joints (e.g. beam_between(a, b, r, overlap=r), or grow it 0.5-1 mm INTO "
            f"its neighbour). Do NOT wrap the pieces in a Compound to silence this — that only hides "
            f"the gap. A design that is genuinely several separate parts belongs in separate "
            f"Body(...) entries of the Model."
            + _union_member_report(items)
        )
    return result


def _faces_on(shape, plane, tol: float = 1e-4):
    """The flat faces of `shape` lying on `plane` with their outside along its normal."""
    from build123d import GeomType
    n = plane.z_dir
    out = []
    for f in shape.faces():
        if f.geom_type != GeomType.PLANE:
            continue
        if f.normal_at(f.center()).dot(n) < 1 - 1e-6:
            continue
        if abs((f.center() - plane.origin).dot(n)) > tol:
            continue
        out.append(f)
    return out


@_takes_cadquery
def push_faces(shape, planes, by: float):
    """Move the flat faces of `shape` that lie on `planes` (a Plane or a list) `by` mm along each plane's normal —
    the way the face looks out of the part. `by` > 0 adds material (a plate thicker, a wall into its pocket), < 0 takes
    it off; 0 gives `shape` back untouched. Meant for faces whose neighbours stand square to them (a plate's top, a
    wall's inner side), so the sides simply run on.

        part = push_faces(part, Plane.XY.offset(5), by=THICKNESS - 5)
    """
    from build123d import extrude
    if by == 0:
        return shape
    planes = list(planes) if isinstance(planes, (list, tuple)) else [planes]
    faces = [f for p in planes for f in _faces_on(shape, p)]
    if not faces:
        raise ValueError(f"push_faces(): no flat face of the part lies on {planes[0]} facing its normal")
    prism = extrude(Compound(faces) if len(faces) > 1 else faces[0], amount=by)
    return (shape + prism if by > 0 else shape - prism).clean()


def _surface_key(f):
    """A face's surface as numbers that do not depend on its trim, for planes, cylinders and cones; None otherwise."""
    from build123d import GeomType
    if f.geom_type == GeomType.PLANE:
        n = f.normal_at(f.center())
        return ("plane", n, n.dot(f.center()))
    if f.geom_type in (GeomType.CYLINDER, GeomType.CONE):
        ax = f.axis_of_rotation
        if ax is None:
            return None
        d = ax.direction.normalized()
        foot = ax.position - d * ax.position.dot(d)
        q = f.position_at(0.5, 0.5)
        r = ((q - foot) - d * (q - foot).dot(d)).length
        return ("round", d, foot, r, (q - foot).dot(d))
    return None


def _same_surface(a, b, tol: float = 1e-6) -> bool:
    if a is None or b is None or a[0] != b[0]:
        return False
    if a[0] == "plane":
        return (a[1] - b[1]).length < 1e-7 and abs(a[2] - b[2]) < tol
    return a[1].cross(b[1]).length < 1e-7 and (a[2] - b[2]).length < tol and abs(a[3] - b[3]) < tol


def _surface_slot(k):
    """Where a surface's numbers file it: its kind and its place (a plane's distance, a round's radius) to the mm."""
    return k[0], round((k[2] if k[0] == "plane" else k[3]) * 1e3)


def _surface_index(keys):
    index = {}
    for k in keys:
        if k is not None:
            index.setdefault(_surface_slot(k), []).append(k)
    return index


def _in_surfaces(index, k) -> bool:
    kind, slot = _surface_slot(k)
    return any(_same_surface(k, o) for near in (slot - 1, slot, slot + 1) for o in index.get((kind, near), ()))


_DEFEATURE_WORK = 200_000


def _local_push():
    """This engine's own kernel pushing a face of a solid (occt-read local-ops): OCCT has no such operation, so OCP has
    no name to import it by — None on real build123d, where `move_faces` takes the route OCP offers."""
    import build123d
    return getattr(build123d, "_f3d_ocp_push_faces", None)


def _local_push_only():
    """Whether the host asked for the kernel's own push or nothing in this build (a click edit's first try of a way:
    the route past a refusal is seconds of defeaturing, tried only after every other way) — never on real build123d."""
    import build123d
    asked = getattr(build123d, "_f3d_ocp_push_local_only", None)
    return bool(asked()) if asked is not None else False


@_takes_cadquery
def move_faces(shape, planes, by: float, rounds=None):
    """Move the flat faces of `shape` on `planes` (a Plane or a list) `by` mm along each plane's normal (> 0 out of the
    part, < 0 into it), what stands round them following: the rounds along the faces' edges go with them at their
    radius, and so do the chamfers along their edges, at their width (round a rounded corner too, and a countersink in
    the face) — where `push_faces` would leave them behind under a step. A slope that leads to a face the move does not
    slide along (a drafted wall) stays where it is, and the moved face runs on — or is cut back — along it. `rounds`:
    those rounds' radii (one, or a list), for a kernel that cannot find them itself. 0 gives `shape` back untouched.

        part = move_faces(part, Plane.YZ.offset(10), by=THICKNESS - 20)
        part = move_faces(part, Plane.XY, by=THICKNESS - 2, rounds=3)
    """
    from build123d import Solid, extrude
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    if by == 0:
        return shape
    planes = list(planes) if isinstance(planes, (list, tuple)) else [planes]
    faces = [f for p in planes for f in _faces_on(shape, p)]
    if not faces:
        raise ValueError(f"move_faces(): no flat face of the part lies on {planes[0]} facing its normal")
    # the kernel's local push: the part's faces keep their places and only their geometry is found again (the moved
    # face's plane, the rounds rolled between their sides, each edge the meeting of its two faces) — or, where a face
    # would be squeezed out or a corner come apart, the rounds are taken off, a tool whose walls are the neighbours' own
    # surfaces is fused on or cut out, and the rounds are put back. What it refuses it says; the route below (a straight
    # prism fused on, OCCT's defeaturing to close what the prism left) then has its try at a push outwards.
    refused = None
    push = _local_push()
    if push is not None:
        try:
            return Solid(push(shape.wrapped, [f.wrapped for f in faces], float(by)))
        except Exception as e:
            refused = str(e)
    if by < 0:
        raise TopologyError("move_faces(): " + (refused or "a face moves into the part only on a kernel with a local push (push_faces takes material off straight)"))
    if refused is not None and _local_push_only():
        raise TopologyError(f"move_faces(): {refused}; the straight push was not asked for")
    if refused is None:
        return _move_faces_closed(shape, planes, faces, by, rounds)
    try:
        return _move_faces_closed(shape, planes, faces, by, rounds)
    except Exception as e:
        raise TopologyError(f"move_faces(): {refused}; and pushed straight with the gap closed over: {e}") from None


def _move_faces_closed(shape, planes, faces, by: float, rounds=None):
    """`move_faces` by what OCCT itself offers: the rounds named in `rounds` taken off (its defeaturing), a straight
    prism fused on, the prism's sides along neighbours that do not stand square closed over (defeaturing again), the
    rounds put back."""
    from build123d import Solid, extrude
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    spots = []
    if rounds is not None:
        radii = [float(r) for r in (rounds if isinstance(rounds, (list, tuple)) else [rounds])]
        shape, spots = _rounds_off(shape, faces, planes, radii)
        faces = [f for p in planes for f in _faces_on(shape, p)]
    own = shape.faces()
    keys = [_surface_key(f) for f in own]
    moved = [("plane", p.z_dir.normalized(), p.z_dir.normalized().dot(p.origin) + by) for p in planes]
    prism = extrude(Compound(faces) if len(faces) > 1 else faces[0], amount=by)
    grown = (shape + prism).clean()
    known = _surface_index(keys + moved)
    after = grown.faces()
    kept = set(own) & set(after)
    curved = None
    if any(_surface_key(f) is None for f in prism.faces()):
        curved = [(f.geom_type, f.area, f.center()) for f, k in zip(own, keys) if k is None and f not in kept]

    def side_to_close(f):
        if f in kept:
            return False
        kf = _surface_key(f)
        if kf is not None:
            return not _in_surfaces(known, kf)
        if curved is None:
            return False
        a, c = f.area, f.center()
        return not any(t == f.geom_type and abs(a - a0) <= 1e-6 * max(1.0, a0) and (c - c0).length <= 1e-6 for t, a0, c0 in curved)

    new = [f for f in after if side_to_close(f)]
    if new:
        algo = BRepAlgoAPI_Defeaturing()
        algo.SetShape(grown.wrapped)
        for f in new:
            algo.AddFaceToRemove(f.wrapped)
        algo.SetRunParallel(False)
        # OCCT can take a minute to find that a round beside the face does not run on to it: give up after a few
        # seconds' worth of its work (_DEFEATURE_WORK)
        if hasattr(algo, "SetWorkBudget"):
            algo.SetWorkBudget(_DEFEATURE_WORK)
        algo.Build()
        if not algo.IsDone():
            raise TopologyError(f"move_faces(): the faces round the moved one would not run on to it ({len(new)} to close)")
        grown = Solid(algo.Shape())
    return _rounds_on(grown, [p.offset(by) for p in planes], by, spots) if spots else grown


def _rounds_off(shape, faces, planes, radii, tol: float = 1e-6):
    """`shape` with the rounds along `faces` (flat, on `planes`) taken off: each cylinder next to one of them whose radius
    is one of `radii` and whose axis lies that far from the face's plane (tangent to it), and the tori that join such
    rounds round a corner — the faces round them running on until they meet (OCCT's defeaturing). With it, where each
    round goes back: `(radius, axis direction, the planes on its other side, its run along the axis)`."""
    from build123d import GeomType, Solid
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    flat = set()
    for f in faces:
        flat |= set(f.edges())
    on = [(p.z_dir.normalized(), p.z_dir.normalized().dot(p.origin)) for p in planes]
    found, spots = [], []
    for g in shape.faces():
        if g.geom_type != GeomType.CYLINDER or not (set(g.edges()) & flat):
            continue
        k = _surface_key(g)
        if k is None:
            continue
        _, d, foot, r, _ = k
        hit = next((x for x in radii if abs(x - r) <= tol * max(1.0, x) + 1e-7), None)
        if hit is None:
            continue
        side = next((i for i, (n, off) in enumerate(on) if abs(d.dot(n)) <= 1e-7 and abs(abs(n.dot(foot) - off) - r) <= 1e-6 * max(1.0, r) + 1e-7), None)
        if side is None:
            continue
        # the round's other face: a plane along the axis, tangent to it (not the flat face's own plane)
        n0, off0 = on[side]
        mates = []
        for w in shape.faces():
            kw = _surface_key(w)
            if kw is None or kw[0] != "plane" or not (set(w.edges()) & set(g.edges())):
                continue
            nw, offw = kw[1], kw[2]
            if abs(nw.dot(d)) > 1e-7 or abs(abs(nw.dot(foot) - offw) - r) > 1e-6 * max(1.0, r) + 1e-7:
                continue
            if (nw - n0).length < 1e-7 and abs(offw - off0) < 1e-6:
                continue
            mates.append((nw, offw))
        if not mates:
            raise ValueError("move_faces(rounds=…): a round along the faces does not meet a flat face on its other side")
        box = g.bounding_box()
        ends = [Vector(x, y, z).dot(d) for x in (box.min.X, box.max.X) for y in (box.min.Y, box.max.Y) for z in (box.min.Z, box.max.Z)]
        found.append(g)
        spots.append((hit, d, mates, (min(ends), max(ends))))
    if not found:
        raise ValueError(f"move_faces(rounds={radii}): no round of that radius runs along the faces")
    round_edges = set()
    for g in found:
        round_edges |= set(g.edges())
    corners = [g for g in shape.faces() if g.geom_type == GeomType.TORUS and (set(g.edges()) & flat) and (set(g.edges()) & round_edges)]
    gone = found + corners
    algo = BRepAlgoAPI_Defeaturing()
    algo.SetShape(shape.wrapped)
    for g in gone:
        algo.AddFaceToRemove(g.wrapped)
    algo.SetRunParallel(False)
    if hasattr(algo, "SetWorkBudget"):
        algo.SetWorkBudget(_DEFEATURE_WORK)
    algo.Build()
    if not algo.IsDone():
        raise TopologyError(f"move_faces(): the {len(gone)} rounds along the faces would not come off")
    out = Solid(algo.Shape())
    keys = [_surface_key(g) for g in found]
    if any(_same_surface(kf, k) for kf in map(_surface_key, out.faces()) for k in keys):
        raise TopologyError("move_faces(): a round along the faces stayed on (the faces round it do not run on to meet)")
    return out, spots


def _rounds_on(shape, planes, by: float, spots):
    """`shape` with the edges its flat faces on `planes` (moved `by`) left where `spots` were rounded again: for each
    round, the straight edges of those faces along its axis, within its run, on the plane the round met on its other
    side (the corner the two now meet in) — each at its radius."""
    from build123d import GeomType, ShapeList
    done = 0
    for r in sorted({x[0] for x in spots}):
        mine = [x for x in spots if x[0] == r]
        faces = [f for p in planes for f in _faces_on(shape, p)]
        want = []
        for f in faces:
            for e in f.edges():
                if e.geom_type != GeomType.LINE or e in want:
                    continue
                m, t = e.position_at(0.5), e.tangent_at(0.5)
                for _, d, mates, (a0, a1) in mine:
                    if t.cross(d).length > 1e-7 or not a0 - 1e-6 <= m.dot(d) <= a1 + 1e-6:
                        continue
                    if any(abs(nw.dot(m) - offw) <= 1e-6 * max(1.0, abs(offw)) + 1e-6 for nw, offw in mates):
                        want.append(e)
                        break
        edges = [e for e in shape.edges() if e in want]
        if not edges:
            continue
        shape = fillet(ShapeList(edges), radius=r)
        done += 1
    if not done:
        raise TopologyError("move_faces(): no edge left where the rounds were")
    return shape


@_takes_cadquery
def stretch(shape, axis, spans, by: float):
    """Make `shape` longer (`by` > 0) or shorter along `axis` the way a person draws it longer: only where it is plain.
    `spans` are the stretches along the axis (distances from its origin, `(lo, hi)`) where the part's section stays the
    same — no hole, boss or slope starts or ends there. With one span the part grows about it, each end moving by/2;
    with two (one near each end) what lies between them stays put and each end moves by/2. Growing copies the plain
    section on, shrinking takes it out (at most the span's length per span). 0 gives `shape` back untouched. A span
    `(c, c)` is a cut where the faces across run along the axis (a round cut through its axis): growing draws the section
    there out, as the round's tangent; it cannot get shorter there.

        part = stretch(part, Axis.X, spans=[(-25, -10), (10, 25)], by=LENGTH - 80)
    """
    if by == 0:
        return shape
    spans = [tuple(sorted(s)) for s in spans]
    if len(spans) == 1:
        lo, hi = spans[0]
        half = by / 2
        shape = _grow(shape, axis, lo, hi, half, 1)
        return _grow(shape, axis, lo, hi + half, half, -1)
    if len(spans) != 2:
        raise ValueError("stretch(spans=...): one span, or two")
    (lo1, hi1), (lo2, hi2) = sorted(spans)
    shape = _grow(shape, axis, lo2, hi2, by / 2, 1)
    return _grow(shape, axis, lo1, hi1, by / 2, -1)


@_takes_cadquery
def respace(shape, axis, spans, weights, by: float):
    """Change the plain `spans` along `axis` (`(lo, hi)` distances from its origin, as `stretch` takes them) each by
    `weight * by` mm — longer above 0, shorter below — everything past a span moving with it, so the part keeps its
    length when the weights add up to 0: holes 40 apart made 35 apart by taking 5 out between them and putting 2.5 back
    outside each, their own faces untouched. 0 gives `shape` back.

        part = respace(part, Axis.X, spans=[(-40, -30), (-10, 10), (30, 40)], weights=[0.5, -1, 0.5], by=40 - SPACING)
    """
    if by == 0:
        return shape
    pairs = sorted(((tuple(sorted(sp)), w) for sp, w in zip(spans, weights)), key=lambda x: -x[0][0])
    for (lo, hi), w in pairs:
        g = w * by
        if g != 0:
            shape = _grow(shape, axis, lo, hi, g, 1)
    return shape


def drill(radius: float, depth: float = None, *, counter_bore_radius: float = None, counter_bore_depth: float = None,
          counter_sink_radius: float = None, counter_sink_angle: float = 82, chamfer: float = None,
          chamfer_angle: float = 90, exit_chamfer: float = None, exit_angle: float = 90, tip_angle: float = None):
    """A hole as it is drilled, at each of the builder's locations — bd's Hole / CounterBoreHole / CounterSinkHole
    (into the part along -Z, `depth=None` through it) and what they leave out:

    - `chamfer`: the entry rim chamfered this far out from the bore (the counterbore's rim when there is one),
      `chamfer_angle` its included angle (90: 45°);
    - `exit_chamfer`: the rim where a through hole comes out, `depth` mm down (give `depth`: how far it runs);
    - `tip_angle`: a blind hole ending in a drill point (118 for a twist drill), `depth` to where the point starts;
    - `counter_sink_radius` with a counterbore: a countersink in the counterbore's floor.

        with Locations((10, 0, 5)):
            drill(3.4 / 2, chamfer=0.5)
            drill(3.4 / 2, depth=8, exit_chamfer=0.4)
            drill(3.4 / 2, counter_bore_radius=3, counter_bore_depth=3.2, chamfer=0.4)
    """
    from math import radians, tan
    from build123d import Align, Cone, CounterBoreHole, CounterSinkHole, Hole, Locations, Mode
    if (exit_chamfer or tip_angle) and depth is None:
        raise ValueError("drill(): exit_chamfer= and tip_angle= need depth= — how far the hole runs")
    if exit_chamfer and tip_angle:
        raise ValueError("drill(): a hole with a drill point does not come out; give exit_chamfer= or tip_angle=")
    bored = counter_bore_radius is not None
    if bored:
        if counter_bore_depth is None:
            raise ValueError("drill(counter_bore_radius=...): give counter_bore_depth= too")
        CounterBoreHole(radius, counter_bore_radius, counter_bore_depth, depth)
    elif counter_sink_radius is not None:
        if chamfer:
            raise ValueError("drill(): a countersink is the entry's chamfer already; give one of counter_sink_radius= or chamfer=")
        CounterSinkHole(radius, counter_sink_radius, depth, counter_sink_angle)
    else:
        Hole(radius, depth)

    def cone(r0, r1, h, z0):
        with Locations((0, 0, z0)):
            Cone(r0, r1, h, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)

    def into_bore(h, bore):
        return max(0.0, min(h / 2, float("inf") if bore is None else (bore - h) / 2))

    if bored and counter_sink_radius is not None:
        t = tan(radians(counter_sink_angle) / 2)
        rb = radius / 2
        h = (counter_sink_radius - rb) / t
        cone(rb, counter_sink_radius, h, -counter_bore_depth - h)
    if chamfer:
        t = tan(radians(chamfer_angle) / 2)
        h = chamfer / t
        rim = counter_bore_radius if bored else radius
        down = into_bore(h, counter_bore_depth if bored else depth)
        cone(rim - down * t, rim + chamfer + chamfer * t, h + down + chamfer, -h - down)
    if exit_chamfer:
        t = tan(radians(exit_angle) / 2)
        h = exit_chamfer / t
        up = into_bore(h, depth - (counter_bore_depth if bored else 0))
        cone(radius + exit_chamfer + exit_chamfer * t, radius - up * t, h + up + exit_chamfer, -depth - exit_chamfer)
    if tip_angle:
        h = radius / tan(radians(tip_angle) / 2)
        cone(0, radius, h, -depth - h)


def plug_holes(shape, plane, at, steps):
    """Fill holes of `shape` with plugs: at each point `at` (`(x, y)` on `plane`) a stack of cylinders running into the
    part from the plane against its normal, `steps` top down as `(radius, depth)` — a counterbored hole is its bore
    then its hole. For holes whose entry lies square to the axis; `fill_holes` closes the rest. Each plug is meant a
    little wider than its hole, so its wall lies in the material round the hole and none on the hole's own wall.

        part = plug_holes(part, Plane.XY.offset(5), at=[(10, 5), (30, 5)], steps=[(3.01, 3), (1.71, 2)])
    """
    from build123d import BuildPart, BuildSketch, Circle, Locations, add, extrude
    if not at or not steps:
        return shape
    with BuildPart() as plugged:
        add(shape)
        down = 0.0
        for r, depth in steps:
            with BuildSketch(plane.offset(-down)):
                with Locations(*at):
                    Circle(r)
            extrude(amount=-depth)
            down += depth
    return plugged.part


@_takes_cadquery
def fill_holes(shape, plane, at):
    """Close the holes of `shape` whose axes run along `plane`'s normal through the points `at` (`(x, y)` on the
    plane), as if they were never drilled: their faces come off and the faces around run on over the gap (OCCT's
    defeaturing) — for a hole on a slanted or curved face, which no plug fills. A hole is the concave cylinders and
    cones on that line and the flat rings between them, connected to the one whose centre is nearest the point.

        part = fill_holes(part, Plane.XY.offset(8), at=[(10, 5), (30, 5)])
    """
    from build123d import GeomType, Solid
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    parallel, line = 1e-6, 1e-3
    n = plane.z_dir.normalized()
    faces = list(shape.faces())
    planes = [g for g in faces if g.geom_type == GeomType.PLANE and g.normal_at().cross(n).length < parallel]
    remove = []
    for x, y in at:
        p = plane.from_local_coords((x, y))

        def on_line(f):
            if f.geom_type not in (GeomType.CYLINDER, GeomType.CONE):
                return False
            axis = f.axis_of_rotation
            if axis is None or axis.direction.normalized().cross(n).length >= parallel:
                return False
            w = axis.position - p
            if (w - n * w.dot(n)).length >= line:
                return False
            # concave: its normal looks at the axis
            q = f.position_at(0.5, 0.5)
            return f.normal_at(q).dot(p + n * (q - p).dot(n) - q) > 0

        bores = [f for f in faces if on_line(f)]
        if not bores:
            raise ValueError(f"fill_holes(): no hole runs along the plane's normal through ({x}, {y})")
        edges = {}
        for f in bores:
            edges[f] = set(f.edges())
        bore_edges = set().union(*edges.values())
        for g in planes:
            ge = set(g.edges())
            if ge and ge <= bore_edges:
                edges[g] = ge
        seed = min(bores, key=lambda f: abs((f.center() - p).dot(n)))
        seen, queue = [seed], [seed]
        while queue:
            f = queue.pop()
            for g, ge in edges.items():
                if g not in seen and ge & edges[f]:
                    seen.append(g)
                    queue.append(g)
        remove.extend(f for f in seen if f not in remove)
    algo = BRepAlgoAPI_Defeaturing()
    algo.SetShape(shape.wrapped)
    for f in remove:
        algo.AddFaceToRemove(f.wrapped)
    algo.SetRunParallel(False)
    algo.Build()
    if not algo.IsDone():
        raise TopologyError(f"fill_holes(): the {len(remove)} faces of those holes would not come off")
    return Solid(algo.Shape())


class Bore:
    """A round hole of a part as the click edit reads it off its faces: `at` a point on its axis,
    `axis` the way into the part, and its profile down the axis, `(a0, a1, r0, r1)` each — from a0 to a1 mm along the
    axis from `at` the radius runs r0 → r1: a bore (`(a0, a1, r)` for r0 = r1), a chamfer, a countersink, a drill
    point (a cone to 0). Where the hole opens onto the part's outside the profile runs on past the face, so a cut
    along it leaves no skin there. Not named Hole: that is build123d's, which converted model.py drill with — one
    import of it here would shadow theirs.

        H1 = Bore((10, 5, 8), (0, 0, -1), [(-1, 6, 1.7), (6, 7, 1.7, 0)])
    """

    def __init__(self, at, axis, profile, inside=None):
        self.at = Vector(*at)
        self.axis = Vector(*axis).normalized()
        self.profile = [tuple(float(x) for x in (s if len(s) == 4 else (s[0], s[1], s[2], s[2]))) for s in profile]
        if not self.profile:
            raise ValueError("Bore(): the profile is empty")
        # where the hole itself runs, without what the profile runs on past its open ends: what a plug fills
        self.inside = tuple(float(x) for x in inside) if inside else None

    def moved(self, by):
        return Bore(tuple(self.at + Vector(*by)), tuple(self.axis), self.profile, self.inside)

    def tool(self, by: float = 0.0, rings: float = None):
        """The hole's hollow as one solid, each radius `by` mm more — or, with `rings`, the runs wider than the hole
        itself (a counterbore, its chamfer) `rings` mm more. A cone that closes to a point (a drill point) runs on until
        it closes again, deeper for a wider hole; a part of the profile that `by` closes is left out."""
        from build123d import Align, Cone, Cylinder, Plane
        pieces = []
        narrow = min(min(s[2], s[3]) for s in self.profile if max(s[2], s[3]) > 1e-9)
        whole_by = by
        for a0, a1, r0, r1 in self.profile:
            if a1 - a0 <= 1e-9:
                continue
            by = whole_by if rings is None or min(r0, r1) <= narrow + 1e-6 else rings
            s = (r1 - r0) / (a1 - a0)
            rad = lambda a: r0 + by + s * (a - a0)
            # an end where the cone closes to a point moves to where the new radius closes
            if abs(s) > 1e-12 and r1 <= 1e-9:
                a1 = a0 - (r0 + by) / s
            elif abs(s) > 1e-12 and r0 <= 1e-9:
                a0 = a1 - (r1 + by) / s
            # clip to where the radius is positive
            lo, hi = a0, a1
            if rad(lo) < 0 and rad(hi) < 0:
                continue
            if abs(s) > 1e-12:
                z = a0 - (r0 + by) / s
                if rad(lo) < 0:
                    lo = z
                if rad(hi) < 0:
                    hi = z
            if hi - lo <= 1e-9:
                continue
            plane = Plane(origin=self.at + self.axis * lo, z_dir=self.axis)
            align = (Align.CENTER, Align.CENTER, Align.MIN)
            ra, rb = max(rad(lo), 0.0), max(rad(hi), 0.0)
            if abs(ra - rb) <= 1e-9:
                pieces.append(plane.location * Cylinder(ra, hi - lo, align=align))
            else:
                pieces.append(plane.location * Cone(ra, rb, hi - lo, align=align))
        if not pieces:
            raise ValueError(f"Bore.tool(by={by:g}): nothing of the hole is left")
        out = pieces[0]
        for p in pieces[1:]:
            out = out + p
        return out

    def plug(self):
        """The hole's hollow where the hole itself runs (`inside`): fused into the part, the hole is gone — exactly, where
        its ends are flat across the axis."""
        from build123d import Align, Box, Plane
        if not self.inside:
            raise ValueError("Bore.plug(): this hole does not say where it runs (inside=)")
        lo, hi = self.inside
        r = max(max(s[2], s[3]) for s in self.profile) * 2 + 1
        slab = Plane(origin=self.at + self.axis * lo, z_dir=self.axis).location * Box(2 * r, 2 * r, hi - lo, align=(Align.CENTER, Align.CENTER, Align.MIN))
        return self.tool() & slab


def _holes_list(holes):
    return list(holes) if isinstance(holes, (list, tuple)) else [holes]


def _hole_faces(shape, hole, line: float = 1e-3, parallel: float = 1e-6):
    """The faces of `hole` on `shape`: the concave cylinders and cones on its axis line within its profile's run, and
    the flat rings square to the axis whose edges are all theirs (a counterbore's floor, a blind hole's bottom)."""
    from build123d import GeomType
    o, d = hole.at, hole.axis
    lo = min(s[0] for s in hole.profile) - line
    hi = max(s[1] for s in hole.profile) + line
    faces = list(shape.faces())
    picked = []
    for f in faces:
        if f.geom_type not in (GeomType.CYLINDER, GeomType.CONE):
            continue
        ax = f.axis_of_rotation
        if ax is None or ax.direction.normalized().cross(d).length >= parallel:
            continue
        w = ax.position - o
        if (w - d * w.dot(d)).length >= line:
            continue
        q = f.position_at(0.5, 0.5)
        a = (q - o).dot(d)
        if a < lo or a > hi:
            continue
        foot = o + d * a
        if f.normal_at(q).dot(foot - q) <= 0:
            continue
        picked.append(f)
    if not picked:
        return []
    edges = set()
    for f in picked:
        edges |= set(f.edges())
    for g in faces:
        if g.geom_type != GeomType.PLANE or g.normal_at().cross(d).length >= parallel:
            continue
        ge = set(g.edges())
        if ge and ge <= edges:
            picked.append(g)
    return picked


def _fill_holes_of(shape, holes, op: str):
    """`shape` with `holes` closed as if never drilled (OCCT's defeaturing, as fill_holes)."""
    from build123d import Solid
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    remove = []
    for h in holes:
        fs = _hole_faces(shape, h)
        if not fs:
            raise ValueError(f"{op}(): no hole of the part runs along {tuple(h.axis)} through {tuple(h.at)}")
        remove.extend(f for f in fs if f not in remove)
    algo = BRepAlgoAPI_Defeaturing()
    algo.SetShape(shape.wrapped)
    for f in remove:
        algo.AddFaceToRemove(f.wrapped)
    algo.SetRunParallel(False)
    algo.Build()
    if not algo.IsDone():
        raise TopologyError(f"{op}(): the {len(remove)} faces of those holes would not come off")
    out = Solid(algo.Shape())
    # OCCT hands the solid back as it was when it cannot close a hole (a warning, not an error): drilling next to it
    # would join the two into a slot. Those holes are plugged instead — their own hollow fused back in
    left = [h for h in holes if _hole_faces(out, h)]
    if left and all(h.inside for h in left):
        plugs = [h.plug() for h in left]
        whole = plugs[0]
        for p in plugs[1:]:
            whole = whole + p
        out = out + whole
        left = [h for h in left if _hole_faces(out, h)]
    if left:
        raise TopologyError(f"{op}(): {len(left)} of the holes would not close (the faces round them do not run on over the gap)")
    return out


def _local_resolve():
    """This engine's own kernel changing faces of a solid in place (occt-read local-ops): a hole moved whole or made
    wider about its axis, the rest of the solid re-solved round it — the rounds on its rim rolled with it, every edge
    where its faces now meet, no boolean. None on real build123d (OCCT has no such operation, OCP no name for it): the
    hole edits then drill and fill with booleans."""
    import build123d
    return getattr(build123d, "_f3d_ocp_resolve_faces", None)


def _resolved(shape, groups):
    """`shape` with `groups` re-solved by the kernel — a Solid, or the kernel's reason it cannot (a str): a face squeezed
    out, a hole run into another part of the solid, or no such kernel."""
    from build123d import Solid
    resolve = _local_resolve()
    if resolve is None:
        return "no local kernel"
    try:
        return Solid(resolve(shape.wrapped, groups))
    except Exception as e:
        return str(e)


def _round_faces(shape, hole):
    """The faces of `hole` turned round its axis (its bores, counterbores, chamfers, countersinks, drill point), each
    with the least radius it has — a counterbore's runs are wider than the hole itself."""
    from build123d import GeomType
    o, d = hole.at, hole.axis
    out = []
    for f in _hole_faces(shape, hole):
        if f.geom_type not in (GeomType.CYLINDER, GeomType.CONE):
            continue
        least = min(((v - o) - d * (v - o).dot(d)).length for v in (Vector(x.X, x.Y, x.Z) for x in f.vertices()))
        out.append((f, f.radius if f.geom_type == GeomType.CYLINDER else least))
    return out


def _cut_tools(shape, tools):
    out = tools[0]
    for t in tools[1:]:
        out = out + t
    return shape - out


@_takes_cadquery
def widen_holes(shape, holes, by: float, rings: float = None):
    """Each of `holes` (a Bore or a list) `by` mm wider all round — its bore, counterbore and countersink each, every
    depth as it was: a ⌀3.4 hole with by=0.5 is a ⌀4.4 one, its counterbore 1 mm wider too. `rings`: the counterbore
    (every run wider than the hole itself) that much wider instead — less where the wall round it is thin. 0 gives
    `shape` back; below 0 the holes are filled first and drilled narrower.

        part = widen_holes(part, [H1, H2], by=(HOLE_D - 3.4) / 2)
        part = widen_holes(part, [H1, H2], by=(HOLE_D - 3.4) / 2, rings=(HOLE_D - 3.4) / 4)
    """
    holes = _holes_list(holes)
    if by == 0 or not holes:
        return shape
    # the hole's own faces made wider in place: its bore, counterbore, chamfer each `by` (the runs wider than the hole
    # `rings`) more about its axis, the floors and the faces round it meeting them anew — exact, whatever surface the
    # hole opens onto. Where the kernel refuses (the hole runs into another part of the solid), the boolean below
    groups = []
    for h in holes:
        faces = _round_faces(shape, h)
        if not faces:
            raise ValueError(f"widen_holes(): no hole of the part runs along {tuple(h.axis)} through {tuple(h.at)}")
        narrow = min(min(s[2], s[3]) for s in h.profile if max(s[2], s[3]) > 1e-9)
        for amount in {by, by if rings is None else rings}:
            mine = [f.wrapped for f, r in faces if (by if rings is None or r <= narrow + 1e-6 else rings) == amount]
            if mine and amount != 0:
                groups.append(("widen", mine, (*h.at, *h.axis, float(amount))))
    if groups:
        done = _resolved(shape, groups)
        if not isinstance(done, str):
            return done
    if by < 0:
        shape = _fill_holes_of(shape, holes, "widen_holes")
    return _cut_tools(shape, [h.tool(by, rings) for h in holes])


@_takes_cadquery
def move_holes(shape, holes, by):
    """Each of `holes` moved — `by` one vector `(x, y, z)` for all, or a list of one per hole: filled where it was
    (its faces off and the faces round it run on over the gap) and drilled again where it goes by its own profile.

        part = move_holes(part, [H1, H2], by=(0, OFFSET - 12, 0))
    """
    holes = _holes_list(holes)
    one = isinstance(by, Vector) or (isinstance(by, (list, tuple)) and len(by) == 3 and all(isinstance(x, (int, float)) for x in by))
    moves = [Vector(*by)] * len(holes) if one else [Vector(*m) for m in by]
    if len(moves) != len(holes):
        raise ValueError(f"move_holes(): {len(holes)} holes, {len(moves)} moves")
    pairs = [(h, m) for h, m in zip(holes, moves) if m.length > 1e-12]
    if not pairs:
        return shape
    # each hole's faces moved whole and the faces round it re-solved (the rounds on its rim go along); where the kernel
    # refuses — a hole run into another or over an edge — filled and drilled again with booleans
    groups = [("shift", [f.wrapped for f in _hole_faces(shape, h)], tuple(m)) for h, m in pairs]
    done = _resolved(shape, groups) if all(g[1] for g in groups) else "a hole has no faces on the part"
    if not isinstance(done, str):
        return done
    try:
        filled = _fill_holes_of(shape, [h for h, _ in pairs], "move_holes")
    except TopologyError as e:
        raise TopologyError(f"{e}; moved whole, refused: {done}") from None
    return _cut_tools(filled, [h.moved(m).tool() for h, m in pairs])


@_takes_cadquery
def space_holes(shape, holes, along, spacing: float, was: float):
    """`holes` spread along `along` (an Axis through their middle) from `was` mm apart to `spacing`: each moves along
    it in proportion to how far it is from the middle, so a pattern keeps its middle and its shape.

        part = space_holes(part, [H1, H2], along=Axis((30, 0, 4), (1, 0, 0)), spacing=SPACING, was=40)
    """
    holes = _holes_list(holes)
    if spacing == was:
        return shape
    if was <= 0:
        raise ValueError("space_holes(was=...): the spacing the holes have, above 0")
    o, d = along.position, along.direction.normalized()
    f = spacing / was - 1
    return move_holes(shape, holes, [d * ((h.at - o).dot(d) * f) for h in holes])


@_takes_cadquery
def copy_holes(shape, holes, step, times: int, centered=None):
    """`holes` drilled again `times` more times, each `step` `(x, y, z)` on from the one before — a row of holes one
    longer, a grid a column wider (`holes` its last column). Below 0, that many of the last are filled. 0 gives
    `shape` back. `centered`: the whole array (a list of Holes, `holes` among them) first moves back half the growth,
    so it stays about its middle.

        part = copy_holes(part, [H4], step=(10, 0, 0), times=HOLE_N - 4)
        part = copy_holes(part, [H4], step=(10, 0, 0), times=HOLE_N - 4, centered=[H1, H2, H3, H4])
    """
    holes = _holes_list(holes)
    times = int(round(times))
    if times == 0 or not holes:
        return shape
    s = Vector(*step)
    if centered:
        shift = s * (-times / 2)
        shape = move_holes(shape, _holes_list(centered), shift)
        holes = [h.moved(shift) for h in holes]
    if times < 0:
        return _fill_holes_of(shape, [h.moved(s * -k) for h in holes for k in range(0, -times)], "copy_holes")
    return _cut_tools(shape, [h.moved(s * k).tool() for h in holes for k in range(1, times + 1)])


@_takes_cadquery
def ring_holes(shape, holes, centre, axis, count: int, was: int):
    """A bolt circle of `holes` (the circle's holes, the first where the circle starts) made `count` holes round the
    same circle from `was`: every hole filled, then the first drilled again `count` times at equal turns about the axis
    through `centre` along `axis`, starting where it was. `count == was` gives `shape` back.

        part = ring_holes(part, [H1, H2, H3, H4], centre=(0, 0, 5), axis=(0, 0, 1), count=HOLE_N, was=4)
    """
    from math import cos, pi, sin
    holes = _holes_list(holes)
    count = int(round(count))
    if count == was or not holes:
        return shape
    if count < 1:
        raise ValueError("ring_holes(count=...): at least one hole")
    c, k = Vector(*centre), Vector(*axis).normalized()

    def turn(v, a):
        # Rodrigues: v turned by a about k
        return v * cos(a) + k.cross(v) * sin(a) + k * (k.dot(v) * (1 - cos(a)))

    first = holes[0]
    slot = lambda i: c + turn(first.at - c, 2 * pi * i / count)
    # holes along the circle's axis: those kept are moved whole to their new turns (round its own axis a hole is the
    # same at any turn), the ones too many filled first and the ones missing drilled after
    if all(h.axis.cross(k).length < 1e-9 for h in holes):
        keep = min(count, len(holes))
        try:
            part = shape if count >= len(holes) else _fill_holes_of(shape, holes[keep:], "ring_holes")
        except Exception:
            part = None
        moves = [(h, slot(i) - h.at) for i, h in enumerate(holes[:keep])]
        moves = [(h, m - k * m.dot(k)) for h, m in moves]
        groups = [("shift", [f.wrapped for f in _hole_faces(part, h)], tuple(m)) for h, m in moves if m.length > 1e-9] if part is not None else []
        done = "" if part is None else _resolved(part, groups) if groups and all(g[1] for g in groups) else (part if not groups else "")
        if not isinstance(done, str):
            if count <= len(holes):
                return done
            return _cut_tools(done, [Bore(tuple(slot(i)), tuple(first.axis), first.profile).tool() for i in range(len(holes), count)])
    filled = _fill_holes_of(shape, holes, "ring_holes")
    tools = []
    for i in range(count):
        a = 2 * pi * i / count
        tools.append(Bore(tuple(c + turn(first.at - c, a)), tuple(turn(first.axis, a)), first.profile).tool())
    return _cut_tools(filled, tools)


@_takes_cadquery
def drill_holes(shape, plane, at, diameter: float, depth: float = None, *, counterbore=None, countersink=None,
                tip: float = None, count: int = 1, step=None, ring=None):
    """Round holes drilled into `shape` from `plane`, against its normal: one at each point of `at` (`(x, y)` on the
    plane), `diameter` wide and `depth` mm deep from the plane, flat at the bottom — `depth=None` goes through the
    whole part. The plane is the face the holes start on, its normal looking out of the part.

    - `counterbore=(diameter, depth)`: a wider flat-bottomed bore at the entry (a cap screw's head);
    - `countersink=(diameter, angle)`: a cone at the entry, `diameter` wide on the plane, `angle` its included angle
      (90 for a metric flat head, 82 for an inch one) — `countersink=diameter` alone is 90°;
    - `tip=angle`: a blind hole ending in a drill point of that included angle (118 for a twist drill) instead of a flat
      bottom — `depth` runs to where the point starts, as a drill's depth is given;
    - `count`, `step=(dx, dy)`: each hole `count` times in a row, `step` apart on the plane;
    - `ring=(count, diameter)`: instead of one hole at each point, `count` holes evenly round a circle that wide about
      it, the first along the plane's x.

        part = drill_holes(part, Plane(origin=(0, 0, 5), x_dir=(1, 0, 0), z_dir=(0, 0, 1)), at=[(HOLE_X, HOLE_Y)], diameter=HOLE_D)
        part = drill_holes(part, top, at=[(10, 8)], diameter=3.4, depth=6, counterbore=(6.5, 3.2), count=4, step=(12, 0))
        part = drill_holes(part, top, at=[(0, 0)], diameter=4.2, depth=6, ring=(6, 40))
        part = drill_holes(part, top, at=[(0, 0)], diameter=3.3, depth=10, tip=118)
    """
    from math import cos, pi, radians, sin, tan
    r = float(diameter) / 2
    if not r > 0:
        raise ValueError("drill_holes(diameter=...): above 0")
    if depth is not None and not depth > 0:
        raise ValueError("drill_holes(depth=...): above 0, or None to go through the part")
    count = int(round(count))
    if count < 1:
        raise ValueError("drill_holes(count=...): at least one hole")
    if count > 1 and step is None:
        raise ValueError("drill_holes(count=...): give step=(dx, dy) too — how far apart on the plane")
    if counterbore is not None and countersink is not None:
        raise ValueError("drill_holes(): a counterbore or a countersink at the entry, not both")
    if tip is not None:
        if depth is None:
            raise ValueError("drill_holes(tip=...): a drill point is a blind hole's bottom; give depth= too")
        if not 0 < float(tip) < 180:
            raise ValueError("drill_holes(tip=...): the point's included angle, between 0 and 180")
    points = [(float(x), float(y)) for x, y in at]
    if ring is not None:
        n, across = int(round(ring[0])), float(ring[1])
        if n < 1 or not across > 0:
            raise ValueError("drill_holes(ring=(count, diameter)): at least one hole, on a circle wider than 0")
        points = [(x + across / 2 * cos(2 * pi * i / n), y + across / 2 * sin(2 * pi * i / n)) for x, y in points for i in range(n)]
    if count > 1:
        dx, dy = float(step[0]), float(step[1])
        points = [(x + dx * i, y + dy * i) for x, y in points for i in range(count)]
    if not points:
        return shape
    axis = plane.z_dir.normalized() * -1
    # the tool starts a hair above the plane (no skin left on the face) and, through the part, ends past its far side
    above = 0.02
    box = shape.bounding_box()
    corners = [Vector(x, y, z) for x in (box.min.X, box.max.X) for y in (box.min.Y, box.max.Y) for z in (box.min.Z, box.max.Z)]
    tools = []
    for x, y in points:
        p = plane.from_local_coords((x, y))
        if depth is None:
            end = max((c - p).dot(axis) for c in corners) + 1
            if end <= 1:
                raise ValueError(f"drill_holes(): nothing of the part lies under the plane at ({x:g}, {y:g})")
        else:
            end = float(depth)
        profile = []
        if counterbore is not None:
            cr, cd = float(counterbore[0]) / 2, float(counterbore[1])
            if not cr > r or not cd > 0 or cd >= end:
                raise ValueError("drill_holes(counterbore=(diameter, depth)): wider than the hole, and not as deep")
            profile = [(-above, cd, cr), (cd, end, r)]
        elif countersink is not None:
            wide, angle = (countersink if isinstance(countersink, (list, tuple)) else (countersink, 90))
            sr, t = float(wide) / 2, tan(radians(float(angle)) / 2)
            if not sr > r or not 0 < float(angle) < 180:
                raise ValueError("drill_holes(countersink=(diameter, angle)): wider than the hole, the angle between 0 and 180")
            h = (sr - r) / t
            if h >= end:
                raise ValueError("drill_holes(countersink=...): the countersink is deeper than the hole")
            profile = [(-above, h, sr + above * t, r), (h, end, r)]
        else:
            profile = [(-above, end, r)]
        if tip is not None:
            profile.append((end, end + r / tan(radians(float(tip)) / 2), r, 0.0))
        tools.append(Bore(tuple(p), tuple(axis), profile).tool())
    return _cut_tools(shape, tools)


@_takes_cadquery
def extrude_sketch(shape, sketch, by: float, *, through: bool = False, both: bool = False, at=None):
    """A sketch's areas extruded square to its plane and joined to `shape` or cut from it — the extrude of a sketch
    drawn on a face:

    - `by > 0`: grown `by` mm out along the plane's normal and joined (safe_add: it must make one solid with the part);
    - `by < 0`: cut `-by` mm in, against the normal (safe_cut: the part must stay one solid), from a hair above the
      plane so no skin is left on the face;
    - `by == 0`: `shape` as it is.

    `sketch`: what is extruded — a sketch's curves (a BuildLine's `.line`: the closed areas they bound, Fusion's
    profiles), a sketch's faces (a BuildSketch's `.sketch`, letters: all of them), or a list of these.
    `at=[(x, y, z), ...]`: only the areas of the curves holding those points (each point inside exactly one area, not
    on its edge). `through=True`: cut through the whole part (with `by < 0`); `both=True`: `by` mm to both sides of
    the plane. `shape=None`: the extruded solid itself, a body of its own.

        with BuildLine(Plane(origin=(0, 0, 5), x_dir=(1, 0, 0), z_dir=(0, 0, 1))) as sketch_1:
            Polyline((0, 0), (10, 0), (10, 4), (0, 4), (0, 0))
            CenterArc((5, 2), 1, 0, 360)
        part = extrude_sketch(part, sketch_1.line, by=-3, at=[(1, 1, 5)])
    """
    from build123d import Location, extrude
    from cadkit._stock import _made_of_sketches, sketch_profiles
    by = float(by)
    if through and not by < 0:
        raise ValueError("extrude_sketch(through=True): a cut through the part, with by below 0")
    if shape is not None and by == 0 and not through:
        return shape
    faces, areas, drawn = [], [], []
    for s in (sketch if isinstance(sketch, (list, tuple)) else [sketch]):
        own = list(s.faces())
        if own:
            faces += own
            drawn.append(s)
        else:
            areas += list(sketch_profiles(s))
    if at is not None:
        picked = []
        for p in at:
            v = Vector(*p)
            hits = [f for f in areas if f.distance_to(v) <= 1e-6]
            if len(hits) != 1:
                raise ValueError(f"extrude_sketch(at=...): the point {tuple(p)} lies in {len(hits)} of the sketch's areas, not one")
            if not any(h is hits[0] for h in picked):
                picked.append(hits[0])
        areas = picked
    faces = areas + faces
    if not faces:
        raise ValueError("extrude_sketch(): the sketch has no area")
    # areas side by side are one: extruded apart they would leave a wall between them
    sketch = faces[0] if len(faces) == 1 else faces[0].fuse(*faces[1:]).clean()
    up = faces[0].normal_at(faces[0].center()).normalized()
    if both:
        tool = extrude(sketch, amount=abs(by), dir=up, both=True)
    elif by > 0:
        tool = extrude(sketch, amount=by, dir=up)
    elif shape is None:
        # a body of its own: exactly the area moved |by| against the normal (the hair above is a cut's, not a body's)
        tool = extrude(sketch, amount=-by, dir=up * -1)
    else:
        # the tool starts a hair above the plane and, through the part, ends past its far side
        above = 0.02
        depth = -by
        if through:
            if shape is None:
                raise ValueError("extrude_sketch(None, through=True): there is no part to go through")
            box = shape.bounding_box()
            corners = [Vector(x, y, z) for x in (box.min.X, box.max.X) for y in (box.min.Y, box.max.Y) for z in (box.min.Z, box.max.Z)]
            depth = max((c - faces[0].center()).dot(up * -1) for c in corners) + 1
            if depth <= 1:
                raise ValueError("extrude_sketch(through=True): nothing of the part lies under the sketch")
        lifted = sketch.moved(Location(tuple(up * above)))
        tool = extrude(lifted, amount=depth + above, dir=up * -1)
    if drawn:
        tool = _made_of_sketches(tool, drawn)
    if shape is None:
        return tool
    if by > 0:
        return safe_add(shape, tool, label="extrude_sketch")
    return safe_cut(shape, tool, label="extrude_sketch")


def _floor_faces(shape, hole, line: float = 1e-3):
    """The faces that close `hole` at the far end of its axis: the flat ring there (a blind hole's bottom) and the cone
    that closes to a point (a drill point)."""
    from build123d import GeomType
    o, d = hole.at, hole.axis
    end = max(s[1] for s in hole.profile)
    tips = [s for s in hole.profile if s[3] <= 1e-9]
    out = []
    for f in _hole_faces(shape, hole):
        a = (f.center() - o).dot(d)
        if f.geom_type == GeomType.PLANE:
            if abs(a - end) <= line:
                out.append(f)
        elif f.geom_type == GeomType.CONE and any(s[0] - line <= a <= s[1] + line for s in tips):
            out.append(f)
    return out


@_takes_cadquery
def deepen_holes(shape, holes, by: float):
    """Each of `holes` (a Bore or a list; blind holes, each `axis` the way in) `by` mm deeper — its bottom moved that
    far along its axis, the wall running on to it; below 0, that much shallower. 0 gives `shape` back.

        part = deepen_holes(part, [H1, H2], by=HOLE_DEPTH - 0.8)
    """
    holes = _holes_list(holes)
    if by == 0 or not holes:
        return shape
    # the bottom's own faces moved along the axis and the wall met anew (a round at the bottom rolled with it); where
    # the kernel refuses — or there is none — a flat bottom is cut deeper or filled up with a cylinder of the hole's size
    groups = [("shift", [f.wrapped for f in _floor_faces(shape, h)], tuple(h.axis * float(by))) for h in holes]
    done = _resolved(shape, groups) if all(g[1] for g in groups) else "a hole has no bottom on the part"
    if not isinstance(done, str):
        return done
    cut, fill = [], []
    for h in holes:
        last = max(h.profile, key=lambda s: s[1])
        a0, a1, r0, r1 = last
        if abs(r0 - r1) > 1e-9 or r1 <= 1e-9:
            raise TopologyError(f"deepen_holes(): {done}; and only a flat-bottomed hole is cut deeper or filled up straight")
        if by > 0:
            cut.append(Bore(tuple(h.at), tuple(h.axis), [(a1 - min(0.5, (a1 - a0) / 2), a1 + by, r1)]).tool())
        else:
            if -by >= a1 - a0:
                raise ValueError(f"deepen_holes(by={by:g}): the hole's last run is {a1 - a0:g} mm; it cannot get that much shallower")
            fill.append(Bore(tuple(h.at), tuple(h.axis), [(a1 + by, a1, r1)]).tool())
    if cut:
        return _cut_tools(shape, cut)
    whole = fill[0]
    for p in fill[1:]:
        whole = whole + p
    return shape + whole


@_takes_cadquery
def floor_holes(shape, holes, floor: float):
    """Each of `holes` (a Bore or a list; through holes, each with `inside=` — where it runs) closed at the far end of
    its axis with a floor `floor` mm thick: that much of the hole's own hollow filled in, flush with the face it came
    out on. 0 gives `shape` back.

        part = floor_holes(part, [H1, H2], floor=FLOOR)
    """
    from build123d import Align, Box, Plane
    holes = _holes_list(holes)
    if floor == 0 or not holes:
        return shape
    if floor < 0:
        raise ValueError("floor_holes(floor=...): 0 or more")
    plugs = []
    for h in holes:
        if not h.inside:
            raise ValueError("floor_holes(): a hole does not say where it runs (inside=)")
        lo, hi = h.inside
        if floor >= hi - lo:
            raise ValueError(f"floor_holes(floor={floor:g}): the hole is {hi - lo:g} mm long; a floor that thick leaves none of it")
        r = max(max(s[2], s[3]) for s in h.profile) * 2 + 1
        slab = Plane(origin=h.at + h.axis * (hi - floor), z_dir=h.axis).location * Box(2 * r, 2 * r, floor, align=(Align.CENTER, Align.CENTER, Align.MIN))
        plugs.append(h.tool() & slab)
    whole = plugs[0]
    for p in plugs[1:]:
        whole = whole + p
    return shape + whole


def _faces_at(shape, points, op: str, tol: float = 1e-3, reach: float = 0.0):
    """The faces of `shape` the points lie on, one a point: the face nearest it, within `tol` mm. `reach`: a point
    on no face names the face nearest it within that — a point read off a mesh, beside the face it means."""
    from build123d import Vertex
    faces = list(shape.faces())
    # (boxes sure to hold the faces, not their tightest: they only say which faces a point can be near)
    boxes = [f.bounding_box(optimal=False) for f in faces]

    def nearest(v, within):
        best, how = None, within
        for f, b in zip(faces, boxes):
            if (v.X < b.min.X - within or v.X > b.max.X + within or v.Y < b.min.Y - within or v.Y > b.max.Y + within
                    or v.Z < b.min.Z - within or v.Z > b.max.Z + within):
                continue
            d = f.distance_to(Vertex(v.X, v.Y, v.Z))
            if d <= how:
                best, how = f, d
        return best

    out = []
    for q in points:
        v = Vector(*q)
        best = nearest(v, tol)
        if best is None and reach > tol:
            best = nearest(v, reach)
        if best is None:
            beside = f" (nor within {reach:g} mm of it)" if reach > tol else ""
            raise ValueError(f"{op}(): no face of the part lies at {tuple(v)}{beside}")
        if best not in out:
            out.append(best)
    return out


def _edges_at(shape, points, op: str, tol: float = 1e-3):
    """The edges of `shape` the points lie on, one a point: the edge nearest it, within `tol` mm."""
    from build123d import Vertex
    edges = list(shape.edges())
    out = []
    for q in points:
        v = Vector(*q)
        best, how = None, tol
        for e in edges:
            b = e.bounding_box()
            if (v.X < b.min.X - tol or v.X > b.max.X + tol or v.Y < b.min.Y - tol or v.Y > b.max.Y + tol
                    or v.Z < b.min.Z - tol or v.Z > b.max.Z + tol):
                continue
            d = e.distance_to(Vertex(v.X, v.Y, v.Z))
            if d <= how:
                best, how = e, d
        if best is None:
            raise ValueError(f"{op}(): no edge of the part lies at {tuple(v)}")
        if best not in out:
            out.append(best)
    return out


def _own_body(shape):
    """`shape` with no parent: a solid taken out of an imported file keeps the file as its parent, and build123d's
    fillet / chamfer act on an edge's top parent — the whole file, every solid of it, not this one."""
    try:
        if getattr(shape, "wrapped", None) is not None:
            return Part(shape.wrapped)
    except Exception:
        pass
    return shape


@_takes_cadquery
def round_edges(shape, at, radius: float):
    """The edges of `shape` through the points `at` rounded to `radius` — each with the edges it runs on into
    smoothly (OCCT rounds a tangent chain whole). The exact radius or an error, never a smaller one (unlike
    safe_fillet, which caps it).

        part = round_edges(part, at=[(30, 0, 10), (0, 20, 10)], radius=ROUND_R)
    """
    from build123d import ShapeList
    if not radius > 0:
        raise ValueError("round_edges(radius=...): above 0")
    shape = _own_body(shape)
    edges = _edges_at(shape, at, "round_edges")
    return fillet(ShapeList(edges), radius=float(radius))


@_takes_cadquery
def chamfer_edges(shape, at, distance: float):
    """The edges of `shape` through the points `at` chamfered `distance` back along both faces — each with the edges
    it runs on into smoothly. The exact distance or an error.

        part = chamfer_edges(part, at=[(30, 0, 10)], distance=CHAMFER)
    """
    from build123d import ShapeList
    if not distance > 0:
        raise ValueError("chamfer_edges(distance=...): above 0")
    shape = _own_body(shape)
    edges = _edges_at(shape, at, "chamfer_edges")
    return chamfer(ShapeList(edges), length=float(distance))


@_takes_cadquery
def mirror_part(shape, plane):
    """`shape` mirrored across `plane` — the left-hand version of a right-hand part; nothing of the original kept.

        part = mirror_part(part, Plane(origin=(30, 20, 5), z_dir=(1, 0, 0)))
    """
    from build123d import mirror
    return mirror(shape, about=plane)


@_takes_cadquery
def scale_part(shape, by: float, about=(0, 0, 0)):
    """`shape` scaled by `by` (the same in every direction) about the point `about`.

        part = scale_part(part, by=SCALE, about=(30, 20, 5))
    """
    from build123d import Pos, scale
    if not by > 0:
        raise ValueError("scale_part(by=...): above 0")
    c = Vector(*about)
    return Pos(c.X, c.Y, c.Z) * scale(Pos(-c.X, -c.Y, -c.Z) * shape, by=float(by))


@_takes_cadquery
def split_part(shape, plane, gap: float, pins=None, pin=None):
    """`shape` cut in two by `plane` and the half on its normal's side moved `gap` along it, both kept: two solids, laid
    apart. `pins=[(x, y), ...]` on the plane with `pin=(diameter, depth, clearance)`: a pin that tall stands on the
    other half's cut face at each point, and the moved half gets a hole `clearance` wider all round and 0.2 deeper there
    — the two print apart and locate on each other. Each half must be one solid.

        part = split_part(part, Plane(origin=(0, 0, SPLIT_AT), x_dir=(1, 0, 0), z_dir=(0, 0, 1)), gap=SPLIT_GAP, pins=[(10, 0), (-10, 0)], pin=(PIN_D, PIN_DEPTH, PIN_GAP))
    """
    from build123d import Align, Box, Circle, Plane, Pos, extrude
    if not gap >= 0:
        raise ValueError("split_part(gap=...): at least 0")
    box = shape.bounding_box()
    size = 4 * max(box.size.X, box.size.Y, box.size.Z) + 10
    up = plane.z_dir.normalized()
    below = Plane(origin=plane.origin, x_dir=plane.x_dir, z_dir=up * -1).location * Box(size, size, size, align=(Align.CENTER, Align.CENTER, Align.MIN))
    lower = shape & below
    upper = shape - below
    for half, name in ((lower, "the half under the plane"), (upper, "the half over it")):
        if len(half.solids()) != 1:
            raise ValueError(f"split_part(): {name} is {len(half.solids())} solids, not one")
    if pins:
        if pin is None:
            raise ValueError("split_part(pins=...): give pin=(diameter, depth, clearance) too")
        d, depth, clearance = float(pin[0]), float(pin[1]), float(pin[2])
        if not (d > 0 and depth > 0 and clearance >= 0):
            raise ValueError("split_part(pin=(diameter, depth, clearance)): above 0, above 0, at least 0")
        for x, y in pins:
            at = Plane(origin=plane.from_local_coords((float(x), float(y))), x_dir=plane.x_dir, z_dir=up)
            lower = lower + extrude(at * Circle(d / 2), amount=depth)
            upper = upper - extrude(at * Circle(d / 2 + clearance), amount=depth + 0.2)
    move = up * float(gap)
    return lower + Pos(move.X, move.Y, move.Z) * upper


@_takes_cadquery
def subtract_body(shape, other, gap: float = 0):
    """`shape` less `other` grown `gap` mm all round (rounded at its edges): the cavity a bought module, a board, a
    battery sits in with room to spare. `other` itself is not changed. Must leave one solid (safe_cut).

        lid = subtract_body(lid, board, gap=SUBTRACT_GAP)
    """
    from build123d import offset
    if not gap >= 0:
        raise ValueError("subtract_body(gap=...): at least 0")
    tool = offset(other, amount=float(gap)) if gap > 0 else other
    return safe_cut(shape, tool, label="subtract_body")


@_takes_cadquery
def remove_faces(shape, at):
    """Take the faces of `shape` at the points `at` (each `(x, y, z)` on one face) off as if they were never made — a
    boss, a rib, raised lettering, a pocket, a slot: the faces round them run on over the gap (OCCT's defeaturing).
    Name every face of the feature; what cannot be closed over raises.

        part = remove_faces(part, at=[(10, 5, 8), (10, 2, 6), (13, 5, 6)])
    """
    from build123d import Solid
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    points = list(at)
    if not points:
        return shape
    remove = _faces_at(shape, points, "remove_faces")
    algo = BRepAlgoAPI_Defeaturing()
    algo.SetShape(shape.wrapped)
    for f in remove:
        algo.AddFaceToRemove(f.wrapped)
    algo.SetRunParallel(False)
    algo.Build()
    if not algo.IsDone():
        raise TopologyError(f"remove_faces(): the {len(remove)} faces would not come off")
    out = Solid(algo.Shape())
    # OCCT hands the solid back as it was when it cannot close the gap (a warning, not an error)
    if abs(out.volume - shape.volume) <= 1e-9 * max(1.0, abs(shape.volume)) and len(out.faces()) == len(shape.faces()):
        raise TopologyError(f"remove_faces(): the {len(remove)} faces would not come off (the faces round them do not run on over the gap)")
    return out


MERGE_REACH = 0.2

# Points a merge measures again on its one face itself, at most, where its triangles put them past the line: each is the
# kernel's distance to a free-form face (0.1–0.3 s on a large one), the rest stand as the triangles read them.
MERGE_EXACT = 40

MERGE_POINTS = 300


def _points_on(face, spacing: float, mesh=None):
    """Points on `face` no further apart than `spacing`: the middles of its tessellation's triangles, each cut until
    its sides are under `spacing` (a flat face is two triangles however large). On the face — as near as the
    tessellation is (`mesh`: one already made, `(vertices, triangles)`) — and none on its outline."""
    import math
    verts, tris = mesh if mesh is not None else face.tessellate(0.1, 0.3)
    out = []
    for a, b, c in tris:
        p, q, r = verts[a], verts[b], verts[c]
        n = max(1, min(24, math.ceil(max((q - p).length, (r - q).length, (p - r).length) / spacing)))
        for i in range(n):
            for j in range(n - i):
                # the two triangles of the cell (i, j) of an n × n cut, by their middles
                out.append(p + (q - p) * ((i + 1 / 3) / n) + (r - p) * ((j + 1 / 3) / n))
                if j < n - i - 1:
                    out.append(p + (q - p) * ((i + 2 / 3) / n) + (r - p) * ((j + 2 / 3) / n))
    return out


class _Near:

    def __init__(self, cell: float):
        self.cell = cell
        self.tris = []
        self.cells = {}
        self.low = None
        self.high = None

    def _at(self, p):
        c = self.cell
        return (int(p[0] // c), int(p[1] // c), int(p[2] // c))

    def add(self, verts, tris):
        pts = [(v.X, v.Y, v.Z) for v in verts]
        for a, b, c in tris:
            p, q, r = pts[a], pts[b], pts[c]
            k = len(self.tris)
            self.tris.append((p, q, r))
            lo = self._at((min(p[0], q[0], r[0]), min(p[1], q[1], r[1]), min(p[2], q[2], r[2])))
            hi = self._at((max(p[0], q[0], r[0]), max(p[1], q[1], r[1]), max(p[2], q[2], r[2])))
            self.low = lo if self.low is None else tuple(map(min, self.low, lo))
            self.high = hi if self.high is None else tuple(map(max, self.high, hi))
            for x in range(lo[0], hi[0] + 1):
                for y in range(lo[1], hi[1] + 1):
                    for z in range(lo[2], hi[2] + 1):
                        self.cells.setdefault((x, y, z), []).append(k)

    def nearest(self, p) -> float:
        """How far the point `p` (x, y, z) is from the nearest triangle; inf with no triangles."""
        if not self.tris:
            return float("inf")
        at = self._at(p)
        # no further out than the cells there are
        most = max(max(abs(at[k] - self.low[k]), abs(at[k] - self.high[k])) for k in range(3))
        best, seen, r = float("inf"), set(), 0
        while True:
            for x in range(at[0] - r, at[0] + r + 1):
                dx = abs(x - at[0])
                for y in range(at[1] - r, at[1] + r + 1):
                    dy = abs(y - at[1])
                    # the shell r of cells only: the ones inside it were looked at before
                    zs = range(at[2] - r, at[2] + r + 1) if dx == r or dy == r else (at[2] - r, at[2] + r)
                    for z in zs:
                        for k in self.cells.get((x, y, z), ()):
                            if k in seen:
                                continue
                            seen.add(k)
                            t = self.tris[k]
                            d = _point_to_triangle(p, t[0], t[1], t[2])
                            if d < best:
                                best = d
            # a triangle not yet seen lies in cells further out than r: at least r cells from the point
            if best <= r * self.cell or r >= most:
                return best
            r += 1


def _point_to_triangle(p, a, b, c) -> float:
    """The distance from the point `p` to the triangle a b c (each `(x, y, z)`): to its nearest point, inside, on a
    side or at a corner (Ericson, Real-Time Collision Detection 5.1.5)."""
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
    d1 = ab[0] * ap[0] + ab[1] * ap[1] + ab[2] * ap[2]
    d2 = ac[0] * ap[0] + ac[1] * ap[1] + ac[2] * ap[2]
    if d1 <= 0 and d2 <= 0:
        q = a
    else:
        bp = (p[0] - b[0], p[1] - b[1], p[2] - b[2])
        d3 = ab[0] * bp[0] + ab[1] * bp[1] + ab[2] * bp[2]
        d4 = ac[0] * bp[0] + ac[1] * bp[1] + ac[2] * bp[2]
        if d3 >= 0 and d4 <= d3:
            q = b
        else:
            vc = d1 * d4 - d3 * d2
            if vc <= 0 and d1 >= 0 and d3 <= 0:
                v = d1 / (d1 - d3) if d1 != d3 else 0.0
                q = (a[0] + v * ab[0], a[1] + v * ab[1], a[2] + v * ab[2])
            else:
                cp = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
                d5 = ab[0] * cp[0] + ab[1] * cp[1] + ab[2] * cp[2]
                d6 = ac[0] * cp[0] + ac[1] * cp[1] + ac[2] * cp[2]
                if d6 >= 0 and d5 <= d6:
                    q = c
                else:
                    vb = d5 * d2 - d1 * d6
                    if vb <= 0 and d2 >= 0 and d6 <= 0:
                        w = d2 / (d2 - d6) if d2 != d6 else 0.0
                        q = (a[0] + w * ac[0], a[1] + w * ac[1], a[2] + w * ac[2])
                    else:
                        va = d3 * d6 - d5 * d4
                        if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
                            span = (d4 - d3) + (d5 - d6)
                            w = (d4 - d3) / span if span else 0.0
                            q = (b[0] + w * (c[0] - b[0]), b[1] + w * (c[1] - b[1]), b[2] + w * (c[2] - b[2]))
                        else:
                            total = va + vb + vc
                            if not total:
                                q = a
                            else:
                                v, w = vb / total, vc / total
                                q = (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)
    return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2) ** 0.5


def _one_plane(faces) -> bool:
    """The faces are flat and lie on one plane."""
    from build123d import GeomType
    if any(f.geom_type != GeomType.PLANE for f in faces):
        return False
    first = faces[0]
    o = first.center()
    n = first.normal_at(o)
    for f in faces[1:]:
        c = f.center()
        if abs(abs(n.dot(f.normal_at(c))) - 1) > 1e-9 or abs((c - o).dot(n)) > 1e-6:
            return False
    return True


def _tri_area(p, q, r) -> float:
    u = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
    v = (r[0] - p[0], r[1] - p[1], r[2] - p[2])
    return 0.5 * ((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2 + (u[0] * v[1] - u[1] * v[0]) ** 2) ** 0.5


def _point_on(face):
    from build123d import Vertex
    verts, tris = face.tessellate(0.1, 0.3)
    if not tris:
        return face.center()
    pts = [(v.X, v.Y, v.Z) for v in verts]
    a, b, c = max(tris, key=lambda t: _tri_area(pts[t[0]], pts[t[1]], pts[t[2]]))
    q = Vector(*[(pts[a][k] + pts[b][k] + pts[c][k]) / 3 for k in range(3)])
    try:
        q = face.closest_points(Vertex(q.X, q.Y, q.Z))[0]
    except Exception:
        pass
    return q


@_takes_cadquery
def merge_faces(shape, at, within: float = 0.2, flat: bool = False):
    """The faces of `shape` at the points `at` (each `(x, y, z)` on one face, or within 0.2 mm beside it: the face
    nearest the point) made one face: the edges between them go, the edges round them and every other face stay as
    they are. Faces on one plane become one flat face (holes and all); any others one smooth free-form face drawn
    through them, which may lie `within` mm from where they were at most. `flat=True`: faces that are nearly one plane
    (a wall a conversion left in pieces a hair apart) become one flat face on the largest piece's plane instead. The
    faces join edge to edge; faces not exactly on one plane have one outline. What cannot be made raises.

        part = merge_faces(part, at=[(10, 5, 8), (12, 5, 8), (14, 5, 7.5)])
    """
    from build123d import Face, Solid, Vertex, Wire
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    from OCP.TopoDS import TopoDS
    points = list(at)
    if not points:
        return shape
    if not within > 0:
        raise ValueError("merge_faces(within=...): above 0")
    picked = _faces_at(shape, points, "merge_faces", reach=MERGE_REACH)
    if len(picked) < 2:
        return shape
    if len(shape.solids()) != 1:
        raise ValueError("merge_faces(): the part is one solid (of several, take the one the faces are on)")
    chosen = set(picked)
    # every edge with the faces that meet at it: the outline is where a picked face meets one that is not
    meets = {}
    every = list(shape.faces())
    for f in every:
        for e in f.edges():
            meets.setdefault(e, []).append(f)
    group = {f: f for f in picked}

    def root(f):
        while group[f] is not f:
            f = group[f]
        return f

    outline = []
    for e, fs in meets.items():
        mine = [f for f in fs if f in chosen]
        if len(mine) == 1 and len(fs) == 2:
            outline.append(e)
        elif len(mine) == 2:
            group[root(mine[0])] = root(mine[1])
    areas = len({root(f) for f in picked})
    if areas > 1:
        raise ValueError(f"merge_faces(): the faces are in {areas} separate areas — faces to merge join edge to edge")
    wires = list(Wire.combine(outline))
    if not wires or any(not w.is_closed for w in wires):
        raise TopologyError("merge_faces(): the edges round the faces do not close into outlines")

    def enclosed():
        """What the faces close round without taking in — said with the refusal of more outlines than one: the few faces
        on the far side of each outline but the longest, each by a point on it (it joins `at` as it is). A sliver a
        conversion left inside an area is the usual one, too small to point at (0.0004 mm² on one part)."""
        found = []
        for w in sorted(wires, key=lambda w: -w.length)[1:]:
            inside, front = [], [f for e in w.edges() for f in meets.get(e, []) if f not in chosen]
            while front and len(inside) <= 12:
                f = front.pop()
                if f in inside:
                    continue
                inside.append(f)
                front.extend(g for e in f.edges() for g in meets.get(e, []) if g not in chosen and g not in inside)
            if len(inside) <= 12:
                found.extend(f for f in inside if f not in found)
        if not found:
            return ""

        def named(f):
            q = _point_on(f)
            return f"({q.X:.4f}, {q.Y:.4f}, {q.Z:.4f}) {f.area:.3g} mm²"

        more = f" and {len(found) - 6} more" if len(found) > 6 else ""
        few = len(wires) == 2
        return (f" — the shorter outline{'' if few else 's'} {'is' if few else 'are'} round {len(found)} "
                f"face{'s that are' if len(found) > 1 else ' that is'} not among them, at "
                + "; ".join(named(f) for f in found[:6]) + more)
    sew_within = 1e-3
    if _one_plane(picked):
        wires.sort(key=lambda w: -Face(w).area)
        new = Face(wires[0], wires[1:])
    elif flat:
        # nearly one plane: the one face on the largest piece's plane, bounded by the outline as it is — the edges round
        # it lie off that plane by what the pieces differed, which is how far the one face is from them
        if len(wires) != 1:
            raise ValueError(f"merge_faces(flat=True): faces not exactly on one plane have one outline; these have {len(wires)}{enclosed()}")
        big = max(picked, key=lambda f: f.area)
        o = big.center()
        n = big.normal_at(o)
        far, where = 0.0, None
        for f in picked:
            for v in f.vertices():
                d = abs((Vector(v.X, v.Y, v.Z) - o).dot(n))
                if d > far:
                    far, where = d, v
        if far > within:
            raise ValueError(
                f"merge_faces(flat=True): the faces lie {far:.3g} mm off one plane at ({where.X:.2f}, {where.Y:.2f}, {where.Z:.2f}), "
                f"past within={within:g}: they are not one flat face")
        try:
            new = Face(BRepBuilderAPI_MakeFace(BRep_Tool.Surface_s(big.wrapped), wires[0].wrapped).Face())
        except Exception as err:
            raise TopologyError(f"merge_faces(flat=True): no flat face takes that outline ({err})") from None
        # its edges lie a hair off its plane: healed, their tolerances say so (a face whose edges are further from
        # it than they claim is no valid face)
        try:
            new = new.fix()
        except Exception:
            pass
        sew_within = max(sew_within, 2 * far)
    else:
        if len(wires) != 1:
            raise ValueError(
                f"merge_faces(): faces that are not on one plane have one outline; these have {len(wires)} (a band right round, or an "
                f"area with a hole in it): merge them in parts{enclosed()}")
        # points on the old faces (never on the outline: a point there fails the filling), a sixteenth of the area's
        # size apart: every other one is drawn through, the ones between are where the face is held to `within`
        boxes = [f.bounding_box() for f in picked]
        size = Vector(
            max(b.max.X for b in boxes) - min(b.min.X for b in boxes),
            max(b.max.Y for b in boxes) - min(b.min.Y for b in boxes),
            max(b.max.Z for b in boxes) - min(b.min.Z for b in boxes),
        ).length
        spacing = max(size / 16, 1e-3)
        # the faces as triangles no further than `fine` from them: what the points come from, and what the one face is
        # measured against (and it against them) — so a distance read here is within `fine` of the true one each way
        fine = max(1e-3, min(0.02, within / 5))
        cell = max(spacing / 2, 4 * fine)
        old = _Near(cell)
        each = []
        for f in picked:
            mesh = f.tessellate(fine, 0.2)
            old.add(mesh[0], mesh[1])
            each.append(_points_on(f, spacing, mesh))
        samples = [p for ps in each for p in ps]
        through = samples[::2]
        try:
            new = Face.make_surface(exterior=wires[0], surface_points=through[:: max(1, len(through) // MERGE_POINTS)])
        except Exception as err:
            raise TopologyError(f"merge_faces(): no one smooth face goes through these faces ({err})") from None
        new_mesh = new.tessellate(fine, 0.2)
        drawn = _Near(cell)
        drawn.add(new_mesh[0], new_mesh[1])
        far, where = 0.0, None
        held = samples[1::2]
        held = held[:: max(1, len(held) // 400)]
        read = sorted(((drawn.nearest((p.X, p.Y, p.Z)), p) for p in held), key=lambda t: -t[0])
        asked = 0
        for d, p in read:
            if d + fine > within and asked < MERGE_EXACT:
                asked += 1
                v = Vertex(p.X, p.Y, p.Z)
                if min(f.distance_to(v) for f, b in zip(picked, boxes)
                       if b.min.X - d <= p.X <= b.max.X + d and b.min.Y - d <= p.Y <= b.max.Y + d and b.min.Z - d <= p.Z <= b.max.Z + d) > fine:
                    continue
                d = new.distance_to(v)
            else:
                d += fine
            if d > far:
                far, where = d, p
        corners = new_mesh[0]
        read = sorted(((old.nearest((p.X, p.Y, p.Z)), p) for p in corners[:: max(1, len(corners) // 600)]), key=lambda t: -t[0])
        asked = 0
        for d, p in read:
            if d + fine <= within or asked >= MERGE_EXACT:
                d += fine
            else:
                asked += 1
                v = Vertex(p.X, p.Y, p.Z)
                d = min((f.distance_to(v) for f, b in zip(picked, boxes)
                         if b.min.X - d <= p.X <= b.max.X + d and b.min.Y - d <= p.Y <= b.max.Y + d and b.min.Z - d <= p.Z <= b.max.Z + d),
                        default=d)
            if d > far:
                far, where = d, p
        if where is None:
            where = samples[0] if samples else picked[0].center()
        if far > within:
            raise ValueError(
                f"merge_faces(): one face through these lies {far:.3g} mm from them at ({where.X:.2f}, {where.Y:.2f}, {where.Z:.2f}), "
                f"past within={within:g}: they are more than one face — merge them in parts")
        surface = BRep_Tool.Surface_s(new.wrapped)
        gap, gap_at = 0.0, None
        for e in outline:
            for t in (0.25, 0.5, 0.75):
                q = e.position_at(t)
                d = GeomAPI_ProjectPointOnSurf(gp_Pnt(q.X, q.Y, q.Z), surface).LowerDistance()
                if d > gap:
                    gap, gap_at = d, q
        if gap > within:
            raise ValueError(
                f"merge_faces(): one face through these does not reach their outline: it passes {gap:.3g} mm from it at "
                f"({gap_at.X:.2f}, {gap_at.Y:.2f}, {gap_at.Z:.2f}), past within={within:g} — merge them in parts")
    as_shell = getattr(TopoDS, "Shell_s", None) or TopoDS.Shell
    count = len(every) - len(picked) + 1

    def closed(face):
        """The part with `face` in the picked faces' place, or why it is none."""
        sew = BRepBuilderAPI_Sewing(sew_within)
        for f in every:
            if f not in chosen:
                sew.Add(f.wrapped)
        sew.Add(face.wrapped)
        sew.Perform()
        if sew.NbFreeEdges():
            return None, f"the one face does not close the part again ({sew.NbFreeEdges()} open edges)"
        try:
            out = Solid(BRepBuilderAPI_MakeSolid(as_shell(sew.SewedShape())).Solid())
        except Exception:
            return None, "the part with the one face is not a valid solid"
        if not out.is_valid or len(out.faces()) != count:
            return None, "the part with the one face is not a valid solid"
        return out, ""

    # a face laid on a surface faces the way the surface does, which may be into the part: the other way round then
    out, why = closed(new)
    if out is None:
        out, _ = closed(-new)
    if out is None:
        raise TopologyError(f"merge_faces(): {why}")
    return out


@_takes_cadquery
def resize_cylinder(shape, axis, radius: float, by: float):
    """The outward round wall of `shape` about `axis` (an Axis) with radius `radius` — a pin, a boss, a shaft, a disc's
    rim — made `by` mm more in radius (below 0: less), the faces it stands on and ends in meeting it anew. 0 gives
    `shape` back.

        part = resize_cylinder(part, Axis((20, 20, 0), (0, 0, 1)), radius=4, by=(PIN_D - 8) / 2)
    """
    from build123d import Align, Cylinder, GeomType, Plane
    if by == 0:
        return shape
    o, d = axis.position, axis.direction.normalized()
    r = float(radius)
    if r + by <= 0:
        raise ValueError(f"resize_cylinder(by={by:g}): nothing of a radius {r:g} wall is left")
    walls = []
    for f in shape.faces():
        if f.geom_type != GeomType.CYLINDER or abs(f.radius - r) > 1e-6 * max(1.0, r) + 1e-6:
            continue
        ax = f.axis_of_rotation
        if ax is None or ax.direction.normalized().cross(d).length >= 1e-6:
            continue
        w = ax.position - o
        if (w - d * w.dot(d)).length >= 1e-3:
            continue
        # outward: its normal looks away from the axis
        q = f.position_at(0.5, 0.5)
        if f.normal_at(q).dot(q - (o + d * (q - o).dot(d))) <= 0:
            continue
        walls.append(f)
    if not walls:
        raise ValueError(f"resize_cylinder(): no outward wall of radius {r:g} about that axis")
    # the wall's own faces made wider in place and the faces round them re-solved (a round at its foot rolls with it);
    # where the kernel refuses — or there is none — a sleeve is fused on or cut off over each wall's run along the axis,
    # exact where the wall ends on flat faces square to it
    done = _resolved(shape, [("widen", [f.wrapped for f in walls], (*o, *d, float(by)))])
    if not isinstance(done, str):
        return done
    align = (Align.CENTER, Align.CENTER, Align.MIN)
    out = shape
    for f in walls:
        runs = [(Vector(v.X, v.Y, v.Z) - o).dot(d) for v in f.vertices()]
        a0, a1 = min(runs), max(runs)
        if a1 - a0 <= 1e-9:
            raise TopologyError(f"resize_cylinder(): {done}; and a wall has no run along its axis to sleeve")
        at = Plane(origin=o + d * a0, z_dir=d).location
        if by > 0:
            out = out + at * Cylinder(r + by, a1 - a0, align=align)
        else:
            out = out - (at * Cylinder(r, a1 - a0, align=align) - at * Cylinder(r + by, a1 - a0, align=align))
    return out


@_takes_cadquery
def reround(shape, at, radius: float):
    """The rounds of `shape` at the points `at` (each `(x, y, z)` on a round's face) rolled again at `radius` mm, each
    with the rest of its chain — the pieces it runs on into round a corner; `radius=0` takes them off, the two faces
    each joined meeting in a sharp edge again. Exact (the round's sides are run on to where they meet): this engine's
    own kernel does it, plain build123d has no such operation — there, take the round off and fillet the edge anew.

        part = reround(part, at=[(12, 0.6, 9.4)], radius=ROUND_R)
    """
    import build123d
    from build123d import Solid
    points = list(at)
    if not points:
        return shape
    if radius < 0:
        raise ValueError("reround(radius=...): 0 or more")
    seeds = _faces_at(shape, points, "reround")
    reblend = getattr(build123d, "_f3d_ocp_reblend", None)
    if reblend is None:
        raise TopologyError("reround(): rolling a round again needs this engine's kernel; on plain build123d take the round off and fillet the edge")
    try:
        return Solid(reblend(shape.wrapped, [f.wrapped for f in seeds], float(radius)))
    except Exception as e:
        raise TopologyError(f"reround(): {e}") from None


def _one(pieces):
    """A split's keep side as one shape: it comes back as a list when the cut leaves several pieces there."""
    if isinstance(pieces, (list, tuple)):
        pieces = [p for p in pieces if p is not None]
        return pieces[0] if len(pieces) == 1 else Compound(pieces)
    return pieces


def _cut_plane(axis, at: float, side: int):
    from build123d import Plane
    return Plane(origin=axis.position + axis.direction * at, z_dir=axis.direction * side)


def _plain_span(shape, axis, lo, hi, a, b, d, at):
    from build123d import GeomType, Keep
    span = None
    upto = _one(shape.split(at(b), keep=Keep.BOTTOM))
    if upto is not None:
        span = _one(upto.split(at(a), keep=Keep.TOP))
    if span is None or span.volume <= 0:
        o = axis.position
        raise ValueError(
            f"stretch(): nothing of the part lies between {lo} and {hi} along the axis — spans are distances from the "
            f"axis origin ({o.X:g}, {o.Y:g}, {o.Z:g}), so they must lie where the part is")

    def section(t):
        cut = at(t)
        return sum(f.area for f in span.faces() if f.geom_type == GeomType.PLANE
                   and abs(abs(f.normal_at(f.center()).dot(d)) - 1) < 1e-7
                   and abs((f.center() - cut.origin).dot(d)) < 1e-6)

    sa, sb = section(a), section(b)
    tol = 1e-4
    if sb <= 0 or abs(sa - sb) > tol * sb or abs(span.volume - sb * (b - a)) > tol * span.volume:
        raise ValueError(
            f"stretch(): the part's section changes between {lo} and {hi} (a hole, a boss, a slope or a round across "
            f"the axis starts or ends there), so that span cannot be drawn longer or shorter — give a span where the "
            f"section stays the same, or a cut (c, c) through a round's axis")


def _grow(shape, axis, lo: float, hi: float, g: float, side: int):
    """What lies past the plain span lo..hi on `side` (+1: beyond hi, -1: before lo) moved g that way; the span longer
    by g (copies of its own section) or shorter (that much of it taken out)."""
    from build123d import Keep, Pos, extrude
    # along d = side * axis the span runs from a to b, b being the end that moves
    a, b = (lo, hi) if side > 0 else (-hi, -lo)
    d = axis.direction * side
    at = lambda t: _cut_plane(axis, side * t, side)
    room = b - a
    if abs(room) <= 1e-12 and g > 0:
        # a cut, not a span (lo == hi): where every face across it runs along the axis there — a round's axis, a ball's
        # middle — the section at the cut drawn out g, so the round goes on as its own tangent (a peanut-shaped cover
        # made longer at its waist). What lies past the cut moves g.
        from build123d import GeomType
        near = _one(shape.split(at(b), keep=Keep.BOTTOM))
        far = _one(shape.split(at(b), keep=Keep.TOP))
        cut = at(b)
        sec = [f for f in near.faces() if f.geom_type == GeomType.PLANE and f.normal_at(f.center()).dot(d) > 1 - 1e-7
               and abs((f.center() - cut.origin).dot(d)) < 1e-6]
        if not sec:
            raise ValueError(f"stretch(): nothing of the part lies across {lo}")
        prism = extrude(Compound(sec) if len(sec) > 1 else sec[0], amount=g)
        # nothing past the cut (a cut on the part's own outer face): the section drawn out is all there is to add
        return (near + prism + Pos(*(d * g)) * far).clean() if far is not None else (near + prism).clean()
    if room <= 0:
        raise ValueError(f"stretch(): the span {lo}..{hi} is empty")
    _plain_span(shape, axis, lo, hi, a, b, d, at)
    if g < 0:
        if -g > room + 1e-9:
            raise ValueError(f"stretch(): {lo}..{hi} is the plain part; it cannot get {-g:g} shorter there")
        near = _one(shape.split(at(b + g), keep=Keep.BOTTOM))
        far = _one(shape.split(at(b), keep=Keep.TOP))
        # nothing past the span (it runs to the part's own end): that end simply comes in
        return (near + Pos(*(d * g)) * far).clean() if far is not None else near.clean()
    near = _one(shape.split(at(b), keep=Keep.BOTTOM))
    far = _one(shape.split(at(b), keep=Keep.TOP))
    n = max(1, int(-(-g // room)))
    w = g / n
    piece = _one(near.split(at(b - w), keep=Keep.TOP))
    out = near + Pos(*(d * g)) * far if far is not None else near
    for k in range(1, n + 1):
        out = out + Pos(*(d * (w * k))) * piece
    return out.clean()
# ---- selectors.py ----


import math


class SelectQuery:
    """A FINISHED selector query (consumption declared) — the only persistable
    geometry reference. Wraps a JSON-safe dict identical in shape to the
    engine's `SelectQuery` IR node: ``{source, steps, take}``.
    Built by ending a `selector.…` chain with .one()/.all()/.take(n); treat
    `_data` as immutable."""

    def __init__(self, data):
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("source"), dict)
            or not isinstance(data.get("steps"), list)
            or not isinstance(data.get("take"), dict)
        ):
            raise SelectionError(
                f"SelectQuery: expected a query dict with source/steps/take; got {data!r}. "
                "Build queries with selector.faces().where(Q...)....one()/.all()/.take(n)."
            )
        self._data = data

    def to_dict(self):
        """The wrapped JSON-safe query dict (engine IR shape)."""
        return self._data

    def __repr__(self):
        return f"SelectQuery({self._data!r})"


def _num(value, label):
    """`value` as a float, with an actionable error for non-numbers. bool is
    rejected on purpose: a True/1 slipping into a selector or size field is
    always a call-shape bug, never an intended measurement."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SelectionError(f"{label}: expected a number; got {value!r}")
    return float(value)


def _point3(value, label):
    """Coerce a point-like `value` to a JSON-safe ``[x, y, z]`` float list.

    Accepts a 3-tuple/list of numbers or any Vector-shaped object
    (``.to_tuple()``, then ``.X/.Y/.Z``).
    """
    if isinstance(value, (tuple, list)):
        if len(value) != 3:
            raise SelectionError(f"{label}: expected 3 components (x, y, z); got {len(value)}")
        return [_num(value[0], label), _num(value[1], label), _num(value[2], label)]
    if hasattr(value, "to_tuple"):
        return _point3(tuple(value.to_tuple()), label)
    if hasattr(value, "X") and hasattr(value, "Y") and hasattr(value, "Z"):
        return [_num(value.X, label), _num(value.Y, label), _num(value.Z, label)]
    raise SelectionError(f"{label}: expected a point as (x, y, z) or a Vector; got {value!r}")


def _axis_name(axis, label):
    """Map an axis argument to the IR's ``'X' | 'Y' | 'Z'`` axis name.

    Accepts build123d ``Axis.X/Y/Z`` (or any principal-aligned axis/triple —
    `_axis_index`'s rules) plus plain ``'X'``/``'Y'``/``'Z'`` strings.
    """
    if isinstance(axis, str):
        u = axis.upper()
        if u in ("X", "Y", "Z"):
            return u
        raise SelectionError(f"{label}: axis must be Axis.X/Axis.Y/Axis.Z or 'X'/'Y'/'Z'; got {axis!r}")
    return _axis_index(axis)


def _direction3(value, label):
    """A direction as ``[x, y, z]`` floats: accepts (x, y, z) / Vector / Axis
    (an Axis contributes its unit direction)."""
    if hasattr(value, "direction"):
        return _point3(value.direction, label)
    return _point3(value, label)


def _is_geometry(x) -> bool:
    """True when `x` is *resolved* geometry — a Shape/Part/Compound (or a
    BuildPart-style holder with ``.part``), i.e. something the immediate
    selection helpers operate on — as opposed to a selector-DSL value
    (None / Axis / str / number / tuple / SelectQuery / GeometrySelect / a
    pending `selector.…` chain).

    Duck-typed like the rest of cadkit (`_as_part` / `_flatten_solids`):
    resolved shapes expose ``.faces``/``.solids``, and a ShapeList exposes
    ``.filter_by`` (its single-element attribute proxy hides ``.faces`` for
    multi-element selections, so probe a ShapeList-only method too). Axis,
    Vector and the selector-DSL classes expose none of these, so a selector
    argument can never be misread as a part.
    """
    if x is None or (isinstance(x, (str, int, float, bool, tuple, list, dict, SelectQuery, GeometrySelect, SelectorChain)) and not isinstance(x, ShapeList)):  # a ShapeList is a list (bd) and a selection
        return False
    p = _as_part(x)
    return hasattr(p, "faces") or hasattr(p, "solids") or hasattr(p, "filter_by")


_DIR_SHORTHANDS = {
    "x": (1.0, 0.0, 0.0), "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0),
    "y": (0.0, 1.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0),
    "z": (0.0, 0.0, 1.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0),
}


def _unit_dir(value, label):
    """A unit direction as ``[x, y, z]`` floats. Accepts the ``"+z"``/``"-x"``
    shorthand strings (bare ``"z"`` = positive), an Axis (contributes its
    direction), a Vector, or an (x, y, z) triple. Rejects zero vectors."""
    if isinstance(value, str):
        d = _DIR_SHORTHANDS.get(value.strip().lower())
        if d is None:
            raise SelectionError(
                f"{label}: unknown direction {value!r} — use '+x'/'-x'/'+y'/'-y'/'+z'/'-z' or an (x, y, z) triple."
            )
        return [d[0], d[1], d[2]]
    v = _direction3(value, label)
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-9:
        raise SelectionError(f"{label}: direction must be non-zero.")
    return [v[0] / n, v[1] / n, v[2] / n]


class _Cond:
    """One .where() condition (built by Q.*) — wraps the IR QueryPred dict."""

    def __init__(self, data):
        self._data = data

    def __repr__(self):
        return f"Q<{self._data!r}>"


class _Order:
    """A By.* key with an explicit direction, for .order_by()."""

    def __init__(self, key_data, direction):
        self._key = key_data
        self._dir = direction

    def __repr__(self):
        return f"By<{self._key!r}>.{self._dir}()"


class _Key:
    """One orderable property (built by By.*): pass to .extreme()/.order_by().
    .asc()/.desc() pick the .order_by() direction (default ascending)."""

    def __init__(self, data):
        self._data = data

    def asc(self):
        return _Order(self._data, "asc")

    def desc(self):
        return _Order(self._data, "desc")

    def __repr__(self):
        return f"By<{self._data!r}>"


class SelectorChain:
    """A PENDING selector query — filter/order it, then finish with
    .one()/.all()/.take(n). Chains are immutable (every step returns a new
    chain); an unfinished chain is not persistable — Body features and mate
    sides both require the finished form."""

    def __init__(self, body, source, steps):
        self._body = body
        self._source = source
        self._steps = steps

    def _extend(self, step):
        return SelectorChain(self._body, self._source, self._steps + [step])

    def where(self, cond):
        """Keep only candidates satisfying one Q.* condition (chain several
        .where() calls to AND them)."""
        if not isinstance(cond, _Cond):
            raise SelectionError(
                f".where(...): expected a Q.* condition (Q.normal('+z'), Q.radius(3), ...); got {cond!r}"
            )
        return self._extend({"step": "where", "pred": cond._data})

    def order_by(self, key, key2=None, key3=None):
        """Reorder candidates by By.* properties (ascending by default; use
        .desc()). Ties keep the engine's deterministic default order."""
        orders = []
        for k in (key, key2, key3):
            if k is None:
                continue
            if isinstance(k, _Key):
                orders.append({"by": k._data, "dir": "asc"})
            elif isinstance(k, _Order):
                orders.append({"by": k._key, "dir": k._dir})
            else:
                raise SelectionError(
                    f".order_by(...): expected By.* keys (By.area().desc(), ...); got {k!r}"
                )
        if not orders:
            raise SelectionError(".order_by(...): pass at least one By.* key.")
        return self._extend({"step": "order-by", "keys": orders})

    def extreme(self, by, side=None, tolerance=None):
        """Keep only the candidates whose By.* value ties the extreme:
        ``.extreme(By.center('+z'), 'max')`` = the highest one(s). This is a
        FILTER (facing '+z' is not the same as being highest)."""
        if not isinstance(by, _Key):
            raise SelectionError(f".extreme(by, side): by must be a By.* key; got {by!r}")
        if side not in ("min", "max"):
            raise SelectionError(f".extreme(by, side): side must be 'min' or 'max'; got {side!r}")
        step = {"step": "extreme", "by": by._data, "side": side}
        if tolerance is not None:
            step["tolerance"] = _num(tolerance, ".extreme(tolerance)")
        return self._extend(step)

    def nearest(self, point):
        """Reorder candidates by distance to a body-local point — combine
        with .take(1) for an explicit 'closest one' pick."""
        return self._extend({"step": "nearest", "point": _point3(point, ".nearest(point)")})

    def one(self):
        """FINISH: the query must match exactly ONE entity — zero or several
        matches mean the model and the intent disagree (build error)."""
        return self._finish({"mode": "one"})

    def all(self):
        """FINISH: keep every match as a set (hole groups, edge loops, batch
        targets). Zero matches is still a build error."""
        return self._finish({"mode": "all"})

    def take(self, count):
        """FINISH: explicitly take the first `count` matches in the final
        deterministic order. Never raises an ambiguity error — the pick is
        part of the query."""
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise SelectionError(f".take(count): count must be a positive integer; got {count!r}")
        return self._finish({"mode": "take", "count": count})

    def _finish(self, take):
        query = SelectQuery({"source": self._source, "steps": self._steps, "take": take})
        if self._body is None:
            return query
        return GeometrySelect(self._body, query)

    def __repr__(self):
        head = f"selector.on({self._body!r})" if self._body is not None else "selector"
        return f"<pending {head} query — finish with .one()/.all()/.take(n)>"


class _BoundSelector:
    """``selector.on("lid")`` — the same faces()/edges()/feature() entry
    points, with every finished query bound to the body (a GeometrySelect,
    ready for mate(move=..., ref=...))."""

    def __init__(self, body):
        self._body = body

    def faces(self):
        return SelectorChain(self._body, {"from": "faces"}, [])

    def edges(self):
        return SelectorChain(self._body, {"from": "edges"}, [])

    def feature(self, name):
        if not isinstance(name, str) or not name:
            raise SelectionError(
                f"selector.on({self._body!r}).feature(name): expected a non-empty feature-name string; got {name!r}"
            )
        return SelectorChain(self._body, {"from": "feature", "name": name}, [])

    def __repr__(self):
        return f"selector.on({self._body!r})"


# ---- Q: per-entity conditions ---------------------------------------------

_SURFACE_KINDS = ("plane", "cylinder", "cone", "sphere", "torus", "other")
_CURVE_KINDS = ("line", "circle", "ellipse", "bezier", "bspline", "other")


def _q_normal(direction, tolerance=None):
    """Faces whose OUTWARD normal points along `direction` (signed; default
    tolerance 5°). '+z' selects upward-facing faces, not 'the top face' —
    combine with .extreme(By.center('+z'), 'max') for the highest one."""
    d = {"pred": "normal", "dir": _unit_dir(direction, "Q.normal(direction)")}
    if tolerance is not None:
        d["toleranceDeg"] = _num(tolerance, "Q.normal(tolerance)")
    return _Cond(d)


def _q_axis(direction, tolerance=None):
    """Cylinder/cone faces and circular edges whose rotation axis is parallel
    to `direction` (unsigned — axes carry no sign; default tolerance 1°)."""
    d = {"pred": "axis", "dir": _unit_dir(direction, "Q.axis(direction)")}
    if tolerance is not None:
        d["toleranceDeg"] = _num(tolerance, "Q.axis(tolerance)")
    return _Cond(d)


def _q_surface(kind):
    """Faces of one analytic surface kind: 'plane' / 'cylinder' / 'cone' /
    'sphere' / 'torus' / 'other'."""
    return _Cond({"pred": "surface", "surface": _enum_str(kind, _SURFACE_KINDS, "Q.surface(kind)")})


def _q_curve(kind):
    """Edges of one curve kind: 'line' / 'circle' / 'ellipse' / 'bezier' /
    'bspline' / 'other'."""
    return _Cond({"pred": "curve", "curve": _enum_str(kind, _CURVE_KINDS, "Q.curve(kind)")})


def _q_radius(value, tolerance=None):
    """Cylinder faces / circular edges with radius `value` (± tolerance,
    default ±0.001 mm)."""
    d = {"pred": "radius", "value": _num(value, "Q.radius(value)")}
    if tolerance is not None:
        d["tolerance"] = _num(tolerance, "Q.radius(tolerance)")
    return _Cond(d)


def _q_area(min=None, max=None):
    """Faces whose area (mm²) lies in [min, max] — pass min=, max=, or both."""
    d = {"pred": "area"}
    if min is not None:
        d["min"] = _num(min, "Q.area(min)")
    if max is not None:
        d["max"] = _num(max, "Q.area(max)")
    if len(d) == 1:
        raise SelectionError("Q.area(): pass min= and/or max=.")
    return _Cond(d)


def _q_length(min=None, max=None):
    """Edges whose length (mm) lies in [min, max] — pass min=, max=, or both."""
    d = {"pred": "length"}
    if min is not None:
        d["min"] = _num(min, "Q.length(min)")
    if max is not None:
        d["max"] = _num(max, "Q.length(max)")
    if len(d) == 1:
        raise SelectionError("Q.length(): pass min= and/or max=.")
    return _Cond(d)


def _q_center(axis, value, tolerance=None):
    """Entities whose center coordinate along a principal axis ('x'/'y'/'z'
    or Axis.X/Y/Z) equals `value` (± tolerance, default ±0.001 mm)."""
    if value is None:
        raise SelectionError("Q.center(axis, value): value is required.")
    d = {"pred": "center", "axis": _axis_name(axis, "Q.center(axis)"), "value": _num(value, "Q.center(value)")}
    if tolerance is not None:
        d["tolerance"] = _num(tolerance, "Q.center(tolerance)")
    return _Cond(d)


def _q_distance(point, max=None):
    """Entities whose center lies within `max` mm of a body-local point."""
    if max is None:
        raise SelectionError("Q.distance(point, max=...): max radius (mm) is required.")
    m = _num(max, "Q.distance(max)")
    if m <= 0:
        raise SelectionError(f"Q.distance(max): expected a positive radius; got {max!r}")
    return _Cond({"pred": "distance", "point": _point3(point, "Q.distance(point)"), "max": m})


def _q_internal():
    """Cylinder/cone walls of holes and bores (surface normal points toward
    the axis) — the walls material was removed from."""
    return _Cond({"pred": "internal"})


def _q_external():
    """Cylinder/cone walls of bosses and pins (surface normal points away
    from the axis)."""
    return _Cond({"pred": "external"})


def _cond_list(items, label):
    conds = []
    for c in items:
        if c is None:
            continue
        if not isinstance(c, _Cond):
            raise SelectionError(f"{label}: expected Q.* conditions; got {c!r}")
        conds.append(c)
    if not conds:
        raise SelectionError(f"{label}: pass at least one Q.* condition.")
    return conds


def _q_all(cond, cond2=None, cond3=None, cond4=None, cond5=None, cond6=None):
    """All of the given conditions (AND) — equivalent to chained .where()."""
    conds = _cond_list((cond, cond2, cond3, cond4, cond5, cond6), "Q.all")
    return _Cond({"pred": "all", "preds": [c._data for c in conds]})


def _q_any(cond, cond2=None, cond3=None, cond4=None, cond5=None, cond6=None):
    """Any of the given conditions (OR)."""
    conds = _cond_list((cond, cond2, cond3, cond4, cond5, cond6), "Q.any")
    return _Cond({"pred": "any", "preds": [c._data for c in conds]})


def _q_not(cond):
    """Negate one condition."""
    if not isinstance(cond, _Cond):
        raise SelectionError(f"Q.not_(...): expected a Q.* condition; got {cond!r}")
    return _Cond({"pred": "not", "inner": cond._data})


def Q(condition=None):
    raise SelectionError(
        "Q is a namespace — use Q.normal('+z'), Q.axis('z'), Q.surface('cylinder'), Q.radius(3), "
        "Q.area(min=...), Q.length(max=...), Q.center('z', 16), Q.distance(point, max=...), "
        "Q.internal(), Q.external(), Q.all(...), Q.any(...), Q.not_(...)."
    )


Q.normal = _q_normal
Q.axis = _q_axis
Q.surface = _q_surface
Q.curve = _q_curve
Q.radius = _q_radius
Q.area = _q_area
Q.length = _q_length
Q.center = _q_center
Q.distance = _q_distance
Q.internal = _q_internal
Q.external = _q_external
Q.all = _q_all
Q.any = _q_any
Q.not_ = _q_not


# ---- By: orderable properties ----------------------------------------------


def _by_area():
    """Face area (mm²)."""
    return _Key({"key": "area"})


def _by_radius():
    """Cylinder-face / circular-edge radius (mm)."""
    return _Key({"key": "radius"})


def _by_length():
    """Edge length (mm)."""
    return _Key({"key": "length"})


def _by_center(direction):
    """Signed projection of the entity center onto `direction` ('+z', Axis,
    Vector, or triple) — By.center('+z') with side='max' means highest."""
    return _Key({"key": "center", "dir": _unit_dir(direction, "By.center(direction)")})


def _by_distance(point):
    """Distance (mm) from the entity center to a body-local point."""
    return _Key({"key": "distance", "point": _point3(point, "By.distance(point)")})


def By(key=None):
    raise SelectionError(
        "By is a namespace — use By.area(), By.radius(), By.length(), By.center('+z'), "
        "By.distance((x, y, z)); add .asc()/.desc() inside .order_by()."
    )


By.area = _by_area
By.radius = _by_radius
By.length = _by_length
By.center = _by_center
By.distance = _by_distance


# ---- selector: query entry points ------------------------------------------


def _selector_faces():
    """Start an unbound face query (Body features): selector.faces()...."""
    return SelectorChain(None, {"from": "faces"}, [])


def _selector_edges():
    """Start an unbound edge query (Body features): selector.edges()...."""
    return SelectorChain(None, {"from": "edges"}, [])


def _selector_feature(name):
    """Start from an authored Body feature's match set: selector.feature("bores")...."""
    if not isinstance(name, str) or not name:
        raise SelectionError(f"selector.feature(name): expected a non-empty feature-name string; got {name!r}")
    return SelectorChain(None, {"from": "feature", "name": name}, [])


def _selector_on(body):
    """Bind the chain to a body for assembly use:
    selector.on("plate").feature("bores").nearest((20, 10, 4)).take(1)."""
    if not isinstance(body, str) or not body:
        raise SelectionError(f"selector.on(body): body must be a non-empty body-name string; got {body!r}")
    return _BoundSelector(body)


def selector(body=None):
    raise SelectionError(
        "selector is a namespace — start a query with selector.faces()/.edges()/.feature(name) "
        "(Body features), or bind to a body with selector.on(body).faces()... (mate move/ref)."
    )


selector.faces = _selector_faces
selector.edges = _selector_edges
selector.feature = _selector_feature
selector.on = _selector_on
# ---- measure.py ----


import math


# --------------------------------------------------------------------------- #
# Measurement (measure.*)                                                     #
# --------------------------------------------------------------------------- #
#
# Read dimensions back OFF a built solid, in the vocabulary a drawing uses:
# where the flat faces sit, where the bores sit, how far apart two faces are,
# how steep a ramp is.
#
# Why this exists: bounding_box() and volume are AGGREGATES. They read
# identical for a part whose feature is mirrored, cut into the wrong face, or
# cut to the wrong depth — a part can match every one of them and still be the
# wrong shape. Checking a drawing dimension means measuring THAT dimension, and
# doing it by hand (walking .faces() and filtering on .center()) is exactly
# where it goes wrong: a filter one condition too loose silently averages an
# unrelated face into the answer and returns a number that is wrong but
# plausible. These helpers own the selection so a check cannot get it wrong.
#
#     measure.planes(model, "Z")           every face perpendicular to Z, grouped
#     measure.plane_at(model, "Z", 44)     that plane, or None when it is absent
#     measure.cylinders(model, radius=13)  bores: radius, axis, axis position
#     measure.cylinders(model, include_partial=True)   + arcs (R rounds, slot
#                                          ends, breached rims): radius exact,
#                                          no position — see CylinderGroup
#     measure.slopes(model)                ramps: tilt from horizontal
#     measure.walls(model)                 material BETWEEN two opposed faces —
#                                          the drawing's WALL THK (see the LIMIT
#                                          in its docstring: proved pairs only)
#     measure.edges(model)                 every EDGE, grouped: rims, corner
#                                          rounds, straight runs — radius, axis,
#                                          station, length, count (see EdgeGroup)
#     measure.edges(model, kind="circle", radius=8)   the R8 rings, if any
#     measure.edges_at(model, "X", 69, radius=16.5)   the ring at that station —
#                                          which edge, named by geometry, never
#                                          by an index into .edges()
#     measure.span(model, "Z")             overall extent along one axis
#     measure.step(model, "Z", 50, 44)     6.0 — raises if either plane is absent
#     measure.interference(model)          bodies occupying the same space
#     measure.escape(lid, box, pull=(0,0,5), slack={"Y": (-1, 1)})
#                                          does a latched part come free along a
#                                          pull, wandering inside its free play?
#     measure.report(model)                all of the above as one printable block
#
# Everything above except `interference` reads ONE body at a time, which leaves
# a whole class of defect invisible: a part can satisfy every single-body
# dimension and still be impossible because two bodies pass through each other.
# `interference` is the only reader that compares bodies, and `report` runs it.
#
# Every lookup takes `tol` (default 1e-3 mm): a drawing dimension is exact, the
# geometry realising it is not, so comparisons are windowed rather than exact.
# Anything these cannot resolve is reported as unresolved rather than guessed —
# a measurement that quietly invents a number is worse than no measurement.

_MEASURE_AXES = ("X", "Y", "Z")
_MEASURE_TOL = 1e-3


def _measure_axis_index(axis) -> int:
    key = str(axis).strip().upper()
    if key not in _MEASURE_AXES:
        raise ValueError(f"measure: axis must be one of X, Y, Z — got {axis}")
    return _MEASURE_AXES.index(key)


def _measure_vec(vec):
    return (vec.X, vec.Y, vec.Z)


def _measure_num(value, places: int = 4):
    """Trim float noise so a printed dimension reads like the drawing's."""
    rounded = round(value + 0.0, places)
    if rounded == int(rounded):
        return int(rounded)
    return rounded


_SOLVED_WORLD = {}


def _measure_posed_geometry(body):
    """A body's geometry where the assembly put it (solved pose applied), or as built when
    nothing moved it."""
    geometry = getattr(body, "geometry", None)
    shape = geometry if geometry is not None else body
    name = getattr(body, "name", None)
    loc = _SOLVED_WORLD.get(name) if name is not None else None
    if loc is None:
        return shape
    return loc * _as_part(shape)


def _measure_faces(obj):
    """Faces of a Model (bodies in their solved poses), a Body, a BuildPart or a raw Part/Compound."""
    bodies = getattr(obj, "bodies", None)
    if bodies is not None:
        out = []
        for body in bodies:
            out.extend(_measure_faces(_measure_posed_geometry(body)))
        return out
    geometry = getattr(obj, "geometry", None)
    if geometry is not None:
        obj = geometry
    return list(_as_part(obj).faces())


def _measure_edges(obj):
    """Edges of a Model, a Body, a BuildPart or a raw Part/Compound."""
    bodies = getattr(obj, "bodies", None)
    if bodies is not None:
        out = []
        for body in bodies:
            out.extend(_measure_edges(_measure_posed_geometry(body)))
        return out
    geometry = getattr(obj, "geometry", None)
    if geometry is not None:
        obj = geometry
    return list(_as_part(obj).edges())


def _measure_bounds(obj):
    """Overall (min, max) of a Model / Body / BuildPart, as world tuples.

    Deliberately NOT a fuse: a multi-body model's overall box is the union of its
    bodies' boxes, and unioning three solids just to read a bounding box costs a
    full boolean (measured ~14 s on a five-body swept part) and can fail outright
    on shapes that never needed to touch.
    """
    bodies = getattr(obj, "bodies", None)
    if bodies is not None:
        boxes = [_measure_bounds(_measure_posed_geometry(body)) for body in bodies]
        if not boxes:
            raise ValueError("measure: the model has no bodies")
        low = tuple(min(b[0][i] for b in boxes) for i in range(3))
        high = tuple(max(b[1][i] for b in boxes) for i in range(3))
        return low, high
    geometry = getattr(obj, "geometry", None)
    if geometry is not None:
        obj = geometry
    box = _as_part(obj).bounding_box()
    return _measure_vec(box.min), _measure_vec(box.max)


def _measure_body_parts(obj):
    """`(name, part)` per body — the unit interference is measured between."""
    bodies = getattr(obj, "bodies", None)
    if bodies is not None:
        out = []
        index = 0
        for body in bodies:
            index += 1
            name = getattr(body, "name", None)
            out.append((str(name or f"body_{index}"), _as_part(_measure_posed_geometry(body))))
        return out
    name = getattr(obj, "name", None)
    geometry = getattr(obj, "geometry", None)
    return [(str(name or "part"), _as_part(geometry if geometry is not None else obj))]


def _measure_shared_volume(part_a, part_b):
    """`(volume, min, max)` of what two parts have in common, or None.

    Contact is not interference: two faces meeting exactly share a FACE, whose
    volume is zero, so a design that seats one part against another reads clean
    here. Only material occupying the same space at once produces a number.
    Never raises — a probe that cannot answer must not break the build.
    """
    try:
        common = part_a & part_b
        solids = list(common.solids())
    except Exception:
        return None
    if not solids:
        return None
    volume = 0.0
    for solid in solids:
        try:
            volume += float(solid.volume)
        except Exception:
            return None
    if volume <= 0.0:
        return None
    try:
        box = common.bounding_box()
    except Exception:
        return None
    return volume, _measure_vec(box.min), _measure_vec(box.max)


class InterferencePair:
    """Two bodies occupying the same space at once, and by how much."""

    def __init__(self, a: str, b: str, volume: float, low, high):
        self.a = a
        self.b = b
        self.volume = volume
        self.min = low
        self.max = high

    def __repr__(self) -> str:
        return (
            f"interference {self.a} & {self.b}: {_measure_num(self.volume, 2)} mm3 shared at "
            f"X[{_measure_num(self.min[0])},{_measure_num(self.max[0])}] "
            f"Y[{_measure_num(self.min[1])},{_measure_num(self.max[1])}] "
            f"Z[{_measure_num(self.min[2])},{_measure_num(self.max[2])}]"
        )


class EscapeResult:
    """What `measure.escape` found: whether the moving part comes free, and by which route.

    ``free`` — True when some admissible offset lets the part travel the whole pull meeting
    no printable material. ``route`` — that offset (x, y, z), or for a held part the offset
    whose pull was least obstructed. ``volume`` / ``depth`` / ``at`` — on that best route,
    the largest shared volume met, the thickest the blocking material reads along the pull
    (mm) and how far into the pull it happened. ``slivers`` — True when the best route met
    material, but all of it thinner than ``printable`` along the pull (a nozzle cannot print
    it, so it holds nothing). ``tried`` / ``admissible`` — offsets sampled / offsets that are
    free play at rest (no overlap before pulling). Offsets are tried nearest-first and the
    search stops at the first clean escape, so ``tried`` can be fewer than were sampled.
    """

    def __init__(self, free, route, volume, depth, at, slivers, tried, admissible, pull):
        self.free = free
        self.route = route
        self.volume = volume
        self.depth = depth
        self.at = at
        self.slivers = slivers
        self.tried = tried
        self.admissible = admissible
        self.pull = pull

    def __repr__(self) -> str:
        off = "(" + ", ".join(str(_measure_num(v, 3)) for v in self.route) + ")"
        pull = "(" + ", ".join(str(_measure_num(v, 3)) for v in self.pull) + ")"
        head = f"escape along {pull} ({self.admissible} of {self.tried} offsets tried were free play): "
        if self.free and self.slivers:
            return (head + f"FREE — offset {off}, then the pull meets only slivers thinner than a nozzle "
                    f"(deepest {_measure_num(self.depth, 3)} mm, {_measure_num(self.volume, 3)} mm3 at "
                    f"{_measure_num(self.at, 3)} mm): nothing printable holds it")
        if self.free:
            return head + f"FREE — offset {off}, then the whole pull meets nothing"
        return (head + f"HELD — best route offset {off} still pushes through {_measure_num(self.volume, 3)} mm3, "
                f"{_measure_num(self.depth, 3)} mm deep along the pull, {_measure_num(self.at, 3)} mm into it")


class PlaneGroup:
    """Coplanar faces perpendicular to one world axis — one drawing-style
    "this face sits at X" reading. `facing` is which way the material's outside
    points: "+", "-", or "±" when both share the offset."""

    def __init__(self, axis, offset, count, area, facing):
        self.axis = axis
        self.offset = offset
        self.count = count
        self.area = area
        self.facing = facing

    def __repr__(self):
        offset = _measure_num(self.offset)
        return f"plane {self.axis}={offset} facing {self.facing} x{self.count} area {round(self.area, 1)}"


class CylinderGroup:
    """A cylindrical face family — a bore, a boss, a pin, or (when `full` is
    False) an ARC: a fillet round, a slot end, a rim a slot cut open.

    `full` is whether the face wraps a whole turn around its axis, and it
    decides what this group can answer. A full tube's centroid lies on its
    axis, so `position` holds the axis line's two coordinates perpendicular to
    `axis`, in world order, and `at()` works. An arc's does not, and the face
    record carries no surface axis to recover it from — so `position` is None,
    `at()` raises rather than inventing a number, and `axis` itself is None
    unless the face's own extent identified it. Radius and count are exact
    either way, which is what a drawing's R dimension asks for.
    """

    def __init__(self, radius, axis, position, count, area, sweep=None, full=True):
        self.radius = radius
        self.axis = axis
        self.position = position
        self.count = count
        self.area = area
        self.sweep = sweep
        self.full = full

    def at(self, axis):
        """This axis line's coordinate along one of the two perpendicular axes —
        `bore.at("Z")` is the bore height a drawing dimensions."""
        if self.position is None or self.axis is None:
            raise ValueError(
                "measure: this is a partial cylinder (an arc, not a whole tube) — its centroid is "
                "off the axis and the face carries no axis to read, so it has no position to "
                "report. Dimension it another way: its own boundary CIRCLE does carry a centre "
                "(measure.edges(shape, radius=<r>) — an edge record keeps the arc centre this face "
                "record lacks), or the flat faces it runs between (measure.planes / measure.step), "
                "or the span it bounds (measure.span)."
            )
        index = _measure_axis_index(axis)
        own = _measure_axis_index(self.axis)
        if index == own:
            raise ValueError(
                f"measure: a {self.axis} axis has no single {axis} position — it runs along {axis}"
            )
        perpendicular = [i for i in range(3) if i != own]
        return self.position[perpendicular.index(index)]

    def __repr__(self):
        radius = "?" if self.radius is None else _measure_num(self.radius)
        if self.position is not None:
            perpendicular = [a for a in _MEASURE_AXES if a != self.axis]
            first = perpendicular[0].lower() + str(_measure_num(self.position[0]))
            second = perpendicular[1].lower() + str(_measure_num(self.position[1]))
            return f"cylinder r{radius} {self.axis} @ {first} {second} x{self.count}"
        sweep = "?" if self.sweep is None else _measure_num(math.degrees(self.sweep), 1)
        if self.full:
            # A whole tube whose axis is not X, Y or Z: the radius is a real
            # bore diameter, the axis is one this reader cannot name.
            return f"cylinder r{radius} sweep {sweep} deg x{self.count} (axis not X/Y/Z — no position)"
        return f"arc r{radius} {self.axis or 'axis?'} sweep {sweep} deg x{self.count} (no axis position)"


class SlopeGroup:
    """Planar faces that are NOT perpendicular to a world axis, grouped by
    normal — the drawing's angled edges. `tilt` is degrees from horizontal, so a
    19° ramp reads 19.0."""

    def __init__(self, normal, tilt, count, area):
        self.normal = normal
        self.tilt = tilt
        self.count = count
        self.area = area

    def __repr__(self):
        tilt = round(self.tilt, 2)
        normal = ", ".join(str(_measure_num(v, 3)) for v in self.normal)
        return f"slope {tilt} deg from horizontal normal ({normal}) x{self.count} area {round(self.area, 1)}"


class WallGroup:
    """One WALL: two opposed surfaces with material between them, and the
    thickness a drawing's `WALL THK` dimensions.

    `kind` is how the pair was found. "slab" is two parallel planar faces facing
    away from each other with nothing between them along that axis — a plate's
    thickness, a tray's floor, the flat run of a moulded wall. "tube" is two
    coaxial full cylinders — a tube's own wall (O28/O22 reads 3), a boss around
    a bore.

    `low`/`high` are the two surfaces: offsets along `axis` for a slab, radii
    about `axis` for a tube. `thickness` is always `high - low`.
    """

    def __init__(self, thickness, kind, axis, low, high, count, area, position=None):
        self.thickness = thickness
        self.kind = kind
        self.axis = axis
        self.low = low
        self.high = high
        self.count = count
        self.area = area
        self.position = position

    def __repr__(self):
        thickness = _measure_num(self.thickness)
        low, high = _measure_num(self.low), _measure_num(self.high)
        if self.kind == "tube":
            where = ""
            if self.position is not None:
                perpendicular = [a for a in _MEASURE_AXES if a != self.axis]
                where = (
                    f" @ {perpendicular[0].lower()}{_measure_num(self.position[0])}"
                    f" {perpendicular[1].lower()}{_measure_num(self.position[1])}"
                )
            return f"wall {thickness} tube {self.axis} r{low}..r{high}{where} x{self.count}"
        return f"wall {thickness} slab {self.axis} {low}..{high} x{self.count} area {round(self.area, 1)}"


class EdgeGroup:
    """Edges that a drawing names once: a bore's rim, the four corner rounds of
    a plate, the vertical edges of a boss.

    This is the reader for the question the face readers cannot answer — WHICH
    EDGE. `planes`/`cylinders` say where the surfaces are, but a fillet callout
    points at a circle, and picking it out by hand (walking `.edges()`, printing
    them one at a time, filtering on a centre) is the same trap `walls` was
    built to close one dimension up: one condition too loose and an unrelated
    edge joins the answer.

    `kind` decides what a group can answer:

    "circle"  a COMPLETE ring — a hole's mouth, a boss's rim, a shoulder circle
              where one diameter steps to the next. `radius` is the drawing's
              R/Ø, `axis` the world axis its plane's normal runs along (the one
              a bore through it would run along), and `offset` where that plane
              sits along `axis` — the ring's STATION, which is how a shaft's
              drawing dimensions it.
    "arc"     PART of a ring: a corner round's edge, a slot end, a rim an open
              pocket breached. Same fields, plus `sweep` (radians of wrap) —
              a 90 deg corner blend reads 1.5708.
    "line"    a straight edge. `axis` is the world axis it RUNS along, None when
              it runs along none of them; `direction` carries the unit vector
              either way. `length` is the drawing's linear dimension.
    "curve"   everything else — ELLIPSE, BSPLINE, an involute tooth flank.
              `curve` names the kernel's own type. There is no radius, so where
              it sits is `min`/`max` and nothing finer.

    `count` is how many EDGES the group holds; `rings` (circular only) how many
    distinct circles they form. The two differ on purpose: a ring the kernel
    split at a seam is TWO edges and ONE ring, while four identical holes' top
    rims are four edges and four rings. Where the group holds exactly one ring,
    `center` is that circle's centre and `at()` reads a coordinate off it; where
    it holds several, `center` is None and `at()` raises rather than averaging
    four hole positions into a fifth one that is not a hole. `at()` still
    answers for the group's OWN axis there, because every ring in a group shares
    a station — that is what it is grouped on.

    `length` is ONE edge's length when every edge in the group has the same one
    (always, for a line group — length is part of what groups them), None when
    they differ, as a seam-split ring's two arcs can. `total` is always the sum.
    `min`/`max` bound the whole group.
    """

    def __init__(self, kind, curve, count, total, length=None, radius=None, axis=None,
                 direction=None, offset=None, center=None, rings=None, sweep=None,
                 low=None, high=None):
        self.kind = kind
        self.curve = curve
        self.count = count
        self.total = total
        self.length = length
        self.radius = radius
        self.axis = axis
        self.direction = direction
        self.offset = offset
        self.center = center
        self.rings = rings
        self.sweep = sweep
        self.min = low
        self.max = high

    def at(self, axis):
        """This group's coordinate along one world axis — `rim.at("Z")` is the
        height a drawing dimensions a bore's mouth at.

        Raises rather than inventing one where the group has no single position
        there: several rings spread across the plane, a family of straight
        edges, a circle whose plane this reader cannot name an axis for."""
        index = _measure_axis_index(axis)
        if self.center is not None:
            return self.center[index]
        if self.offset is not None and self.axis == _MEASURE_AXES[index]:
            return self.offset
        if self.kind in ("circle", "arc"):
            if self.axis is None:
                why = (
                    "this circle's plane is not perpendicular to X, Y or Z, so measure cannot "
                    "name a station for it"
                )
                narrow = "read `center` off a group that holds a single ring"
            else:
                why = (
                    f"this group holds {self.rings} separate circles at {self.axis}="
                    f"{_measure_num(self.offset)}, and their {_MEASURE_AXES[index]} coordinates differ"
                )
                narrow = "narrow to one ring first with measure.edges_at(shape, axis, offset, radius=...)"
        else:
            why = "a straight/curved edge family has no centre to read a coordinate off"
            narrow = "narrow to the edges lying in one plane with measure.edges_at(shape, axis, offset)"
        raise ValueError(
            f"measure: no single {_MEASURE_AXES[index]} position for this edge group — {why}. "
            f"Read `min`/`max` for where the group as a whole sits, or {narrow}."
        )

    def _box(self):
        if self.min is None or self.max is None:
            return ""
        return (
            f" in X[{_measure_num(self.min[0])},{_measure_num(self.max[0])}]"
            f" Y[{_measure_num(self.min[1])},{_measure_num(self.max[1])}]"
            f" Z[{_measure_num(self.min[2])},{_measure_num(self.max[2])}]"
        )

    def __repr__(self):
        if self.kind in ("circle", "arc"):
            radius = "?" if self.radius is None else _measure_num(self.radius)
            axis = self.axis if self.axis is not None else "axis not X/Y/Z"
            if self.center is not None:
                where = " @ (" + ", ".join(str(_measure_num(v)) for v in self.center) + ")"
            elif self.offset is not None:
                where = f" @ {self.axis}={_measure_num(self.offset)}"
            else:
                where = " (no station — see EdgeGroup)"
            out = f"{self.kind} r{radius} {axis}{where} x{self.count}"
            if self.kind == "arc" and self.sweep is not None:
                out += f" sweep {_measure_num(math.degrees(self.sweep), 1)} deg"
            # Only when the two differ: a ring the kernel split at a seam is two
            # edges and one circle, and reading that as two rims is how a check
            # ends up asserting twice as many holes as the part has.
            if self.rings is not None and self.rings != self.count:
                out += f" ({self.rings} ring(s))"
            return out
        length = "?" if self.length is None else _measure_num(self.length)
        if self.kind == "line":
            if self.axis is not None:
                axis = self.axis
            elif self.direction is not None:
                axis = "dir (" + ", ".join(str(_measure_num(v, 3)) for v in self.direction) + ")"
            else:
                axis = "direction unreadable"
            return f"line {length} {axis} x{self.count}{self._box()}"
        return f"{str(self.curve).lower()} {length} x{self.count}{self._box()}"


def _measure_axis_normal_index(normal, tol: float = 1e-6):
    for index in range(3):
        if abs(abs(normal[index]) - 1.0) <= tol:
            return index
    return None


def _measure_collect_planes(faces, tol: float):
    buckets = {}
    skipped = 0
    for face in faces:
        if "PLANE" not in str(face.geom_type).upper():
            continue
        try:
            # normal_at() takes NO argument in this dialect — it is the normal at
            # the face centre, which is all a planar face has.
            normal = _measure_vec(face.normal_at())
            centre = _measure_vec(face.center())
        except Exception:
            skipped += 1
            continue
        index = _measure_axis_normal_index(normal)
        if index is None:
            continue
        offset = centre[index]
        key = (index, round(offset / max(tol, 1e-9)) if tol > 0 else offset)
        sign = "+" if normal[index] > 0 else "-"
        row = buckets.get(key)
        if row is None:
            buckets[key] = [index, offset, 1, face.area, sign]
        else:
            row[2] += 1
            row[3] += face.area
            if row[4] != sign:
                row[4] = "±"
    groups = []
    for key in buckets:
        index, offset, count, area, facing = buckets[key]
        groups.append(PlaneGroup(_MEASURE_AXES[index], offset, count, area, facing))
    groups.sort(key=lambda g: (g.axis, g.offset))
    return groups, skipped


_MEASURE_FULL_TURN = 2.0 * math.pi
# OCCT hands back a closed cylindrical face's U range as exactly [0, 2pi], so
# this only has to absorb float noise, not a modelling tolerance.
_MEASURE_SWEEP_TOL = 1e-6


def _measure_partial_axis(size, radius, sweep, area):
    """Which world axis a partial cylindrical face runs along, or None.

    An arc's bbox is NOT a diameter across the axis (that test is what names a
    full tube's axis), so the length has to come from the surface itself:
    area = radius * sweep * length for any cylindrical face, exactly. The axis
    is then the one world direction whose extent IS that length, with the other
    two inside a diameter. Ambiguous or unmatched — an arc trimmed off square,
    a face not running along X/Y/Z — answers None rather than picking one.
    """
    if radius is None or sweep is None or radius <= 0.0 or sweep <= 0.0:
        return None
    length = area / (radius * sweep)
    if length <= 0.0:
        return None
    span_tol = max(1e-6, 1e-4 * length)
    diameter = 2.0 * radius + max(1e-6, 1e-4 * radius)
    found = None
    for index in range(3):
        if abs(size[index] - length) > span_tol:
            continue
        if any(size[i] > diameter for i in range(3) if i != index):
            continue
        if found is not None:
            return None  # two axes fit — naming one would be a guess
        found = index
    return found


def _measure_surface_axis_index(face):
    """The world axis (0 / 1 / 2) a face of revolution's own axis runs along, or None when the
    surface can't say or its axis is not along X, Y or Z."""
    try:
        d = face.axis_of_rotation.direction
        comps = [abs(d.X), abs(d.Y), abs(d.Z)]
    except Exception:
        return None
    index = max(range(3), key=lambda i: comps[i])
    return index if comps[index] >= 1.0 - 1e-9 else None


def _measure_collect_cylinders(faces, tol: float):
    """`(full_groups, skipped, partial_groups)` — see CylinderGroup for what
    separates the two families and why a partial one carries no position."""
    buckets = {}
    skipped = 0
    partial = {}
    step = max(tol, 1e-9)

    def note_partial(radius, sweep, size, area, full):
        index = _measure_partial_axis(size, radius, sweep, area)
        axis = None if index is None else _MEASURE_AXES[index]
        key = (
            axis,
            None if radius is None else round(radius / step),
            None if sweep is None else round(sweep, 4),
            full,
        )
        row = partial.get(key)
        if row is None:
            partial[key] = [radius, axis, sweep, 1, area, full]
        else:
            row[3] += 1
            row[4] += area

    for face in faces:
        if "CYLINDER" not in str(face.geom_type).upper():
            continue
        try:
            box = face.bounding_box()
            size = _measure_vec(box.size)
            box_min = _measure_vec(box.min)
            box_max = _measure_vec(box.max)
            radius = face.radius
            sweep = face.sweep_angle
            area = face.area
        except Exception:
            # radius/sweep_angle raise on a kernel too old to report them, so
            # this lands every face in `skipped` and _measure_guard turns the
            # whole call into a loud tool failure — which is the honest answer.
            # Reading it as "this solid has no bores" is the one outcome a
            # measurement must never produce.
            skipped += 1
            continue
        # Is this face a whole bore, or a rounded corner? Ask how far it wraps
        # AROUND its axis: 2pi is a complete tube, anything less is a fillet
        # quadrant or a slot end. This used to be inferred from the area
        # centroid sitting on the bbox axis, which is only true when BOTH ends
        # are cut square: drill through a wall whose face leans 15 deg and the
        # mouth is an ellipse, so one side of the tube is longer and the
        # centroid moves off the axis (0.159 mm on the 24-01-10 L-stop's 2x O5)
        # while the face is still a full 360 deg tube. Those holes were filed
        # as fillets and vanished from the bore list, silently and while
        # rebuild's own census listed them — two readers, two answers.
        # KNOWN LIMIT: a bore the kernel splits into two half-faces at a seam
        # is two pi-spans, and each is judged partial on its own. Merging them
        # needs the axis position from the surface (the bbox of a HALF cylinder
        # is not centred on the axis), which the face record does not carry.
        #
        # Partial is NOT a synonym for irrelevant, which is why these are
        # collected rather than counted: a drawing's R dimensions land here in
        # bulk — every corner round, every slot end, and every outer rim an
        # open slot breached (a Ø108 disc cut by a U slot leaves a 5.68 rad
        # arc, and Ø108 is the drawing's headline dimension). Radius and count
        # are exact on an arc; only the axis POSITION is unreadable.
        if radius is None or sweep is None:
            note_partial(radius, sweep, size, area, full=False)
            continue
        if abs(sweep - _MEASURE_FULL_TURN) > _MEASURE_SWEEP_TOL:
            note_partial(radius, sweep, size, area, full=False)
            continue
        # A complete cylinder's bbox spans exactly one diameter across the axis
        # and is centred on it — however its ends are cut. So the axis is the
        # direction whose other two extents are both 2r, and the axis position
        # is the bbox midpoint there. (The centroid is NOT: see above.)
        diameter = 2.0 * radius
        fits = []
        for index in range(3):
            other = [i for i in range(3) if i != index]
            if all(abs(size[i] - diameter) <= max(1e-6, 1e-6 * diameter) for i in other):
                fits.append(index)
        axis_index = fits[0] if len(fits) == 1 else None
        if len(fits) > 1:
            # A tube exactly as long as it is wide (a Ø8 hole through an 8 mm plate) has a cubic bbox,
            # so every direction passes the test above and the first one, X, used to win. Ask the
            # surface for its axis instead; if it can't say, the face is reported unplaced, not guessed.
            axis_index = _measure_surface_axis_index(face)
        if axis_index is None:
            # A full bore, but not running along X, Y or Z — measure speaks
            # only those three axes, so it cannot name this one. It still gets
            # reported (radius and count are exact); what it lacks is a place.
            note_partial(radius, sweep, size, area, full=True)
            continue
        perpendicular = [i for i in range(3) if i != axis_index]
        position = (
            (box_min[perpendicular[0]] + box_max[perpendicular[0]]) / 2.0,
            (box_min[perpendicular[1]] + box_max[perpendicular[1]]) / 2.0,
        )
        key = (
            axis_index,
            round(radius / step),
            round(position[0] / step),
            round(position[1] / step),
        )
        row = buckets.get(key)
        if row is None:
            buckets[key] = [axis_index, radius, position, 1, area]
        else:
            row[3] += 1
            row[4] += area
    groups = []
    for key in buckets:
        axis_index, radius, position, count, area = buckets[key]
        groups.append(
            CylinderGroup(
                radius, _MEASURE_AXES[axis_index], position, count, area,
                sweep=_MEASURE_FULL_TURN, full=True,
            )
        )
    groups.sort(key=lambda g: (g.axis, g.radius, g.position))
    unplaced = []
    for key in partial:
        radius, axis, sweep, count, area, full = partial[key]
        unplaced.append(CylinderGroup(radius, axis, None, count, area, sweep=sweep, full=full))
    unplaced.sort(key=lambda g: (g.axis or "~", -1.0 if g.radius is None else g.radius, g.sweep or 0.0))
    return groups, skipped, unplaced


def _measure_collect_slopes(faces, tol: float):
    buckets = {}
    skipped = 0
    for face in faces:
        if "PLANE" not in str(face.geom_type).upper():
            continue
        try:
            normal = _measure_vec(face.normal_at())
        except Exception:
            skipped += 1
            continue
        if _measure_axis_normal_index(normal) is not None:
            continue
        vertical = min(1.0, max(-1.0, abs(normal[2])))
        tilt = math.degrees(math.acos(vertical))
        key = tuple(round(v, 4) for v in normal)
        row = buckets.get(key)
        if row is None:
            buckets[key] = [normal, tilt, 1, face.area]
        else:
            row[2] += 1
            row[3] += face.area
    groups = []
    for key in buckets:
        normal, tilt, count, area = buckets[key]
        groups.append(SlopeGroup(normal, tilt, count, area))
    groups.sort(key=lambda g: -g.area)
    return groups, skipped


def _measure_overlap1(a, b):
    """The overlap of two closed intervals, or None when they do not meet by more than noise."""
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    return (lo, hi) if hi - lo > 1e-6 else None


def _measure_subtract1(intervals, cut):
    """`intervals` with `cut` removed from each (a claim on part of an extent)."""
    out = []
    for lo, hi in intervals:
        if cut[1] <= lo or cut[0] >= hi:
            out.append((lo, hi))
            continue
        if cut[0] - lo > 1e-6:
            out.append((lo, cut[0]))
        if hi - cut[1] > 1e-6:
            out.append((cut[1], hi))
    return out


def _measure_wall_faces(faces, tol: float):
    """Per-face records for the wall pairing.

    Planar faces: ``(axis_index, offset, sign, box2, area)`` with ``box2`` the face's extent in
    the two perpendicular axes. Full cylinders: ``(axis_index, radius, position, extent, area)``
    with ``extent`` the face's span along its axis. Read here, not in the plane / cylinder
    collectors, so a bounding box is paid only by `walls()` (bbox reads are the expensive call
    at scale — see interference()).
    """
    planes, cylinders, skipped = [], [], 0
    for face in faces:
        kind = str(face.geom_type).upper()
        if "PLANE" in kind:
            try:
                normal = _measure_vec(face.normal_at())
                centre = _measure_vec(face.center())
                box = face.bounding_box()
                bmin, bmax = _measure_vec(box.min), _measure_vec(box.max)
                area = face.area
            except Exception:
                skipped += 1
                continue
            index = _measure_axis_normal_index(normal)
            if index is None:
                continue
            perp = [i for i in range(3) if i != index]
            box2 = ((bmin[perp[0]], bmax[perp[0]]), (bmin[perp[1]], bmax[perp[1]]))
            planes.append((index, centre[index], "+" if normal[index] > 0 else "-", box2, area))
        elif "CYLINDER" in kind:
            try:
                box = face.bounding_box()
                size = _measure_vec(box.size)
                bmin, bmax = _measure_vec(box.min), _measure_vec(box.max)
                radius = face.radius
                sweep = face.sweep_angle
                area = face.area
            except Exception:
                skipped += 1
                continue
            if radius is None or sweep is None or abs(sweep - _MEASURE_FULL_TURN) > _MEASURE_SWEEP_TOL:
                continue
            diameter = 2.0 * radius
            axis_index = None
            for index in range(3):
                other = [i for i in range(3) if i != index]
                if all(abs(size[i] - diameter) <= max(1e-6, 1e-6 * diameter) for i in other):
                    axis_index = index
                    break
            if axis_index is None:
                continue
            perp = [i for i in range(3) if i != axis_index]
            position = ((bmin[perp[0]] + bmax[perp[0]]) / 2.0, (bmin[perp[1]] + bmax[perp[1]]) / 2.0)
            cylinders.append((axis_index, radius, position, (bmin[axis_index], bmax[axis_index]), area))
    return planes, cylinders, skipped


def _measure_collect_walls(faces, tol: float):
    planes, cylinders, skipped = _measure_wall_faces(faces, tol)
    _cyl_groups, cylinder_skipped, arcs = _measure_collect_cylinders(faces, tol)
    step = max(tol, 1e-9)

    def snap(value):
        """A thickness is a DIFFERENCE of two measured coordinates, so it carries
        both their float noise: the same 6 mm wall read off two faces came back
        5.999999999999986 on one and 6.0 on another, and a check comparing the
        set of thicknesses saw two walls. Snap to the same tolerance grid the
        rest of this module buckets on, so equal walls compare equal."""
        return round(round(value / step) * step, 9)

    found = {}

    def record(kind, axis, low, high, count, area, position=None):
        thickness = snap(high - low)
        key = (kind, axis, thickness, round(low / step), round(high / step),
               None if position is None else (round(position[0] / step), round(position[1] / step)))
        row = found.get(key)
        if row is None:
            found[key] = [thickness, kind, axis, low, high, count, area, position]
        else:
            row[5] += count
            row[6] += area

    for axis_index in range(3):
        rows = sorted([f for f in planes if f[0] == axis_index], key=lambda f: f[1])
        for i, lower in enumerate(rows):
            if lower[2] != "-":
                continue
            for upper in rows[i + 1:]:
                if upper[2] != "+":
                    continue
                thickness = upper[1] - lower[1]
                if thickness <= tol:
                    continue
                if _measure_overlap1(lower[3][0], upper[3][0]) is None or _measure_overlap1(lower[3][1], upper[3][1]) is None:
                    continue
                record("slab", _MEASURE_AXES[axis_index], lower[1], upper[1], 2, lower[4] + upper[4])
                break

    coaxial = {}
    for face in cylinders:
        key = (face[0], round(face[2][0] / step), round(face[2][1] / step))
        coaxial.setdefault(key, []).append(face)
    for key in coaxial:
        rows = sorted(coaxial[key], key=lambda f: f[1])
        for i, inner in enumerate(rows):
            remaining = [inner[3]]
            for outer in rows[i + 1:]:
                thickness = outer[1] - inner[1]
                if thickness <= tol or not remaining:
                    continue
                for span in list(remaining):
                    ov = _measure_overlap1(span, outer[3])
                    if ov is None:
                        continue
                    record("tube", _MEASURE_AXES[inner[0]], inner[1], outer[1], 2, inner[4] + outer[4], position=inner[2])
                    remaining = _measure_subtract1(remaining, ov)
    walls = [WallGroup(*row) for row in found.values()]
    walls.sort(key=lambda w: (w.thickness, w.kind, w.axis, w.low))
    return walls, skipped + cylinder_skipped, arcs


_MEASURE_EDGE_KINDS = ("circle", "arc", "line", "curve")


def _measure_unit(vec):
    """`vec` scaled to unit length with a canonical SIGN — the first component
    that is not zero is made positive. An edge runs both ways: the kernel's
    tangent points whichever way the curve was built, so +Z and -Z are the same
    family of vertical edges and have to bucket together."""
    norm = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if norm <= 0.0:
        return None
    out = [vec[0] / norm, vec[1] / norm, vec[2] / norm]
    for index in range(3):
        if abs(out[index]) > 1e-9:
            if out[index] < 0.0:
                out = [-v for v in out]
            break
    return (out[0], out[1], out[2])


def _measure_edge_axis(edge, low, high):
    """A circular edge's plane normal as a unit tuple, or None.

    The kernel's edge record carries the circle's own rotation axis, which is
    exact for an arc of any sweep. The fallback is geometric and only for a
    kernel that predates the field: a circle is planar, so the direction its
    box is FLAT along is the normal — but that identifies it only while exactly
    one direction is flat, which a circle in a tilted plane never is, and that
    case answers None rather than picking one.
    """
    try:
        raw = getattr(edge, "axis")
    except Exception:
        raw = None
    if raw is not None:
        try:
            vec = _measure_unit((float(raw[0]), float(raw[1]), float(raw[2])))
        except Exception:
            vec = None
        if vec is not None:
            return vec
    flat = [index for index in range(3) if abs(high[index] - low[index]) <= 1e-9]
    if len(flat) == 1:
        return _measure_unit((
            1.0 if flat[0] == 0 else 0.0,
            1.0 if flat[0] == 1 else 0.0,
            1.0 if flat[0] == 2 else 0.0,
        ))
    return None


def _measure_edge_direction(edge, low, high):
    """A straight edge's direction as a unit tuple, or None. The record's own
    tangent when it has one; otherwise the box diagonal, which IS the direction
    for a straight edge (its box is exactly the segment) — sign is canonical
    either way, so the fallback loses nothing."""
    try:
        raw = getattr(edge, "dir")
    except Exception:
        raw = None
    if raw is not None:
        try:
            vec = _measure_unit((float(raw[0]), float(raw[1]), float(raw[2])))
        except Exception:
            vec = None
        if vec is not None:
            return vec
    return _measure_unit((high[0] - low[0], high[1] - low[1], high[2] - low[2]))


def _measure_edge_span(low_a, high_a, low_b, high_b):
    low = tuple(min(low_a[i], low_b[i]) for i in range(3))
    high = tuple(max(high_a[i], high_b[i]) for i in range(3))
    return low, high


def _measure_collect_edges(edges, tol: float, plane=None):
    """`(groups, skipped)` — every edge on the solid, grouped the way a drawing
    names them. See EdgeGroup for what separates the families.

    Circular edges bucket TWICE. First by their own circle (axis + radius +
    centre), which is what puts a ring the kernel split at a seam back together
    — two half-arcs at one centre are one ring, and the sum of their lengths is
    what says the ring is whole. Then those rings merge by STATION (axis +
    radius + where the plane sits along that axis), because that is the reading
    a drawing takes: four Ø9 holes' top rims are "4x Ø9 at Z=20", one entry of
    count 4, not four entries to be told apart by an index nobody can hold on
    to. Whether the ring is whole is part of the key, so rims never merge with
    corner rounds that happen to share a radius and a station.

    `plane` is an optional `(axis index, offset)` filter applied to the EDGES,
    before any grouping — a line group is keyed by direction and length, so its
    members can be scattered across the solid, and filtering the groups
    afterwards would drop a vertical edge at X=69 because its twin at X=0 is in
    the same family. Filtering first makes every group returned lie in the
    plane by construction.
    """
    step = max(tol, 1e-9)
    skipped = 0
    rings = {}
    straight = {}
    curved = {}

    for edge in edges:
        try:
            curve = str(edge.geom_type).upper()
            length = float(edge.length)
            box = edge.bounding_box()
            low = _measure_vec(box.min)
            high = _measure_vec(box.max)
        except Exception:
            # An edge the kernel cannot describe is NOT "no edge here": leave it
            # counted so _measure_guard can turn a wholesale failure into a loud
            # one instead of an empty census.
            skipped += 1
            continue
        if plane is not None:
            index, offset = plane
            if abs(low[index] - offset) > tol or abs(high[index] - offset) > tol:
                continue
        if "CIRCLE" in curve:
            try:
                radius = float(edge.radius)
                centre = _measure_vec(edge.arc_center)
            except Exception:
                skipped += 1
                continue
            normal = _measure_edge_axis(edge, low, high)
            axis_index = None if normal is None else _measure_axis_normal_index(normal)
            axis = None if axis_index is None else _MEASURE_AXES[axis_index]
            key = (
                axis,
                round(radius / step),
                round(centre[0] / step),
                round(centre[1] / step),
                round(centre[2] / step),
            )
            row = rings.get(key)
            if row is None:
                rings[key] = [axis, radius, centre, 1, length, [length], low, high]
            else:
                row[3] += 1
                row[4] += length
                row[5].append(length)
                row[6], row[7] = _measure_edge_span(row[6], row[7], low, high)
            continue
        if "LINE" in curve:
            direction = _measure_edge_direction(edge, low, high)
            axis_index = None if direction is None else _measure_axis_normal_index(direction)
            axis = None if axis_index is None else _MEASURE_AXES[axis_index]
            key = (
                axis,
                None if direction is None else tuple(round(v, 4) for v in direction),
                round(length / step),
            )
            row = straight.get(key)
            if row is None:
                straight[key] = [axis, direction, length, 1, low, high]
            else:
                row[3] += 1
                row[4], row[5] = _measure_edge_span(row[4], row[5], low, high)
            continue
        key = (curve, round(length / step))
        row = curved.get(key)
        if row is None:
            curved[key] = [curve, length, 1, low, high]
        else:
            row[2] += 1
            row[3], row[4] = _measure_edge_span(row[3], row[4], low, high)

    stations = {}
    for key in rings:
        axis, radius, centre, count, total, lengths, low, high = rings[key]
        # How far the ring wraps, from arc length alone: length = radius * sweep
        # for any circular edge, exactly. Summing the ring's edges first is what
        # makes a seam-split circle read as one whole turn rather than two
        # halves filed as corner rounds — the same defect `sweep_angle` fixed
        # for cylindrical FACES, where the split case is still open.
        sweep = None
        kind = "arc"
        if radius > 0.0:
            sweep = total / radius
            if abs(sweep - _MEASURE_FULL_TURN) <= max(1e-6, 1e-4 * _MEASURE_FULL_TURN):
                kind = "circle"
                sweep = _MEASURE_FULL_TURN
        offset = None if axis is None else centre[_measure_axis_index(axis)]
        gkey = (
            kind,
            axis,
            round(radius / step),
            None if offset is None else round(offset / step),
            None if sweep is None else round(sweep, 4),
        )
        row = stations.get(gkey)
        if row is None:
            stations[gkey] = [kind, axis, radius, offset, sweep, centre, 1, count, total, lengths, low, high]
        else:
            row[5] = None  # a second ring in the group: no single centre to report
            row[6] += 1
            row[7] += count
            row[8] += total
            row[9] = row[9] + lengths
            row[10], row[11] = _measure_edge_span(row[10], row[11], low, high)

    groups = []
    for gkey in stations:
        kind, axis, radius, offset, sweep, centre, ring_count, count, total, lengths, low, high = stations[gkey]
        groups.append(EdgeGroup(
            kind, "CIRCLE", count, total, length=_measure_uniform(lengths, tol),
            radius=radius, axis=axis, direction=None, offset=offset, center=centre,
            rings=ring_count, sweep=sweep, low=low, high=high,
        ))
    for key in straight:
        axis, direction, length, count, low, high = straight[key]
        groups.append(EdgeGroup(
            "line", "LINE", count, length * count, length=length,
            axis=axis, direction=direction, low=low, high=high,
        ))
    for key in curved:
        curve, length, count, low, high = curved[key]
        groups.append(EdgeGroup(
            "curve", curve, count, length * count, length=length, low=low, high=high,
        ))
    groups.sort(key=_measure_edge_sort_key)
    return groups, skipped


def _measure_uniform(lengths, tol: float):
    """One length when every edge in the group has it, None when they differ —
    a seam-split ring's arcs need not be equal halves."""
    if not lengths:
        return None
    first = lengths[0]
    for value in lengths:
        if abs(value - first) > max(tol, 1e-9):
            return None
    return first


def _measure_edge_sort_key(group):
    order = _MEASURE_EDGE_KINDS.index(group.kind)
    if group.kind in ("circle", "arc"):
        return (order, group.axis or "~", group.radius or 0.0,
                group.offset if group.offset is not None else 0.0)
    label = group.axis or (str(group.curve) if group.kind == "curve" else "~")
    per_edge = group.length if group.length is not None else group.total
    return (order, label, -per_edge, 0.0)


def _measure_edge_kinds(kind):
    want = str(kind).strip().lower()
    if want == "circular":
        return ("circle", "arc")
    if want in _MEASURE_EDGE_KINDS:
        return (want,)
    raise ValueError(
        "measure.edges: kind must be 'circle' (a whole ring), 'arc' (part of one), 'circular' "
        f"(either), 'line' or 'curve' — got {kind}"
    )


def _measure_filter_edges(groups, kind, radius, axis, length, min_length, tol: float):
    if kind is not None:
        wanted = _measure_edge_kinds(kind)
        groups = [g for g in groups if g.kind in wanted]
    if radius is not None:
        groups = [g for g in groups if g.radius is not None and abs(g.radius - radius) <= tol]
    if axis is not None:
        want = _MEASURE_AXES[_measure_axis_index(axis)]
        groups = [g for g in groups if g.axis == want]
    if length is not None:
        groups = [g for g in groups if g.length is not None and abs(g.length - length) <= tol]
    if min_length > 0.0:
        groups = [
            g for g in groups
            if (g.length if g.length is not None else g.total / max(g.count, 1)) >= min_length
        ]
    return groups


def _measure_guard(groups, skipped: int, what: str):
    """A measurement that failed must never look like a feature that is absent.

    `plane_at(...) is None` is meant to be a finding — "the drawing dimensions a
    face here and the solid has none". If the reader itself broke (a kernel op
    that isn't there, a face it cannot evaluate) it would return None for every
    lookup and every check would 'pass' its way into a wrong part. So: if faces
    were skipped and nothing at all resolved, that is a tool failure, and it
    raises instead of answering.
    """
    if skipped and not groups:
        raise ValueError(
            f"measure: could not read any of the {skipped} {what} face(s) on this solid — "
            "the measurement failed, the geometry did not. Do not read this as 'the feature is absent'."
        )
    return groups


class _Measure:
    """Dimension readback off built geometry. Every method takes the model, a
    body, or a raw Part."""

    def planes(self, shape, axis=None, min_area: float = 0.0, tol: float = _MEASURE_TOL):
        """Every planar face perpendicular to a world axis, grouped by position.
        This is the shape fingerprint a drawing's linear dimensions map onto:
        a plate thickness, a step height, a notch floor are all "is there a
        plane here". Pass `axis` to narrow to one direction."""
        groups, skipped = _measure_collect_planes(_measure_faces(shape), tol)
        _measure_guard(groups, skipped, "planar")
        if axis is not None:
            want = _MEASURE_AXES[_measure_axis_index(axis)]
            groups = [g for g in groups if g.axis == want]
        if min_area > 0.0:
            groups = [g for g in groups if g.area >= min_area]
        return groups

    def plane_at(self, shape, axis, offset, tol: float = _MEASURE_TOL):
        """The plane at `offset` along `axis`, or None when the solid has no
        face there. None IS the finding: a notch floor the drawing dimensions
        that comes back None was never cut, or was cut to another depth."""
        want = _MEASURE_AXES[_measure_axis_index(axis)]
        best = None
        groups, skipped = _measure_collect_planes(_measure_faces(shape), tol)
        _measure_guard(groups, skipped, "planar")
        for group in groups:
            if group.axis != want:
                continue
            if abs(group.offset - offset) <= tol:
                if best is None or group.area > best.area:
                    best = group
        return best

    def cylinders(self, shape, radius=None, axis=None, tol: float = _MEASURE_TOL,
                  include_partial: bool = False):
        """Cylindrical faces — bores, bosses, pins — with the axis line's
        position.

        By default only the ones that wrap a WHOLE turn, because those are the
        only ones with a position to report, and a bore's position is most of
        what a check is checking. `include_partial=True` adds the arcs — corner
        rounds, slot ends, a rim an open slot breached, a bore not running
        along X/Y/Z — with exact radius and count but `position is None` and
        `at()` raising. Reach for it when the drawing dimension is an R or a Ø
        rather than a location; `g.full` tells the two families apart.
        """
        groups, skipped, partial = _measure_collect_cylinders(_measure_faces(shape), tol)
        _measure_guard(groups + partial, skipped, "cylindrical")
        if skipped:
            print(f"[measure] note: {skipped} cylindrical face(s) on this solid could not be read and are "
                  "NOT listed — prove that feature by intersection or from its helper's spec.")
        if include_partial:
            groups = groups + partial
        if axis is not None:
            want = _MEASURE_AXES[_measure_axis_index(axis)]
            groups = [g for g in groups if g.axis == want]
        if radius is not None:
            groups = [g for g in groups if g.radius is not None and abs(g.radius - radius) <= tol]
        return groups

    def slopes(self, shape, min_area: float = 0.0, tol: float = _MEASURE_TOL):
        """Planar faces that are not axis-aligned, with their tilt from
        horizontal in degrees — the drawing's angled edges."""
        groups, skipped = _measure_collect_slopes(_measure_faces(shape), tol)
        _measure_guard(groups, skipped, "planar")
        if min_area > 0.0:
            groups = [g for g in groups if g.area >= min_area]
        return groups

    def walls(self, shape, thickness=None, kind=None, tol: float = _MEASURE_TOL):
        """Every material thickness this solid can be PROVED to have — the
        reader for a drawing's `WALL THK`.

        Nothing else here can state it. `planes()` says where the faces are and
        `step()` says how far apart two of them are, but both need you to name
        the two offsets, so a wall check written with them asserts the thickness
        you already believed at the one place you thought to look. This walks
        the solid instead and reports what is actually there:

            assert {w.thickness for w in measure.walls(shelf)} == {6.0}

        Pass `thickness=6` to keep only the 6 mm walls (same shape as
        `cylinders(radius=...)`), `kind="slab"` or `"tube"` to keep one family.

        A solid part's own thickness is a wall here and is meant to be — a 20 mm
        plate reads `wall 20 slab Z`, O28/O22 tube stock reads `wall 3 tube Z`.
        On a hollowed part the cavity keeps the outer faces from pairing, so
        only the walls remain, which is what makes the set above readable.

        LIMIT, and it is the whole reason this returns groups rather than a
        number: a pair is only reported when the face record proves it — two
        adjacent parallel planes facing apart, or two cylinders on one axis
        line. Arcs cannot be paired at all (no axis position), so a moulded
        wall's rounded parts are NOT in this census, and neither is anything
        the reader skipped. `{6.0}` means "every wall I could prove is 6",
        never "the wall is 6 everywhere" — for the places the wall has to WRAP
        a feature, check that the derived surface exists (an R15 clearance in a
        6 mm wall leaves an R21 face inside it: `measure.cylinders(part,
        radius=21, include_partial=True)`), because a wall punched clean
        through still measures 6 everywhere it survives.
        """
        walls, skipped, _arcs = _measure_collect_walls(_measure_faces(shape), tol)
        _measure_guard(walls, skipped, "planar/cylindrical")
        if thickness is not None:
            walls = [w for w in walls if abs(w.thickness - thickness) <= tol]
        if kind is not None:
            want = str(kind).strip().lower()
            if want not in ("slab", "tube"):
                raise ValueError(f"measure.walls: kind must be 'slab' or 'tube' — got {kind}")
            walls = [w for w in walls if w.kind == want]
        return walls

    def edges(self, shape, kind=None, radius=None, axis=None, length=None,
              min_length: float = 0.0, tol: float = _MEASURE_TOL):
        """Every edge on the solid, grouped the way a drawing names them — the
        reader for WHICH EDGE, which no face reader answers.

        Returns a LIST of grouped entries (like `cylinders`), each with a
        `.count`; index it, never call `.count` on the list itself. What one
        entry covers depends on the family: circular edges group by STATION, so
        four Ø9 holes' top rims are ONE entry with `count == 4` at `Z=20`, and
        a ring the kernel split at a seam is still ONE entry (`rings == 1`,
        `count == 2`); straight edges group by direction AND length, so the
        eight 3.175 mm verticals of a plate are one entry of count 8.

            measure.edges(part)                        the whole census
            measure.edges(part, kind="circle")         complete rings only
            measure.edges(part, radius=8)              every R8 rim and round
            measure.edges(part, kind="line", axis="Z") the vertical edges
            sum(g.count for g in measure.edges(part))  how many edges in total

        `kind` is "circle" (a whole ring), "arc" (part of one), "circular"
        (either — reach for this when a rim may have been breached or split),
        "line" or "curve". `radius`, `axis` and `length` filter to one family
        the same way `cylinders(radius=...)` does; `min_length` drops the short
        edges a seam or a tiny blend leaves behind.

        Read a group's position off `.at("Z")` (the station, or a single ring's
        centre coordinate) and `.min`/`.max` (where the whole group sits). What
        this deliberately does NOT return is an index into `.edges()`: an index
        is only valid for the exact geometry that produced it, so a selection
        stored as one silently points at a different edge the next time
        anything upstream changes. Name an edge by what it IS — radius, axis,
        station — with `edges_at` below.
        """
        groups, skipped = _measure_collect_edges(_measure_edges(shape), tol)
        _measure_guard(groups, skipped, "edge")
        return _measure_filter_edges(groups, kind, radius, axis, length, min_length, tol)

    def edges_at(self, shape, axis, offset, radius=None, kind=None, tol: float = _MEASURE_TOL):
        """Every edge group LYING IN the plane `axis`=`offset` — "the ring at
        X=69 with radius 16.5", named by geometry instead of by index.

            measure.edges_at(shaft, "X", 69, radius=16.5)   the shoulder circle
            measure.edges_at(plate, "Z", 20)                the whole top outline

        A ring's edges all sit in one plane, so this finds the one you mean
        whether the kernel left it whole or split it at a seam, and it keeps
        finding it after the part changes shape around it. Straight edges lying
        in that plane come back too (a face's outline is edges as much as a rim
        is), which is what `radius=` and `kind=` are for.

        An EMPTY list is a finding, the same way `plane_at(...) is None` is:
        nothing on this solid sits in that plane — the step was never cut, or it
        landed at another coordinate. A reader that FAILED raises instead of
        answering empty (see _measure_guard).
        """
        index = _measure_axis_index(axis)
        groups, skipped = _measure_collect_edges(_measure_edges(shape), tol, plane=(index, offset))
        _measure_guard(groups, skipped, "edge")
        return _measure_filter_edges(groups, kind, radius, None, None, 0.0, tol)

    def interference(self, shape, other=None, min_volume: float = 1e-3, max_pairs: int = 64):
        """Bodies that occupy the same space at once, worst first.

        Every other reader here measures ONE body: where its faces sit, where
        its bores sit. A part can pass all of them and still be impossible,
        because nothing in the list looks at two bodies together. One
        caddy showed it: each tray measured 267 x 388 x 85 exactly, each tube Ø28
        exactly, the Ø10 bolt holes lined up on all three levels — and the tray
        walls ran straight through the tubes for ~55 mm at every level, because
        the clearance groove was 30 mm tall instead of full height. Sixteen
        checks passed, four orthographic views looked right (a tube is SUPPOSED
        to sit against the tray edge), and nothing else in the pipeline compares
        two bodies: the safe_* guards check one body's own connectivity.

        Contact is fine and reads as clean — two faces meeting share zero
        volume. Only real overlap is reported.

        `interference(model)` checks every pair; `interference(a, b)` checks
        one. Pairs whose bounding boxes miss are skipped without a boolean, so
        the cost is one intersection per pair that could plausibly overlap;
        beyond `max_pairs` of those it raises rather than quietly measuring a
        subset — pass two bodies explicitly to narrow it instead.

        In a check, every body is read WHERE THE ASSEMBLY PUT IT: the probe runner solves
        the managed block's mates (the same solve the rebuild runs) and `measure` applies
        each solved pose — so a lid mated onto its box is measured seated on the box, the
        same scene the rebuild's `body-interference` diagnostic saw. Connector geometry
        (`Pin`/`Dovetail`/... generated across a mate) is NOT present here. Pass a single
        Body or Part and it is read in its own frame; `measure.posed(model, "lid")` is one
        body in its solved pose.

        In a check this is the strict reading: check code runs its booleans
        through the kernel's boolean guard, which catches
        clashes the rebuild's bare check reads as empty — a filleted tray's wall
        run through a tube leg. That is also why it costs more than the rebuild's.
        """
        if other is not None:
            parts = _measure_body_parts(shape) + _measure_body_parts(other)
            if len(parts) != 2:
                raise ValueError(
                    "measure.interference(a, b): pass two single bodies/parts, or one model "
                    "and no second argument"
                )
        else:
            parts = _measure_body_parts(shape)
        if len(parts) < 2:
            return []
        boxes = []
        for _name, part in parts:
            try:
                boxes.append(part.bounding_box())
            except Exception:
                boxes.append(None)  # unreadable bbox — its pairs fall through to the real boolean
        candidates = []
        for i in range(len(parts)):
            for j in range(i + 1, len(parts)):
                name_a, part_a = parts[i]
                name_b, part_b = parts[j]
                if boxes[i] is not None and boxes[j] is not None:
                    if _box_overlap(boxes[i], boxes[j]).min_axis <= 0.0:
                        continue
                candidates.append((name_a, part_a, name_b, part_b))
        if len(candidates) > max_pairs:
            raise ValueError(
                f"measure.interference: {len(candidates)} body pairs have overlapping bounding "
                f"boxes, over the {max_pairs}-pair budget — each needs a boolean. Check the "
                "pairs you care about with measure.interference(a, b), or raise max_pairs "
                "knowingly. Refusing to measure a subset and report it as the whole answer."
            )
        found = []
        for name_a, part_a, name_b, part_b in candidates:
            shared = _measure_shared_volume(part_a, part_b)
            if shared is None:
                continue
            volume, low, high = shared
            if volume < min_volume:
                continue
            found.append(InterferencePair(name_a, name_b, volume, low, high))
        found.sort(key=lambda pair: -pair.volume)
        return found

    def posed(self, model, body):
        """One body's geometry in its SOLVED world pose — the mate (or rest `Transform`)
        applied, as the rebuild and the viewer place it. ``body`` is a name or a Body.
        A body nothing moves comes back as built. Use it to read one posed part against
        another (`measure.interference(measure.posed(model, "lid"), box_part)`) or to
        measure a posed face (`measure.planes(measure.posed(model, "lid"), "Z")`)."""
        bodies = getattr(model, "bodies", None)
        if bodies is None:
            raise ValueError("measure.posed(model, body): the first argument must be the Model.")
        wanted = body if isinstance(body, str) else getattr(body, "name", None)
        for candidate in bodies:
            if getattr(candidate, "name", None) == wanted:
                return _as_part(_measure_posed_geometry(candidate))
        names = [str(getattr(b, "name", "?")) for b in bodies]
        raise ValueError(f"measure.posed: no body named {wanted!r}; bodies: {names}")

    def escape(self, moving, fixed, pull, slack=None, samples: int = 5, step: float = 0.25,
               printable: float = 0.4, min_volume: float = 1e-3, max_checks: int = 800):
        """Does a latched part come FREE? Pull ``moving`` away from ``fixed`` along ``pull``
        (a vector: its direction and how far — far enough to be clear), letting it first
        wander anywhere inside its free play, and report whether ANY route meets no
        printable material. Returns an EscapeResult (print it; ``.free`` is the verdict).

        Why this and not a sweep along the joint: a snap, detent or latch is SUPPOSED to
        interfere while it is forced, so ``interference`` along the one declared motion reads
        "something is in the way" for a latch that works and for one that holds nothing. The
        defect lives in the OTHER directions — the slack the fit leaves. A cover with one clip
        shifts 0.8 mm sideways and lifts off; a sliding lid rises by its dovetail play and its
        detent pegs then graze 0.015 mm3 of sliver. Both swept "interfering" along the pull.

        ``slack`` = the free play to search, as ``{"X": (lo, hi), "Y": (lo, hi), "Z": (lo, hi)}``
        (mm, any subset; ``samples`` points per axis including both ends — a spec's ``play`` /
        ``lateral_slop`` goes here) or an explicit list of (x, y, z) offsets. An offset counts
        only if it is free play AT REST (no overlap before pulling); each route then keeps its
        offset for the whole pull, so a route that must change course mid-pull is not explored
        — refine ``slack`` around a suspect offset rather than trusting a coarse HELD.

        Material the pull meets is weighed by its thickness ALONG the pull: a region thinner
        than ``printable`` (0.4 mm, one nozzle width) is a sliver no printer makes, so it does
        not count as holding (``.slivers`` says it was there). Check per pull step costs one
        boolean; over ``max_checks`` it raises rather than measuring a subset. A helical part
        (a thread_pair) makes each boolean cost minutes — pass a slab of each part
        (``part & Pos(0, 0, z) * Box(...)``) rather than the whole thread.
        """
        from build123d import Pos
        moving_parts = _measure_body_parts(moving)
        fixed_parts = _measure_body_parts(fixed)
        if len(moving_parts) != 1 or len(fixed_parts) != 1:
            raise ValueError("measure.escape(moving, fixed, pull): pass two single bodies/parts "
                             "(measure.posed(model, \"lid\"), model.body(\"box\")), not a whole model.")
        part_m = moving_parts[0][1]
        part_f = fixed_parts[0][1]
        pv = [float(v) for v in pull]
        if len(pv) != 3:
            raise ValueError("measure.escape: pull must be a 3-vector (x, y, z) mm.")
        length = math.sqrt(sum(v * v for v in pv))
        if length <= 0.0:
            raise ValueError("measure.escape: pull must have a length (how far to pull to be clear).")
        unit = [v / length for v in pv]
        if step <= 0.0:
            raise ValueError("measure.escape: step must be > 0.")
        n_steps = max(1, int(math.ceil(length / float(step) - 1e-9)))

        if slack is None:
            offsets = [(0.0, 0.0, 0.0)]
        elif isinstance(slack, dict):
            axes = []
            for key, rng in slack.items():
                index = _measure_axis_index(key)
                lo, hi = float(rng[0]), float(rng[1])
                if lo > hi:
                    lo, hi = hi, lo
                n = max(1, int(samples))
                values = [lo] if n == 1 or hi == lo else [lo + (hi - lo) * k / (n - 1) for k in range(n)]
                if lo <= 0.0 <= hi and all(abs(v) > 1e-9 for v in values):
                    values.append(0.0)
                axes.append((index, values))
            offsets = [(0.0, 0.0, 0.0)]
            for index, values in axes:
                grown = []
                for base in offsets:
                    for v in values:
                        nxt = list(base)
                        nxt[index] = v
                        grown.append(tuple(nxt))
                offsets = grown
        else:
            offsets = [tuple(float(c) for c in o) for o in slack]
            if any(len(o) != 3 for o in offsets):
                raise ValueError("measure.escape: slack offsets must be (x, y, z) triples.")
        # Rest offset first, then nearest-first: the cheapest escapes are usually small.
        offsets = sorted(set(offsets), key=lambda o: sum(c * c for c in o))
        if len(offsets) * (n_steps + 1) > max_checks:
            raise ValueError(
                f"measure.escape: {len(offsets)} offsets x {n_steps + 1} pull steps = "
                f"{len(offsets) * (n_steps + 1)} booleans, over max_checks={max_checks}. Fewer samples, "
                "a coarser step, or raise max_checks knowingly.")

        def shared(offset, s):
            moved = Pos(offset[0] + unit[0] * s, offset[1] + unit[1] * s, offset[2] + unit[2] * s) * part_m
            hit = _measure_shared_volume(moved, part_f)
            if hit is None or hit[0] < min_volume:
                return 0.0, 0.0
            volume, low, high = hit
            # thickness along the pull: the shared region's extent projected on the pull unit
            ext = sum(abs(unit[i]) * (high[i] - low[i]) for i in range(3))
            return volume, ext

        best = None   # (score, offset, volume, depth, at, slivers)
        admissible = 0
        tried = 0
        for offset in offsets:
            tried += 1
            rest_volume, _ = shared(offset, 0.0)
            if rest_volume > 0.0:
                if offset == (0.0, 0.0, 0.0):
                    raise ValueError(
                        "measure.escape: the parts already overlap at rest — that is interference, not a "
                        "latch; read measure.interference(moving, fixed) first.")
                continue
            admissible += 1
            worst = (0.0, 0.0, 0.0, 0.0)   # holding volume, its depth, its pull distance, max sliver depth
            sliver_vol = 0.0
            sliver_at = 0.0
            abandoned = False
            for k in range(1, n_steps + 1):
                s = length * k / n_steps
                volume, depth = shared(offset, s)
                if volume <= 0.0:
                    continue
                if depth >= printable:
                    if volume > worst[0]:
                        worst = (volume, depth, s, worst[3])
                    if best is not None and worst[0] >= best[0]:
                        abandoned = True
                        break
                elif depth > worst[3]:
                    worst = (worst[0], worst[1], worst[2], depth)
                    sliver_vol, sliver_at = volume, s
            if abandoned:
                continue
            if worst[0] <= 0.0:
                slivers = worst[3] > 0.0
                cand = (0.0, offset, sliver_vol, worst[3], sliver_at, slivers)
            else:
                cand = (worst[0], offset, worst[0], worst[1], worst[2], False)
            if best is None or cand[0] < best[0] or (cand[0] == best[0] and not cand[5] and best[5]):
                best = cand
            if best[0] <= 0.0 and not best[5]:
                break   # a clean escape: nothing can beat it
        if best is None:
            raise ValueError("measure.escape: no slack offset is free play at rest; every one overlaps.")
        score, offset, volume, depth, at, slivers = best
        return EscapeResult(score <= 0.0, offset, volume, depth, at, slivers, tried, admissible,
                            tuple(pv))

    def span(self, shape, axis) -> float:
        """Overall extent along one axis (the drawing's overall dimension)."""
        index = _measure_axis_index(axis)
        low, high = _measure_bounds(shape)
        return high[index] - low[index]

    def step(self, shape, axis, first, second, tol: float = _MEASURE_TOL) -> float:
        """Distance between two planes, verifying BOTH exist first. This is how
        a depth or a thickness should be checked: asserting the number alone
        passes just as happily when neither face is where you think it is."""
        want = _MEASURE_AXES[_measure_axis_index(axis)]
        missing = []
        for offset in (first, second):
            if self.plane_at(shape, want, offset, tol) is None:
                missing.append(_measure_num(offset))
        if missing:
            found = ", ".join(str(_measure_num(g.offset)) for g in self.planes(shape, want))
            raise ValueError(
                f"measure.step: no face at {want}={missing} on this solid. "
                f"{want} planes present: {found or 'none'}"
            )
        return abs(first - second)

    def report(self, shape) -> str:
        """Everything above as one printable block — the built solid's dimensions
        in drawing vocabulary, for reading against the sheet line by line."""
        faces = _measure_faces(shape)
        planes, plane_skipped = _measure_collect_planes(faces, _MEASURE_TOL)
        cylinders, cylinder_skipped, cylinder_partial = _measure_collect_cylinders(faces, _MEASURE_TOL)
        slopes, slope_skipped = _measure_collect_slopes(faces, _MEASURE_TOL)
        _measure_guard(planes, plane_skipped, "planar")
        _measure_guard(cylinders, cylinder_skipped, "cylindrical")
        low, high = _measure_bounds(shape)
        size = tuple(high[i] - low[i] for i in range(3))
        lines = [
            "overall: "
            + " x ".join(str(_measure_num(v)) for v in size)
            + " at min ("
            + ", ".join(str(_measure_num(v)) for v in low)
            + ")"
        ]
        for axis in _MEASURE_AXES:
            rows = [g for g in planes if g.axis == axis]
            if not rows:
                continue
            body = " | ".join(
                f"{_measure_num(g.offset)}{g.facing} x{g.count}" for g in rows
            )
            lines.append(f"{axis} planes: {body}")
        if cylinders:
            lines.append("cylinders:")
            for group in cylinders:
                lines.append("  " + repr(group))
        if slopes:
            lines.append("slopes:")
            for group in slopes:
                lines.append("  " + repr(group))
        walls, _wall_skipped, wall_arcs = _measure_collect_walls(faces, _MEASURE_TOL)
        if walls:
            # The counterpart of the plane/cylinder census: those say where the
            # surfaces are, this says how much material is BETWEEN them, which
            # is the dimension a moulded part is actually specified by. Stated
            # with its own coverage caveat, because a wall the reader could not
            # pair reads exactly like a wall that is not there.
            lines.append("walls (material between two opposed surfaces):")
            for group in walls:
                lines.append("  " + repr(group))
            if wall_arcs:
                seen = []
                for group in wall_arcs:
                    label = "r?" if group.radius is None else f"r{_measure_num(group.radius)}"
                    if label not in seen:
                        seen.append(label)
                lines.append(
                    f"  (not paired: arcs at {', '.join(seen)} — an arc carries no axis position, "
                    "so whether two of them are concentric cannot be proved here; a wall that "
                    "wraps one of these is NOT in the census above)"
                )
        if cylinder_partial:
            # Listed with radius and count, not summed into a bare number: a
            # drawing's R dimensions live almost entirely here (corner rounds,
            # slot ends, a rim an open slot breached), and "3 partial
            # cylinders" is unusable where "arc r8 Z sweep 90 deg x4" is the
            # answer. What none of them has is a position — see CylinderGroup.
            lines.append("arcs / unplaced cylinders (radius exact, axis position unreadable):")
            for group in cylinder_partial:
                lines.append("  " + repr(group))
        edge_groups, edge_skipped = _measure_collect_edges(_measure_edges(shape), _MEASURE_TOL)
        _measure_guard(edge_groups, edge_skipped, "edge")
        if edge_groups:
            circular = [g for g in edge_groups if g.kind in ("circle", "arc")]
            runs = [g for g in edge_groups if g.kind == "line"]
            other = [g for g in edge_groups if g.kind == "curve"]
            total_edges = sum(g.count for g in edge_groups)
            lines.append(f"edges ({total_edges} total — what a fillet/chamfer callout points at):")
            for group in circular:
                lines.append("  " + repr(group))
            # Straight edges roll up per direction rather than one line each:
            # their drawing reading is "how many run this way, how long", and a
            # plate has dozens of them where it has three rims.
            for axis in _MEASURE_AXES:
                rows = sorted([g for g in runs if g.axis == axis], key=lambda g: -g.total)
                if not rows:
                    continue
                body = " | ".join(f"{_measure_num(g.length)}x{g.count}" for g in rows)
                lines.append(f"  {axis} lines: {body}")
            for group in sorted([g for g in runs if g.axis is None], key=lambda g: -g.total):
                lines.append("  " + repr(group))
            for group in other:
                lines.append("  " + repr(group))
            if edge_skipped:
                lines.append(
                    f"  ({edge_skipped} edge(s) unreadable — an edge missing from this census is "
                    "unknown here, not confirmed absent)"
                )
        # Multi-body only, and stated either way: "no interference line" and "no
        # interference" have to stay distinguishable, or a reader takes silence
        # for a clean bill of health on the one defect the rest of this report
        # structurally cannot see.
        bodies = getattr(shape, "bodies", None)
        if bodies is not None and len(bodies) > 1:
            try:
                clashes = self.interference(shape)
            except Exception as exc:
                lines.append(f"interference: NOT checked ({exc}) — read this as unknown, not clean")
            else:
                if clashes:
                    lines.append("interference (bodies sharing the same space — impossible geometry):")
                    for pair in clashes:
                        lines.append("  " + repr(pair))
                else:
                    lines.append(f"interference: none among {len(bodies)} bodies")
        unreadable = plane_skipped + cylinder_skipped + slope_skipped
        if unreadable:
            lines.append(
                f"unresolved: {unreadable} face(s) could not be measured — anything reported "
                "absent above is unknown here, not confirmed missing"
            )
        return "\n".join(lines)


measure = _Measure()
# ---- fits.py ----


import math

from build123d import Axis, GeomType, chamfer


# Default sliding clearance for printed joints (the components under catalog/components use it).
# The nominal value; a print export with the person's printer calibration moves it (_set_print_calibration).
_BASE_PRINT_GAP = 0.4
PRINT_GAP = _BASE_PRINT_GAP


def _spec_fmt(value):
    if isinstance(value, float):
        return f"{round(value, 3):g}"
    if isinstance(value, (list, tuple)):
        return "(" + ", ".join(_spec_fmt(v) for v in value) + ")"
    return str(value)


class Spec:
    """The numbers a mating-pair helper derived while building its geometry.

    Every helper under catalog/components fits / joints / enclosures (and ``thread_pair``)
    returns one as its LAST element — ``hook, window, spec = snap_clip(14)`` — so the
    placement arithmetic the helper already did (where the ledge sits, how far the skirt
    reaches, the bore radius a selector needs, the seating Location) is a field, not a
    re-derivation from the docstring. Read a field as an attribute (``spec.ledge_z``), get
    one with a default (``spec.get("play", 0)``), list them with ``print(spec)``. Values are
    in the helper's own frame (mm / degrees), the frame its docstring describes.
    """

    def __init__(self, helper, fields):
        self._helper = str(helper)
        self._fields = dict(fields)

    def __getattr__(self, name):
        fields = self._fields
        if name in fields:
            return fields[name]
        raise AttributeError(f"{self._helper} spec has no field '{name}'; fields: {', '.join(fields)}")

    def get(self, name, default=None):
        return self._fields.get(name, default)

    def fields(self):
        return dict(self._fields)

    def __repr__(self):
        body = "  ".join(f"{k}={_spec_fmt(v)}" for k, v in self._fields.items())
        return f"{self._helper} spec: {body}"


FIT_CLEARANCE = {
    "press": -0.04,   # slight interference: press / heat-set / glued, holds fast
    "fixed": 0.00,    # nominal: weld / glue, no motion
    "snug": 0.10,     # locating: hand-assembled, no slop (dowels, pegs, sections)
    "running": 0.30,  # rotates / slides FREELY (pivots, shafts, trolleys, hinges)
    "loose": 0.60,    # generous (toy snap-together, coarse / FDM tolerances)
}
_BASE_FIT_CLEARANCE = dict(FIT_CLEARANCE)


# Per-SIDE clearance a printed POCKET grows an object's footprint by
# (``pocket_feature``). FIT_CLEARANCE above is DIAMETRAL, for a round pin in a
# round bore; a pocket is a cavity an object drops into and comes out of by
# hand, and an FDM cavity prints 0.1-0.2 mm small per side (perimeter squish),
# so even "snug" carries slack. Per side, so a 60 mm footprint under "drop-in"
# cuts a 61 mm cavity.
POCKET_FIT = {
    "snug": 0.25,     # holds the object without rattle: a push to seat, a pull to lift
    "drop-in": 0.5,   # DEFAULT: falls in, lifts out one-handed -- a phone in a desk tray
    "loose": 1.0,     # objects in a soft case, wrapped, or that must never catch
}
_BASE_POCKET_FIT = dict(POCKET_FIT)


# Strain a printed FLEXURE may take, fold after fold — the living hinges under
# catalog/components/hinges size their flex length from it (strain = thickness *
# angle / (2 * bent length)). Bent along the layer lines; across them, halve it.
# PLA is the same 2% budget snap_clip(printed="flat") uses: a hinge that flexes
# for life in PLA has to spread its fold over a long strip (circular, toothed,
# slatted). PP and TPU yield instead of cracking, which is what lets a short
# thin flap survive.
FLEX_STRAIN = {
    "PLA": 0.02,
    "PETG": 0.03,
    "PP": 0.25,
    "TPU": 0.40,
}


_ACTIVE_MATERIAL = "PLA"
_ACTIVE_HOLE_OFFSET = 0.0
_ACTIVE_FIT_OFFSET = 0.0


def _set_print_calibration(material=None, hole_offset=0.0, fit_offset=0.0):
    """The tables as this printer prints them: every default bore clearance (FIT_CLEARANCE, diametral) opened by
    ``hole_offset``, every default per-side gap (PRINT_GAP, POCKET_FIT) by ``fit_offset``; ``material`` the default
    flex_strain() reads. Offsets are clamped to what a printer can be (hole -0.5..0.8, fit -0.3..0.5)."""
    global PRINT_GAP, _ACTIVE_MATERIAL, _ACTIVE_HOLE_OFFSET, _ACTIVE_FIT_OFFSET
    name = str(material).upper() if material else "PLA"
    # a print material with no fold data here (ABS) bends on PLA's budget, the conservative one
    _ACTIVE_MATERIAL = name if name in FLEX_STRAIN else "PLA"
    _ACTIVE_HOLE_OFFSET = min(0.8, max(-0.5, float(hole_offset or 0.0)))
    _ACTIVE_FIT_OFFSET = min(0.5, max(-0.3, float(fit_offset or 0.0)))
    PRINT_GAP = round(max(0.05, _BASE_PRINT_GAP + _ACTIVE_FIT_OFFSET), 4)
    # in place: a table someone already holds (``from cadkit import FIT_CLEARANCE``) reads the same numbers
    fits = {k: round(v + _ACTIVE_HOLE_OFFSET, 4) for k, v in _BASE_FIT_CLEARANCE.items()}
    FIT_CLEARANCE.clear()
    FIT_CLEARANCE.update(fits)
    pockets = {k: round(max(0.0, v + _ACTIVE_FIT_OFFSET), 4) for k, v in _BASE_POCKET_FIT.items()}
    POCKET_FIT.clear()
    POCKET_FIT.update(pockets)


def _reset_print_calibration():
    """The nominal tables: what every preview, STEP and model.py edit is built with."""
    _set_print_calibration(None, 0.0, 0.0)


def flex_strain(material: str | None = None, max_strain: float | None = None) -> float:
    """Repeated-flex strain budget for a printed material; pass ``max_strain=`` to override.

    No ``material``: the print's material (PLA unless the export says otherwise)."""
    if max_strain is not None:
        value = float(max_strain)
        if not 0 < value < 1:
            raise SelectionError(f"flex_strain(): max_strain must be a fraction in (0, 1); got {max_strain!r}")
        return value
    if material is None:
        material = _ACTIVE_MATERIAL
    try:
        return FLEX_STRAIN[str(material).upper()]
    except KeyError:
        raise SelectionError(
            f"flex_strain(): unknown material '{material}'; use one of {list(FLEX_STRAIN)} or pass max_strain=."
        )


def pocket_clearance(fit: str = "drop-in", clearance: float | None = None) -> float:
    """Per-side pocket clearance (mm) for a fit name; pass ``clearance=`` to override.

    snug<drop-in<loose. A phone, a camera body, a tool that should stay put ->
    "drop-in" (the default); a battery or a die that must not rattle -> "snug";
    anything wrapped or cased, or that must never catch on the way out -> "loose".
    """
    if clearance is not None:
        value = float(clearance)
        if value < 0:
            raise SelectionError(f"pocket_clearance(): clearance must be >= 0 mm; got {clearance!r}")
        return value
    try:
        return POCKET_FIT[fit]
    except KeyError:
        raise SelectionError(
            f"pocket_clearance(): unknown fit '{fit}'; use one of {list(POCKET_FIT)} or pass clearance=mm."
        )


def fit_clearance(fit: str = "running", clearance: float | None = None) -> float:
    """Diametral clearance (mm) for a fit name; pass ``clearance=`` to override.

    press<fixed<snug<running<loose. A pivot/shaft that must turn -> "running";
    a locating dowel / stacked section -> "snug"; a pressed-in pin -> "press".
    """
    if clearance is not None:
        return float(clearance)
    try:
        return FIT_CLEARANCE[fit]
    except KeyError:
        raise SelectionError(
            f"fit_clearance(): unknown fit '{fit}'; use one of {list(FIT_CLEARANCE)} or pass clearance=mm."
        )


# ---- composition.py ----


import math

from build123d import Axis, Circle, Compound, Cylinder, Location, Part, Plane, Polygon, Pos, Rot, ShapeList, Sphere, ThreePointArc, Vector, extrude, revolve, sweep
from cadkit._stock import _feature_site


_BODY_LABEL_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-"
)

_BODY_NAME_FORBIDDEN = frozenset("\"'\\")


def _is_body_label(label: str) -> bool:
    return bool(label) and all(c in _BODY_LABEL_CHARS for c in label)


def _is_body_name(name: str) -> bool:
    if not isinstance(name, str) or not name.strip():
        return False
    for c in name:
        if c in _BODY_NAME_FORBIDDEN:
            return False
        # `c.strip()` is empty for every whitespace char; a plain space is the
        # only one a name may contain (no tabs/newlines — they'd break the
        # one-line source forms the UI writers emit and re-parse).
        if c != " " and not c.strip():
            return False
    return True


class FeatureGeometry:
    """Deferred, selector-anchored geometry edits.

    A feature intentionally does not resolve its selector in Python: topology
    is owned by the build engine and is rebuilt after every upstream edit.
    ``Body`` unwraps this value and the engine applies ``_operations`` in
    declaration order against the current topology table.
    """

    def __init__(self, base, operation, shape=None):
        if not _is_geometry(base) and not isinstance(base, FeatureGeometry):
            raise SelectionError("feature geometry: base must be a build123d Shape")
        if not isinstance(operation, dict):
            raise SelectionError("feature geometry: operation must be a dict")
        previous = base._operations if isinstance(base, FeatureGeometry) else []
        self._base = base._base if isinstance(base, FeatureGeometry) else base
        self._operations = list(previous) + [operation]
        # Geometry an operation carries that is NOT JSON (a pocket's footprint
        # sketch), keyed by feature id — Body pools these into `_feature_shapes`
        # and extract-model hands them to the build beside the JSON declaration.
        self._shapes = dict(base._shapes) if isinstance(base, FeatureGeometry) else {}
        if shape is not None:
            self._shapes[operation["id"]] = shape


def _feature_geometry(part, selector, kind, feature_id, optional, payload, shape=None):
    """Build one deferred feature operation. `payload` is the kind-specific dict
    already validated by the caller. `shape` is geometry the operation needs
    that cannot ride in the JSON declaration (a pocket's footprint sketch)."""
    if not isinstance(selector, SelectQuery):
        if isinstance(selector, SelectorChain):
            raise SelectionError(
                f"{kind}_feature(): selector must be finished with .one(), .all(), or .take(n)."
            )
        raise SelectionError(f"{kind}_feature(): selector must be a selector query")
    if not isinstance(feature_id, str) or not feature_id or not _is_body_label(feature_id):
        raise SelectionError(
            f"{kind}_feature(): id must be a non-empty stable id matching [A-Za-z0-9_.-]+"
        )
    operation = {
        "id": feature_id,
        "kind": kind,
        "selector": selector._data,
        "optional": bool(optional),
    }
    for key in payload:
        operation[key] = payload[key]
    # This form is convenient for UI source generation: the body variable is
    # stable even when its original geometry expression is complex.
    if isinstance(part, Body):
        if any(existing.get("id") == feature_id for existing in part._feature_ops):
            raise SelectionError(f"{kind}_feature(): duplicate geometry feature id {feature_id!r}")
        part._feature_ops.append(operation)
        if shape is not None:
            part._feature_shapes[feature_id] = shape
        return part
    return FeatureGeometry(
        part,
        operation,
        shape,
    )


def _pocket_site():
    """The model.py frame the calling `pocket_feature(...)` executes under, as
    `(site, caller)` JSON dicts (either may be None). Every knob of a pocket is
    an argument of that ONE call, so the build publishes this site on the
    footprint's sketch record for write-back and value-trace lookup."""
    frames = _feature_site()
    if not frames:
        return None, None

    def as_site(frame):
        if not frame:
            return None
        return {"file": frame[0], "line": int(frame[1]), "col": int(frame[2])}

    return as_site(frames[0]), as_site(frames[1] if len(frames) > 1 else None)


def _pocket_payload(footprint, depth, through, fit, clearance, corner, at, angle, count, wall):
    """Validate `pocket_feature`'s knobs into the JSON declaration."""
    if not _is_geometry(footprint):
        raise SelectionError(
            "pocket_feature(footprint): pass the OBJECT's outline as a planar sketch — a BuildSketch "
            "result's `.sketch` (`with BuildSketch() as phone: Polygon(...)` then `footprint=phone.sketch`) "
            f"or a Face; got {footprint!r}"
        )
    through = bool(through)
    if depth is None:
        if not through:
            raise SelectionError("pocket_feature(): depth is required unless through=True")
        depth = 1.0
    payload = {
        "depth": _positive(depth, "pocket_feature(depth)"),
        "through": through,
        "clearance": pocket_clearance(fit, clearance),
    }
    if corner is not None:
        corner_r = _num(corner, "pocket_feature(corner)")
        if corner_r < 0:
            raise SelectionError(f"pocket_feature(corner): must be >= 0 mm; got {corner!r}")
        if corner_r > 0:
            payload["corner"] = corner_r
    if at is not None:
        if not isinstance(at, (tuple, list)) or len(at) != 2:
            raise SelectionError("pocket_feature(at): expected an (x, y) pair in the face frame (mm)")
        u = _num(at[0], "pocket_feature(at x)")
        v = _num(at[1], "pocket_feature(at y)")
        if u != 0.0 or v != 0.0:
            payload["at"] = {"u": u, "v": v}
    angle_deg = _num(angle, "pocket_feature(angle)")
    if angle_deg != 0.0:
        payload["angle"] = angle_deg
    if count is not None:
        if isinstance(count, (int, float)) and not isinstance(count, bool):
            count = (count, 1)
        if not isinstance(count, (tuple, list)) or len(count) != 2:
            raise SelectionError("pocket_feature(count): expected (columns, rows) — copies along the face frame's x and y")
        nx = _positive_int(count[0], "pocket_feature(count x)", minimum=1)
        ny = _positive_int(count[1], "pocket_feature(count y)", minimum=1)
        if nx * ny > 1:
            payload["count"] = {"x": nx, "y": ny}
            payload["wall"] = _positive(POCKET_WALL if wall is None else wall, "pocket_feature(wall)")
    elif wall is not None:
        raise SelectionError("pocket_feature(wall): wall is the material between array copies — pass count=(nx, ny) with it")
    site, caller = _pocket_site()
    if site is not None:
        payload["site"] = site
    if caller is not None:
        payload["caller"] = caller
    return payload


# Material between the copies of a pocket array when `wall=` is not given: four
# 0.4 mm perimeters, the least an FDM wall between two cavities should carry.
POCKET_WALL = 1.6


def pocket_feature(part, faces, footprint, depth=None, *, through=False, fit="drop-in", clearance=None,
                   corner=None, at=(0.0, 0.0), angle=0.0, count=None, wall=None, id=None, optional=False):
    """Declare one selector-anchored POCKET for a Body: the cavity a named
    OBJECT drops into — a phone in a desk tray, a camera body in a case insert,
    six AA cells in an organizer.

    The selector must resolve to a planar FACE. `footprint` is the OBJECT's
    outline (its plan view at the widest section, as literal numbers the sketch
    canvas can drag), authored as its own ``BuildSketch``::

        with BuildSketch() as phone:                      # the object, centred on its origin
            Polygon((-36, -74), (36, -74), (36, 74), (-36, 74))
        pocket_feature(tray, TOP, footprint=phone.sketch, corner=8, fit="drop-in",
                       depth=6, at=(20, 0), id="phone")

    Built by the engine, in this order: the footprint's corners are rounded by
    `corner` (mm; every straight corner — the object's OWN corner radius when its
    footprint is drawn sharp, like the phone's 8 above; rounding cuts the corner
    off, so an object that really is sharp-cornered fits only while corner <=
    2.414 x clearance, 1.2 at drop-in, and binds at its corners beyond), the
    outline is grown by the
    per-side clearance of `fit` ("snug" 0.25 / "drop-in" 0.5 / "loose" 1.0,
    or `clearance=` mm outright — the object and its fit stay two separate
    numbers), laid out `count=(columns, rows)` times with `wall` mm of material
    between copies (1.6 mm when omitted; the pitch is DERIVED, so a clearance
    change never thins the walls), and cut `depth` mm straight into the face
    (or clear through with ``through=True``).

    `at=(x, y)` places the footprint's origin on the face, mm in the face's own
    frame: z = the outward normal, x = world X projected into the face (world Y
    when the normal runs along X), y = z × x — on a tray's top face that is
    simply world X / Y. `angle` turns the whole array about that point. The build warns
    (never fails) when the floor left under a blind pocket is thinner than
    1.5 mm, when an array wall is under 1.2 mm, and when the cut runs past the
    face's edge. Deeper than about two thirds of the object's height it cannot
    be gripped: leave a through-hole under it, or cut a finger relief beside it.
    """
    payload = _pocket_payload(footprint, depth, through, fit, clearance, corner, at, angle, count, wall)
    return _feature_geometry(part, faces, "pocket", id, optional, payload, shape=footprint)


def _flatten_solids(geom, label: str, caller: str = "Body()") -> list:
    """Flatten `geom` (a Shape, or any nesting of list/tuple/ShapeList of Shapes)
    into a flat list of build123d Shapes. None entries are dropped. `caller`
    only brands the empty-geometry error (`assembly()` and `Body(...)` share
    this flattening; the default keeps assembly()'s message byte-identical)."""
    out: list = []

    def walk(x):
        if x is None:
            return
        if isinstance(x, FeatureGeometry):
            walk(x._base)
            return
        if isinstance(x, (list, tuple, ShapeList)):
            for e in x:
                walk(e)
            return
        if isinstance(x, Mesh):
            raise SelectionError(
                f"{caller}: body {label!r} mixes a Mesh with solids — a Mesh is a body's whole geometry: "
                "Body(name, geometry=mesh), or join a solid into it first with mesh_union(mesh, solid)."
            )
        part = _as_part(x)
        # An EMPTY shape (a boolean/sweep that returned nothing) must not ride
        # into a body: downstream extraction finds zero solids and silently
        # drops the body from the scene while the build still prints "ok".
        # Free FACES are legitimate (sheet/decal bodies) — only a shape with
        # neither solids nor faces is dead weight.
        if len(part.solids()) == 0 and len(part.faces()) == 0:
            raise SelectionError(
                f"{caller}: body {label!r} geometry contains an EMPTY shape (no solids, no faces) — "
                "an upstream operation (a boolean cut/sweep) returned nothing; fix that operation "
                "instead of passing its result through."
            )
        out.append(part)

    walk(geom)
    if not out:
        raise SelectionError(
            f"{caller}: body {label!r} has no geometry (empty list / all None). "
            "Give it a solid, or a non-empty list of solids."
        )
    return out


def _seat(shape, at: float, axis, side: str, caller: str):
    """Shared body of `stand_on` / `hang_from`: translate `shape` along `axis` so
    its `side` ('min'/'max') extreme lands exactly on `at`."""
    part = _as_part(shape)
    try:
        box = part.bounding_box()
    except Exception as exc:
        raise SelectionError(f"{caller}(): cannot read the shape's bounding box ({exc})") from exc
    name = _axis_index(axis)
    current = getattr(box.min if side == "min" else box.max, name)
    delta = _axis_direction(axis) * (float(at) - current)
    return Pos(delta.X, delta.Y, delta.Z) * part


def stand_on(shape, at: float = 0.0, *, axis=Axis.Z):
    """Move `shape` so it SITS ON the datum at `at` — its lowest face along
    `axis` lands exactly there, and the shape extends in the positive direction.

    Every primitive is built CENTRED on the origin (`Box`, `Cylinder`, `Sphere`,
    `Cone`, `Torus` all default to `align=CENTER` on all three axes), so
    ``Cylinder(r, h).moved(Pos(0, 0, z))`` puts the CENTRE at `z` and the solid
    spans ``z - h/2 .. z + h/2``. The standard way to get this wrong is to write
    the height as ``(top - z)`` and then place it at ``z``: the result is a boss
    sunk halfway into the part, or a cutter covering the wrong half of the wall
    — geometry that builds clean and is wrong. `align=(…, Align.MIN)` fixes it
    for a bare primitive only; this works on ANY shape, including one already
    fused, filleted or rotated, because it reads the real bounding box.

    So a cutter spanning z0..z1 is ``stand_on(Cylinder(r, z1 - z0), z0)`` — the
    height expression and the placement can no longer disagree.

    `axis` accepts `Axis.X` / `Axis.Y` / `Axis.Z`. For the opposite reference —
    hanging DOWN from a datum, the usual want for a bore entering a top face —
    use `hang_from`.
    """
    return _seat(shape, at, axis, "min", "stand_on")


def hang_from(shape, at: float = 0.0, *, axis=Axis.Z):
    """Move `shape` so it HANGS FROM the datum at `at` — its highest face along
    `axis` lands exactly there, and the shape extends in the negative direction.

    The mirror of `stand_on`, and the right one for a cutter that enters through
    a top face: ``safe_cut(body, hang_from(Cylinder(3, 12), top_z), label="bore")``
    starts the bore flush with `top_z` and drives it 12 mm down, with no
    ``top_z - depth/2`` arithmetic to get backwards. See `stand_on` for why the
    centred-primitive default makes that arithmetic a standing trap.
    """
    return _seat(shape, at, axis, "max", "hang_from")


def beam_between(start, end, radius: float, *, overlap: float = 0.0, label: str | None = None) -> Part:
    """One cylindrical strut / beam / rod spanning `start`->`end` along ANY 3D direction.

    Hand-rolling "align a Cylinder to an arbitrary vector" is the single most
    common rotation bug: a Cylinder's native axis is local +Z, and the
    axis-angle / Location / cross-product math is easy to get wrong (and easy to
    reach for the wrong API — ``Location(mid, (0,0,1), v)`` raises, the third arg
    is a float angle not a vector). This does it the robust way via a Plane frame,
    so no acos/degrees/cross-product by hand.

    `overlap`: extend BOTH ends outward by this many mm so the beam sinks into
    whatever it meets at each node. For a truss / frame member that must fuse,
    pass overlap >= the neighbour's half cross-section (e.g. ``overlap=radius``),
    then ``safe_add`` it onto the GROWING body — the ends then have real
    interpenetration instead of a tangent seam that fails the union.

    `start` / `end` accept (x, y, z) tuples or `Vector`s. Returns one Solid;
    raises only when the two endpoints coincide (zero-length).
    """
    def _run():
        s = start if isinstance(start, Vector) else Vector(*start)
        e = end if isinstance(end, Vector) else Vector(*end)
        v = e - s
        length = v.length
        if length <= 1e-9:
            raise SelectionError(
                f"beam_between():{_label_context(label)} start and end coincide "
                f"(zero-length beam at {s.to_tuple()})"
            )
        if overlap:
            unit = v.normalized()
            s = s - unit * overlap
            e = e + unit * overlap
            v = e - s
            length = v.length
        mid = s + v * 0.5
        return Plane(origin=mid, z_dir=v).location * Cylinder(radius, length)
    return _assert_intact(_run(), op="beam_between", label=label, expect=None)


# Same operation; "rod" reads better for thin round members, "beam" for struts.
rod_between = beam_between


# --------------------------------------------------------------------------- #
# Sweeps along a 3D polyline — straight prisms and revolved elbows            #
# --------------------------------------------------------------------------- #
#
# A section swept by `sweep()` round a 3D bend takes the frame the kernel picks,
# and an asymmetric one (a channel with a mouth) comes out turned. Here the frame
# is ours: each straight is an extrude, each bend a revolve about the bend's own
# axis. That axis lies IN the section plane where the arc starts (the plane is
# perpendicular to the tangent, and so is the axis), so the revolved end face IS
# the next straight's start face — planar path or not — and every face stays a
# plane, cylinder, cone or torus.

_BEND_CLEAR = 0.05        # mm a bend radius keeps beyond the section's reach toward the bend's centre
_SEGMENT_BUDGET = 0.96    # share of a segment its two bends may use up
_ROLL_MIN = 1e-3          # rad: an `out` this close to the carried one is the carried one


class _PathPiece:
    """A plain record: one straight, one bend, or the whole planned path."""

    def __init__(self, **fields):
        self.__dict__.update(fields)


def _p3_dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _p3_cross(a, b) -> tuple:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _p3_along(p, d, s: float) -> tuple:
    """``p + d * s``."""
    return (p[0] + d[0] * s, p[1] + d[1] * s, p[2] + d[2] * s)


def _p3_unit(v) -> tuple:
    k = math.sqrt(_p3_dot(v, v))
    return (v[0] / k, v[1] / k, v[2] / k)


def _p3_turn(v, axis, angle: float) -> tuple:
    """`v` turned by `angle` (rad, right-handed) about the unit vector `axis` (Rodrigues)."""
    c, s = math.cos(angle), math.sin(angle)
    return _p3_along(_p3_along(_p3_along((0.0, 0.0, 0.0), v, c), _p3_cross(axis, v), s), axis, _p3_dot(axis, v) * (1.0 - c))


def _filleted_polyline(points, bend, *, end_overshoot: float = 0.0, label: str | None = None, op: str = "sweep_along"):
    """Plan `points` as straights joined by tangent arcs of radius `bend` (one number, or one per interior point).

    Returns a record: ``straights`` (start, end, tangent, length), ``bends`` (``bends[k]`` joins straights k and k+1;
    radius 0 = a sharp corner), ``spans`` (which of the author's segments each straight covers: a point in line with its
    neighbours is no corner) and ``segments`` (how many the author gave). A radius that does not fit the segments
    beside it is scaled down and reported as a `path-bend-clamped` note.
    """
    ctx = f"{op}():{_label_context(label)}"
    pts = [tuple(_point3(p, f"{ctx} points[{i}]")) for i, p in enumerate(points)]
    n = len(pts)
    if n < 2:
        raise SelectionError(f"{ctx} a path needs at least 2 points; got {n}.")
    over = _num(end_overshoot, f"{ctx} end_overshoot")
    if over < 0:
        raise SelectionError(f"{ctx} end_overshoot must be >= 0; got {over:g}.")
    for i in range(n - 1):
        if math.dist(pts[i], pts[i + 1]) < 1e-6:
            raise SelectionError(f"{ctx} points[{i}] and points[{i + 1}] coincide; drop one of them.")
    if isinstance(bend, (tuple, list)):
        if len(bend) != n - 2:
            raise SelectionError(f"{ctx} bend has {len(bend)} radii for {n - 2} interior points; give one each, or a single number.")
        asked = [0.0] + [_num(r, f"{ctx} bend") for r in bend] + [0.0]
    else:
        asked = [_num(bend, f"{ctx} bend")] * n
    if min(asked) < 0:
        raise SelectionError(f"{ctx} bend must be >= 0; got {min(asked):g}.")

    kept = [0]
    for i in range(1, n - 1):
        t_in = _p3_unit(_p3_along(pts[i], pts[kept[-1]], -1.0))
        t_out = _p3_unit(_p3_along(pts[i + 1], pts[i], -1.0))
        c = _p3_dot(t_in, t_out)
        if 1.0 + c < 1e-6:
            raise SelectionError(
                f"{ctx} the path doubles back on itself at points[{i}]: a 180° hairpin bend is not supported; "
                "add an intermediate offset point.")
        if 1.0 - c >= 1e-8:
            kept.append(i)
    kept.append(n - 1)

    legs = len(kept) - 1
    lengths = [math.dist(pts[kept[k]], pts[kept[k + 1]]) for k in range(legs)]
    tangents = [_p3_unit(_p3_along(pts[kept[k + 1]], pts[kept[k]], -1.0)) for k in range(legs)]
    angles, trims = [0.0] * (legs + 1), [0.0] * (legs + 1)
    for k in range(1, legs):
        turn = _p3_cross(tangents[k - 1], tangents[k])
        angles[k] = math.atan2(math.sqrt(_p3_dot(turn, turn)), _p3_dot(tangents[k - 1], tangents[k]))
        trims[k] = asked[kept[k]] * math.tan(angles[k] / 2.0)
    # what each segment can give its two bends; a bend takes the tighter of its two segments
    share = [min(1.0, _SEGMENT_BUDGET * lengths[k] / (trims[k] + trims[k + 1])) if trims[k] + trims[k + 1] > 0 else 1.0
             for k in range(legs)]

    bends = []
    for k in range(1, legs):
        i, want = kept[k], asked[kept[k]]
        scale = min(share[k - 1], share[k])
        radius = want * scale
        trims[k] *= scale
        if scale < 1.0 - 1e-9:
            _note(
                "path-bend-clamped",
                f"{op}(): clamped bend radius at points[{i}] from {want:g} to {radius:.3g} mm to fit segment length.",
                label,
            )
        t_in, t_out = tangents[k - 1], tangents[k]
        axis = _p3_unit(_p3_cross(t_in, t_out))
        inward = _p3_cross(axis, t_in)
        start = _p3_along(pts[i], t_in, -trims[k])
        bends.append(_PathPiece(
            index=i, corner=pts[i], start=start, end=_p3_along(pts[i], t_out, trims[k]),
            center=_p3_along(start, inward, radius), axis=axis, radius=radius, asked=want, angle=angles[k],
            t_in=t_in, t_out=t_out, inward=inward))
    straights = []
    for k in range(legs):
        start = _p3_along(pts[kept[k]], tangents[k], -over if k == 0 else trims[k])
        end = _p3_along(pts[kept[k + 1]], tangents[k], over if k == legs - 1 else -trims[k + 1])
        straights.append(_PathPiece(start=start, end=end, tangent=tangents[k], length=math.dist(start, end)))
    return _PathPiece(
        straights=straights, bends=bends, segments=n - 1, first_length=lengths[0],
        spans=[list(range(kept[k], kept[k + 1])) for k in range(legs)])


def _path_outward(path, out, *, label: str | None = None, op: str = "sweep_along"):
    """`(normals, rolls)`: the unit outward vector on each straight, and the roll (rad, about the tangent) each bend
    adds to the one it carries round. One `out` is carried along the path, so it rolls nowhere; a list has one per
    segment."""
    ctx = f"{op}():{_label_context(label)}"

    def across(value, tangent, what):
        v = tuple(_point3(value, f"{ctx} {what}"))
        size = math.sqrt(_p3_dot(v, v))
        flat = _p3_along(v, tangent, -_p3_dot(v, tangent))
        if size < 1e-9 or math.sqrt(_p3_dot(flat, flat)) < 1e-6 * size:
            raise SelectionError(
                f"{ctx} {what} is parallel to the path there (or zero); it must point sideways, out of the surface "
                "the path runs under.")
        return _p3_unit(flat)

    def roll_to(have, want, tangent):
        return math.atan2(_p3_dot(_p3_cross(have, want), tangent), _p3_dot(have, want))

    single = isinstance(out, Vector) or (
        isinstance(out, (tuple, list)) and len(out) == 3 and all(isinstance(c, (int, float)) for c in out))
    wanted = None
    if single:
        first = across(out, path.straights[0].tangent, "out")
    else:
        if not isinstance(out, (tuple, list)) or len(out) != path.segments:
            raise SelectionError(
                f"{ctx} out must be one (x, y, z) vector, or a list of {path.segments} — one per path segment; got {out!r}.")
        wanted = []
        for straight, span in zip(path.straights, path.spans):
            given = [across(out[i], straight.tangent, f"out[{i}]") for i in span]
            for i, v in zip(span, given):
                if abs(roll_to(given[0], v, straight.tangent)) > _ROLL_MIN:
                    raise SelectionError(
                        f"{ctx} out[{span[0]}] and out[{i}] differ along one straight run; the section can only turn in a bend.")
            wanted.append(given[0])
        first = wanted[0]

    normals, rolls = [first], []
    for k, b in enumerate(path.bends):
        carried = _p3_turn(normals[-1], b.axis, b.angle)
        carried = across(carried, b.t_out, "out")  # drop the rounding error, so a long path stays square
        roll = 0.0 if wanted is None else roll_to(carried, wanted[k + 1], b.t_out)
        if abs(roll) <= _ROLL_MIN:
            roll = 0.0
        elif roll < 1e-6 - math.pi:
            roll = math.pi  # half a turn: one direction, whatever the sign of the rounding error
        normals.append(wanted[k + 1] if roll else carried)
        rolls.append(roll)
    return normals, rolls


def _path_frame(origin, tangent, outward):
    """The section's frame: local +Z along the path, local +Y = outward (so +X = outward x tangent)."""
    return Plane(origin=origin, x_dir=_p3_cross(outward, tangent), z_dir=tangent).location


def _section_face(section, ctx: str):
    """The one planar face `section` names, on Plane.XY."""
    if hasattr(section, "sketch"):
        section = section.sketch
    elif isinstance(section, (tuple, list)):
        section = Polygon(*[tuple(p) for p in section], align=None)
    elif not hasattr(section, "faces") and callable(section):
        section = section(Plane.XY)
    if not hasattr(section, "faces"):
        raise SelectionError(f"{ctx} section must be a planar Face / sketch on Plane.XY, a list of (x, y) points, or a function of a Plane returning one; got {section!r}")
    faces = section.faces()
    if len(faces) != 1:
        raise SelectionError(f"{ctx} section must be ONE face; got {len(faces)}. Sweep each on its own and safe_union them.")
    box = faces[0].bounding_box()
    if max(abs(box.min.Z), abs(box.max.Z)) > 1e-4:
        raise SelectionError(
            f"{ctx} section must be drawn on Plane.XY around the origin (local +Y = out, the origin on the path); "
            f"it spans Z {box.min.Z:.3f}..{box.max.Z:.3f}.")
    return faces[0]


def _sweep_path(face, path, normals, rolls, *, label: str | None = None, op: str = "sweep_along"):
    """`face` (on Plane.XY) along a planned path: the sweep behind sweep_along / tube_along / cable_channel."""
    ctx = f"{op}():{_label_context(label)}"
    pieces = []
    for k, s in enumerate(path.straights):
        pieces.append(extrude(_path_frame(s.start, s.tangent, normals[k]) * face, amount=s.length, dir=s.tangent))
        if k == len(path.bends):
            break
        b, roll = path.bends[k], rolls[k]
        if b.radius <= 0:
            continue  # a sharp corner: the caller closes it
        side = _p3_cross(normals[k], b.t_in)
        toward = math.atan2(_p3_dot(b.inward, normals[k]), _p3_dot(b.inward, side))
        steps = max(4, math.ceil(abs(roll) / math.radians(15.0))) if roll else 0
        # how far the section reaches toward the bend's centre — off its box, so a round edge counts in full
        reach = max(
            (Rot(0, 0, -math.degrees(toward - roll * j / max(1, steps))) * face).bounding_box().max.X
            for j in range(steps + 1))
        if b.radius <= reach + _BEND_CLEAR:
            clamped = (f" ({b.asked:g} mm was asked for; the segments beside that point are too short for it, lengthen them)"
                       if b.radius < b.asked - 1e-9 else "")
            raise SelectionError(
                f"{ctx} the bend at points[{b.index}] has radius {b.radius:.2f} mm{clamped}, but the section reaches "
                f"{reach:.2f} mm toward the inside of that bend and would cut through itself: it needs bend > "
                f"{reach + _BEND_CLEAR:.2f} mm, or a section that reaches less far on that side.")
        if not roll:
            start = _path_frame(b.start, b.t_in, normals[k]) * face
            pieces.append(revolve(start, axis=Axis(b.center, b.axis), revolution_arc=math.degrees(b.angle)))
            continue
        if len(face.wires()) != 1:
            raise SelectionError(
                f"{ctx} a section with a hole cannot roll in the bend at points[{b.index}]; sweep the outline and the "
                "hole on their own and safe_cut one from the other.")
        spoke = _p3_along(b.start, b.center, -1.0)
        stations = []
        for j in range(steps + 1):
            f = j / steps
            tangent = _p3_turn(b.t_in, b.axis, b.angle * f)
            outward = _p3_turn(_p3_turn(normals[k], b.axis, b.angle * f), tangent, roll * f)
            origin = _p3_along(b.center, _p3_turn(spoke, b.axis, b.angle * f), 1.0)
            stations.append(_path_frame(origin, tangent, outward) * face)
        middle = _p3_along(b.center, _p3_turn(spoke, b.axis, b.angle / 2.0), 1.0)
        pieces.append(sweep(stations, path=ThreePointArc(b.start, middle, b.end), multisection=True))
    return pieces


def tube_along(points, diameter: float, *, bend: float = 0.0, end_overshoot: float = 0.0,
               label: str | None = None) -> Part:
    """A round bar (or round cutter) Ø``diameter`` along a 3D polyline: handles, rails, cable bores.

    ``points`` are (x, y, z) tuples or `Vector`s on the bar's centreline. ``bend`` rounds every corner with a tangent
    arc of that centreline radius — one number, or a list with one per interior point. It must exceed
    ``diameter / 2`` (by 0.05 mm); ``0`` leaves the corner sharp, closed with a ball. A bend too large for the segments
    beside it is reduced to fit, with a `path-bend-clamped` warning. ``end_overshoot`` runs both ends that many mm
    further, so a cutter clears the faces it enters and leaves through.

    Every face is a cylinder, torus or sphere. Returns one Part.
    """
    d = _positive(diameter, f"tube_along():{_label_context(label)} diameter")
    path = _filleted_polyline(points, bend, end_overshoot=end_overshoot, label=label, op="tube_along")
    t = path.straights[0].tangent
    aside = min(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), key=lambda v: abs(_p3_dot(v, t)))
    normals, rolls = _path_outward(path, aside, label=label, op="tube_along")
    pieces = _sweep_path(Circle(d / 2.0).faces()[0], path, normals, rolls, label=label, op="tube_along")
    pieces += [Pos(*b.corner) * Sphere(d / 2.0) for b in path.bends if b.radius <= 0]
    return _assert_intact(_fuse_all(pieces), op="tube_along", label=label, expect=1)


def sweep_along(section, points, *, out, bend: float, end_overshoot: float = 0.0, label: str | None = None) -> Part:
    """A 2D ``section`` swept along a 3D polyline without ever twisting: channels, gaskets, trims, rails.

    ``section`` is one planar face drawn on Plane.XY: its origin rides on the path, its local **+Y points along
    ``out``**, local +X across. A sketch, a Face, a list of (x, y) points or a function ``(plane) -> Face`` all do.

    ``out`` is the outward direction (3D) on the first segment — the normal of the surface the path runs under; only
    its part square to the path counts. It is carried round every bend, so a mouth that opens out of a slope still
    opens out of the face the path wraps onto. To turn the section on the way (rear wall -> side wall), pass a list
    with one vector per segment: the bend between two segments makes up the difference.

    ``bend`` is the centreline radius of the corners (one number, or one per interior point); every corner needs
    one, larger than the section reaches toward the inside of the bend — the error names the minimum. A bend too
    large for the segments beside it is reduced to fit, with a `path-bend-clamped` warning. ``end_overshoot`` runs
    both ends that many mm further (a cutter through the faces it enters and leaves by).

    Built from extrusions and revolved elbows (a bend that turns the section is lofted). Returns one Part.
    """
    ctx = f"sweep_along():{_label_context(label)}"
    face = _section_face(section, ctx)
    path = _filleted_polyline(points, bend, end_overshoot=end_overshoot, label=label, op="sweep_along")
    for b in path.bends:
        if b.radius <= 0:
            raise SelectionError(
                f"{ctx} the corner at points[{b.index}] needs bend > 0: a section that is not round has no clean sharp "
                "corner in 3D.")
    normals, rolls = _path_outward(path, out, label=label, op="sweep_along")
    return _assert_intact(_fuse_all(_sweep_path(face, path, normals, rolls, label=label, op="sweep_along")),
                          op="sweep_along", label=label, expect=1)


# Cable diameter (mm, upper bound) -> panel hole for a standard rubber grommet whose bore
# takes that cable: the 1/4" .. 1/2" panel-hole family (6.4 / 7.9 / 9.5 / 11.1 / 12.7 mm).
GROMMET_HOLES = [
    (3.0, 6.4),
    (5.0, 7.9),
    (6.0, 9.5),
    (8.0, 11.1),
    (10.0, 12.7),
]


def cable_slot(diameter, wall, *, kind="keyhole", neck=None, depth=None, gap=None, through=2.0, label=None):
    """CUTTER for a cable passage through a wall — ``safe_cut`` it. Three kinds:

      - "keyhole": for a cable Ø``diameter``: a round hole ``gap`` clear of it all round
        (default PRINT_GAP — printed holes come out small) plus a narrower ``neck`` that opens
        to the wall edge. The cable is pushed in sideways through the neck and stays in the
        hole: the plastic does not flex, the cable's JACKET squeezes, so the neck is sized
        against the cable — default 0.85*diameter (a 15% squeeze a PVC or rubber jacket takes
        and recovers); a stiff braided or moulded cable wants it nearer 0.95*diameter. A neck
        that squeezes the cable more than 30% is refused (the old 0.75 default meant pinching
        a 6 mm cable 1.5 mm flat the whole wall thickness).
      - "slot": an open-ended rounded slot ``diameter`` wide running in from the edge — the
        "12 mm charging-cable slot" of a phone stand. Nothing retains the cable.
      - "grommet": a plain round hole sized for a standard rubber grommet that takes a
        cable up to ``diameter`` (table ``GROMMET_HOLES``: cable <= 3/5/6/8/10 mm ->
        hole 6.4/7.9/9.5/11.1/12.7). ``depth`` / ``neck`` are ignored.

    Frame (shared by every cutouts helper): the wall's OUTER face is the plane z=0, the wall
    occupies 0..``wall`` along local +Z, the cutter runs from z=-``through`` to
    z=``wall``+``through``. The hole (slot end) is centred on the origin and the neck / slot
    runs toward local +Y: place the origin ``depth`` mm in from the wall edge the cable
    enters through (default ``depth`` = ``diameter``); the cutter overshoots that edge by
    ``diameter`` so the opening is clean. Orient with a Plane whose z_dir points INTO the
    wall and whose y axis points at that edge::

        # flat base plate (z 0..T) with a charging slot opening at its -Y edge (y=-D/2):
        base = safe_cut(base, Plane(origin=(0, -D/2 + SLOT_DEPTH, 0), x_dir=(-1, 0, 0), z_dir=(0, 0, 1))
                        * cable_slot(12, T, kind="slot", depth=SLOT_DEPTH), label="charging slot")
        # vertical back wall, outer face x=60 (facing +X), keyhole opening at the top edge z=80:
        back = safe_cut(back, Plane(origin=(60, 0, 80 - 8), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))
                        * cable_slot(6, WALL, depth=8), label="cable keyhole")

    Returns one Part.
    """
    from build123d import Box, Cylinder, Pos
    kind = str(kind).lower()
    if diameter <= 0 or wall <= 0:
        raise SelectionError(f"cable_slot():{_label_context(label)} diameter and wall must be > 0.")
    if through < 0:
        raise SelectionError(f"cable_slot():{_label_context(label)} through must be >= 0.")
    length = wall + 2.0 * through
    zc = wall / 2.0

    if kind == "grommet":
        hole = None
        for cable_max, panel_hole in GROMMET_HOLES:
            if diameter <= cable_max + 1e-9:
                hole = panel_hole
                break
        if hole is None:
            raise SelectionError(
                f"cable_slot():{_label_context(label)} no standard grommet for a {diameter} mm cable; the table stops at {GROMMET_HOLES[-1][0]} mm — use kind='slot' or a plain hole.")
        return Pos(0, 0, zc) * Cylinder(hole / 2.0, length)

    depth = diameter if depth is None else float(depth)
    if depth < 0:
        raise SelectionError(f"cable_slot():{_label_context(label)} depth must be >= 0.")
    run = depth + diameter  # neck / slot length from the hole centre: reaches the edge and overshoots it
    hole = Pos(0, 0, zc) * Cylinder(diameter / 2.0, length)
    if kind == "keyhole":
        g = PRINT_GAP if gap is None else float(gap)
        neck = 0.85 * diameter if neck is None else float(neck)
        if neck <= 0 or neck >= diameter:
            raise SelectionError(
                f"cable_slot():{_label_context(label)} neck={neck} must be > 0 and narrower than the {diameter} mm cable, or nothing retains it.")
        if neck < 0.7 * diameter:
            raise SelectionError(
                f"cable_slot():{_label_context(label)} neck {neck:g} squeezes the {diameter:g} mm cable "
                f"{100 * (1 - neck / diameter):.0f}% to push it in (limit 30%): widen the neck to >= {0.7 * diameter:.2f}.")
        hole = Pos(0, 0, zc) * Cylinder(diameter / 2.0 + g, length)
        return hole + (Pos(0, run / 2.0, zc) * Box(neck, run, length))
    if kind == "slot":
        return hole + (Pos(0, run / 2.0, zc) * Box(diameter, run, length))
    raise SelectionError(f"cable_slot():{_label_context(label)} unknown kind {kind!r}; use 'keyhole', 'slot' or 'grommet'.")


def zip_tie_slots(wall, *, width=4.8, spacing=10.0, through=2.0, label=None):
    """CUTTER for a zip-tie anchor: two parallel slots through a wall, the tie goes down one,
    along the far face and up the other. ``width`` = tie width (4.8 = the common 4.8 mm /
    0.19" tie; 2.5 / 3.6 / 7.6 are the other stock sizes) — each slot is ``width + 0.4``
    long and 1.8 wide so the tie's 1.2-1.5 mm thick strap feeds freely; ``spacing`` =
    distance between the two slots along the tie (local Y), i.e. the width of the bundle
    the loop can hold flat against the wall.

    Frame (shared by every cutouts helper): the wall's OUTER face is the plane z=0, the wall
    occupies 0..``wall`` along local +Z, the cutter runs from z=-``through`` to
    z=``wall``+``through``; the pair is centred on the origin, slots long along local X,
    one at y=-spacing/2, one at y=+spacing/2. ``safe_cut`` it; returns one Part.
    """
    from build123d import Box, Pos
    if wall <= 0 or width <= 0 or spacing <= 0:
        raise SelectionError(f"zip_tie_slots():{_label_context(label)} wall, width and spacing must be > 0.")
    if through < 0:
        raise SelectionError(f"zip_tie_slots():{_label_context(label)} through must be >= 0.")
    slot_len = width + 0.4
    slot_w = 1.8
    if spacing <= slot_w:
        raise SelectionError(f"zip_tie_slots():{_label_context(label)} spacing={spacing} must exceed the slot width {slot_w}.")
    length = wall + 2.0 * through
    zc = wall / 2.0
    a = Pos(0, -spacing / 2.0, zc) * Box(slot_len, slot_w, length)
    b = Pos(0, spacing / 2.0, zc) * Box(slot_len, slot_w, length)
    return a + b


def cable_channel(points, diameter: float, *, out, depth: float | None = None, bend: float | None = None,
                  neck: float | None = None, gap: float | None = None, lead_in: float = 0.6,
                  overshoot: float | None = None, end_overshoot: float = 1.0, collar=None,
                  label: str | None = None) -> Part:
    """CUTTER for a press-in cable channel that follows a surface round its corners — down the back of a dock, over
    the heel and along the underside. ``safe_cut`` it out of a solid, ``mesh_cut`` it out of an uploaded mesh.

    ``points`` trace the CENTRE of the cable, ``depth`` under the surface: (x, y, z) in the part's own frame, one per
    corner, the ends on the faces the cable enters and leaves by (the cutter runs ``end_overshoot`` past both).
    ``out`` is the surface's outward normal on the first segment; the mouth stays open to the surface round every bend
    (``sweep_along``: a list with one vector per segment turns it onto another wall on the way)::

        # Ø3 cable down a 45° back (outward normal (0, 1, 1)), round the heel, out along the underside
        ch = cable_channel([top, knee, exit], 3, out=(0, 1, 1), collar=(5.5, 10))
        dock = safe_cut(dock, ch, label="cable channel")

    Section, from the cable outwards:

      - bore Ø ``diameter + 2*gap``; ``gap`` is PER SIDE, default half of PRINT_GAP (0.2 mm: closer than cable_slot's
        hole, the channel holds the cable along its whole length);
      - ``neck``: the throat the cable is pressed through, default 0.85*diameter. As in cable_slot the cable's JACKET
        squeezes, the plastic does not flex: under 0.7*diameter is refused. From ``diameter`` up to the bore's width it
        is an open channel that holds nothing;
      - ``lead_in``: the 45° flare at the surface that guides the cable in (made smaller, with a
        `channel-lead-in-capped` warning, where it would eat the throat);
      - ``depth``: cable centre to surface, default bore radius + max(0.8, 0.3*diameter).

    ``bend`` is the cable's centreline radius at the corners, default 2.5*diameter. Round an INSIDE corner the mouth
    faces the centre of the bend, so there ``bend`` must exceed ``depth + overshoot``: raise it or pass a small
    ``overshoot``. ``overshoot`` is how far the cutter runs on past the surface; the default (6 mm or more) is worked
    out from the bends so it also clears the sharp outside corners the path rounds — pass more for a surface that
    bulges.

    ``collar=(width, length)`` adds an open pocket for the plug's rigid boot, ``length`` mm along the path from
    ``points[0]``, as deep as the bore. Returns one Part.
    """
    from build123d import Axis, Box, Line, Pos, ThreePointArc, fillet, make_face
    ctx = f"cable_channel():{_label_context(label)}"
    d = _positive(diameter, f"{ctx} diameter")
    g = 0.5 * PRINT_GAP if gap is None else _num(gap, f"{ctx} gap")
    if g < 0:
        raise SelectionError(f"{ctx} gap must be >= 0; got {g:g}.")
    bore_r = d / 2.0 + g
    # What the author passed is held to the bore as the preview builds it: a print export with this printer's gap moves
    # the default bore a little, and must not refuse a model that builds.
    nominal_r = d / 2.0 + (0.5 * _BASE_PRINT_GAP if gap is None else g)
    neck = 0.85 * d if neck is None else _positive(neck, f"{ctx} neck")
    if neck < 0.7 * d:
        raise SelectionError(
            f"{ctx} neck {neck:g} squeezes the {d:g} mm cable {100 * (1 - neck / d):.0f}% to push it in (limit 30%): "
            f"widen the neck to >= {0.7 * d:.2f}.")
    if neck > 2.0 * nominal_r + 1e-9:
        raise SelectionError(
            f"{ctx} neck {neck:g} is wider than the {2 * nominal_r:g} mm bore; an open channel is neck={2 * nominal_r:g}, "
            "a wider one a larger gap.")
    neck = min(neck, 2.0 * bore_r)
    depth = bore_r + max(0.8, 0.3 * d) if depth is None else _num(depth, f"{ctx} depth")
    if depth < min(bore_r, nominal_r) - 1e-9:
        raise SelectionError(
            f"{ctx} depth {depth:g} is less than the bore radius {nominal_r:g}: the bore breaks out of the surface and no "
            f"lip holds the cable. Run the path at least {nominal_r:g} mm under the surface.")
    lead = _num(lead_in, f"{ctx} lead_in")
    if lead < 0:
        raise SelectionError(f"{ctx} lead_in must be >= 0; got {lead:g}.")
    half = neck / 2.0
    throat = math.sqrt(max(0.0, bore_r * bore_r - half * half))  # where the throat's walls leave the bore
    depth = max(depth, throat + 0.05)  # only a bore grown by the printer's gap gets this far
    room = max(0.0, depth - throat - 0.2)  # at least 0.2 mm (one layer) of straight throat
    if lead > room + 1e-9:
        _note(
            "channel-lead-in-capped",
            f"cable_channel(): lead_in {lead:g} mm reduced to {room:.2f} mm so the throat keeps its {neck:.2f} mm width; a deeper "
            "path (depth=) leaves room for more.",
            label,
        )
        lead = room

    path = _filleted_polyline(points, max(2.5 * d, bore_r + 1.5) if bend is None else bend,
                              end_overshoot=end_overshoot, label=label, op="cable_channel")
    for b in path.bends:
        if b.radius <= 0:
            raise SelectionError(f"{ctx} the corner at points[{b.index}] needs bend > 0: a cable does not turn on the spot.")
    normals, rolls = _path_outward(path, out, label=label, op="cable_channel")
    if overshoot is None:
        overshoot = max(6.0, depth + 2.0)
        for k, b in enumerate(path.bends):
            # Two flat faces wrapped by the bend meet in an edge that stands further out than the arc: the height over
            # the arc's middle at which that edge lies (exact for an `out` that is carried round).
            c = -_p3_dot(normals[k], b.inward)
            if c > 0:
                cos_half = math.cos(b.angle / 2.0)
                edge = (depth + c * b.radius * (1.0 - cos_half)) / (c * c * cos_half + 1.0 - c * c)
                overshoot = max(overshoot, edge - depth + 1.0)
    else:
        overshoot = _positive(overshoot, f"{ctx} overshoot")
    top = depth + overshoot

    # The flare runs on past the surface before it turns straight: a cutter edge lying IN the surface leaves sheets of no
    # thickness on an uploaded mesh, whose 32-bit corners put that surface 1e-7 mm beside it.
    past = min(1.0, overshoot / 2.0)
    right = [(half, throat), (half, depth - lead), (half + lead + past, depth + past), (half + lead + past, top)]
    if lead <= 1e-9:
        right = [(half, throat), (half, top)]
    loop = right + [(-x, y) for x, y in reversed(right)]
    face = make_face([Line(p, q) for p, q in zip(loop, loop[1:])]
                     + [ThreePointArc(loop[-1], (0.0, -bore_r), loop[0])]).faces()[0]
    pieces = _sweep_path(face, path, normals, rolls, label=label, op="cable_channel")

    if collar is not None:
        if not isinstance(collar, (tuple, list)) or len(collar) != 2:
            raise SelectionError(f"{ctx} collar must be (width, length); got {collar!r}")
        width = _positive(collar[0], f"{ctx} collar width")
        length = _positive(collar[1], f"{ctx} collar length")
        if width <= 2.0 * nominal_r:
            raise SelectionError(f"{ctx} a {width:g} mm collar is no wider than the {2 * nominal_r:g} mm bore; drop it or widen it.")
        if length > path.first_length:
            raise SelectionError(
                f"{ctx} a {length:g} mm collar is longer than the first segment ({path.first_length:.2f} mm); a rigid boot "
                "needs a straight run.")
        run = length + float(end_overshoot)
        pocket = Pos(0, (top - bore_r) / 2.0, run / 2.0) * Box(width, top + bore_r, run)
        floor = pocket.edges().filter_by(Axis.Z).group_by(Axis.Y)[0]
        first = path.straights[0]
        pieces.append(_path_frame(first.start, first.tangent, normals[0]) * fillet(floor, radius=min(1.0, 0.45 * width)))
    return _assert_intact(_fuse_all(pieces), op="cable_channel", label=label, expect=1)
# ---- components/cutouts/port-cutout.py ----

import math


# Panel-opening sizes for the PLUG / connector body that passes through a wall — not PCB
# footprints. Shapes: ("rect", w, h, corner_r) · ("round", d) · ("iec", w, h, corner_cut,
# screw_d, screw_pitch) · ("fan", hole_d, screw_d, screw_square). Every value is the bare
# opening; `port_cutout` grows it by `clearance` per side. One comment per entry names the
# family the number comes from so it can be audited against a datasheet.
PORT_OPENINGS = {
    "usb-c":       ("rect", 9.2, 3.6, 1.5),      # USB-IF Type-C plug overmold front 8.9x3.3 + fit
    "usb-a":       ("rect", 14.0, 6.5, 0.5),     # USB 2.0/3.0 Type-A plug shell 12.0x4.5 + overmold
    "micro-usb":   ("rect", 8.5, 3.5, 1.0),      # Micro-B plug shell 6.85x1.8 + overmold
    "usb-b":       ("rect", 12.5, 11.5, 1.0),    # USB Type-B plug shell 10.3x8.5 + overmold
    "hdmi":        ("rect", 15.5, 6.5, 1.0),     # HDMI Type-A plug shell 14.0x4.55 + overmold
    "mini-hdmi":   ("rect", 11.0, 4.0, 1.0),     # HDMI Type-C (mini) plug 10.4x2.4 + overmold
    "micro-hdmi":  ("rect", 9.0, 5.0, 1.0),      # HDMI Type-D (micro) plug shell 6.4x2.8, overmold ~8x4.5 (Pi 4)
    "usb-a-dual":  ("rect", 14.5, 16.5, 1.0),    # stacked double USB-A receptacle housing 13.1 wide x 15.6 tall
    "rj45":        ("rect", 16.5, 14.0, 0.5),    # 8P8C plug 11.7x8 + latch; panel jack bezel 16x13
    "sd":          ("rect", 25.0, 2.5, 0.5),     # full-size SD card 24x2.1
    "micro-sd":    ("rect", 12.0, 1.5, 0.3),     # microSD card 11x1.0
    "dc-5.5":      ("round", 8.2),               # 5.5x2.1 barrel PANEL jack, 8 mm threaded bushing
    "audio-3.5":   ("round", 6.5),               # 3.5 mm panel-mount TRS jack, 6 mm bushing
    "sma":         ("round", 6.5),               # SMA bulkhead, 1/4-36 thread, 6.35 mm
    "led-3":       ("round", 3.2),               # 3 mm LED press-fit
    "led-5":       ("round", 5.2),               # 5 mm LED press-fit
    "button-12":   ("round", 12.2),              # 12 mm momentary / latching panel button
    "button-16":   ("round", 16.2),              # 16 mm panel button
    "toggle-6":    ("round", 6.2),               # miniature toggle switch, 6 mm bushing
    "rocker-kcd1": ("rect", 19.2, 13.2, 0.5),    # KCD1 rocker, snap-in 19x13
    "oled-0.96":   ("rect", 26.0, 14.0, 0.5),    # 0.96" OLED active window 21.7x10.9 + bezel
    "iec-c14":     ("iec", 27.5, 19.5, 2.0, 3.4, 40.0),  # IEC 60320 C14 snap/screw inlet
    "fan-25":      ("fan", 23.0, 3.0, 20.0),     # 25 mm axial fan, M2.5 screws
    "fan-30":      ("fan", 28.0, 3.4, 24.0),     # 30 mm axial fan, M3 screws
    "fan-40":      ("fan", 38.0, 3.4, 32.0),     # 40 mm axial fan
    "fan-50":      ("fan", 47.0, 4.4, 40.0),     # 50 mm axial fan, M4
    "fan-60":      ("fan", 57.0, 4.4, 50.0),     # 60 mm axial fan
    "fan-80":      ("fan", 77.0, 4.4, 71.5),     # 80 mm axial fan
    "fan-92":      ("fan", 89.0, 4.4, 82.5),     # 92 mm axial fan
    "fan-120":     ("fan", 116.0, 4.4, 105.0),   # 120 mm axial fan
}


def _port_rect(w, h, r, length, through):
    from build123d import Rectangle, RectangleRounded, Pos, extrude
    r = min(float(r), min(w, h) / 2.0 - 0.05)
    face = RectangleRounded(w, h, r) if r > 0.05 else Rectangle(w, h)
    return extrude(face, amount=length).moved(Pos(0, 0, -through))


def _port_round(d, length, wall):
    from build123d import Cylinder, Pos
    return Pos(0, 0, wall / 2.0) * Cylinder(d / 2.0, length)


def port_cutout(kind, wall, *, clearance=None, through=2.0, label=None):
    """CUTTER for one standard connector / control opening through a wall — ``safe_cut`` it.

    Frame (every cutouts helper shares it): the wall's OUTER face is the plane z=0, the
    wall occupies 0..``wall`` along local +Z, and the cutter runs from z=-``through`` to
    z=``wall``+``through`` so it clears both faces. Width is local X, height local Y.
    Orient it onto a wall with a Plane whose z_dir points INTO the wall::

        # vertical wall whose outer face is x=60 (facing +X), port centred at y=10, z=15,
        # width along world Y, height along world Z:
        panel = safe_cut(panel, Plane(origin=(60, 10, 15), x_dir=(0, 1, 0), z_dir=(-1, 0, 0))
                         * port_cutout("usb-c", WALL), label="usb-c port")
        # flat lid, outer face on top at z=T:
        lid = safe_cut(lid, Plane(origin=(x, y, T), x_dir=(1, 0, 0), z_dir=(0, 0, -1))
                       * port_cutout("led-5", T), label="status LED")

    ``kind`` = a key of ``PORT_OPENINGS`` — usb-c, usb-a, micro-usb, usb-b, hdmi, mini-hdmi,
    rj45, sd, micro-sd, dc-5.5, audio-3.5, sma, led-3, led-5, button-12, button-16, toggle-6,
    rocker-kcd1, oled-0.96, iec-c14 (opening + two screw holes on 40 mm centres), fan-25/30/
    40/50/60/80/92/120 (fan bore + four screw holes) — or a custom opening: ``(w, h)`` /
    ``(w, h, corner_r)`` for a rectangle, a bare number for a round hole. The table holds
    the bare plug / bezel size; ``clearance`` (default PRINT_GAP) is added PER SIDE to the
    main opening (not to screw holes, nor to a fan's bore — that is airflow, and growing it
    thins the web to the screw holes). ``wall`` = the wall thickness the cutter must cross.
    Returns one Part (a fan / IEC cutter is a compound of its bore and screw holes).
    """
    from build123d import Cylinder, Polygon, Pos, extrude
    if wall <= 0:
        raise SelectionError(f"port_cutout():{_label_context(label)} wall must be > 0 (got {wall}).")
    if through < 0:
        raise SelectionError(f"port_cutout():{_label_context(label)} through must be >= 0.")
    c = PRINT_GAP if clearance is None else float(clearance)
    length = wall + 2.0 * through

    if isinstance(kind, (int, float)):
        spec = ("round", float(kind))
    elif isinstance(kind, (tuple, list)):
        if len(kind) == 2:
            spec = ("rect", float(kind[0]), float(kind[1]), 0.0)
        elif len(kind) == 3:
            spec = ("rect", float(kind[0]), float(kind[1]), float(kind[2]))
        else:
            raise SelectionError(f"port_cutout():{_label_context(label)} a custom kind is (w, h) or (w, h, r); got {kind!r}.")
    else:
        key = str(kind).lower()
        if key not in PORT_OPENINGS:
            raise SelectionError(
                f"port_cutout():{_label_context(label)} unknown kind {kind!r}; use one of {list(PORT_OPENINGS)} or (w, h) / diameter.")
        spec = PORT_OPENINGS[key]

    shape = spec[0]
    if shape == "rect":
        w, h, r = spec[1] + 2.0 * c, spec[2] + 2.0 * c, spec[3] + c
        if w <= 0.5 or h <= 0.5:
            raise SelectionError(f"port_cutout():{_label_context(label)} opening {w:.2f}x{h:.2f} is too small.")
        return _port_rect(w, h, r, length, through)
    if shape == "round":
        d = spec[1] + 2.0 * c
        if d <= 0.5:
            raise SelectionError(f"port_cutout():{_label_context(label)} hole diameter {d:.2f} is too small.")
        return _port_round(d, length, wall)
    if shape == "iec":
        w, h, cc, sd, sp = spec[1] + 2.0 * c, spec[2] + 2.0 * c, spec[3], spec[4], spec[5]
        hw, hh = w / 2.0, h / 2.0
        outline = Polygon((-hw + cc, -hh), (hw - cc, -hh), (hw, -hh + cc), (hw, hh - cc),
                          (hw - cc, hh), (-hw + cc, hh), (-hw, hh - cc), (-hw, -hh + cc), align=None)
        cutter = extrude(outline, amount=length).moved(Pos(0, 0, -through))
        for sx in (-sp / 2.0, sp / 2.0):
            cutter = cutter + (Pos(sx, 0, wall / 2.0) * Cylinder(sd / 2.0, length))
        return cutter
    if shape == "fan":
        # The bore is airflow, not a fit: `clearance` does not grow it. Grown, it ate the web
        # between bore and screw holes — 0.14 mm on a fan-25 at clearance 1.0, nothing a nozzle lays.
        bore, sd, sq = spec[1], spec[2], spec[3]
        web = sq / math.sqrt(2.0) - bore / 2.0 - sd / 2.0
        if web < 0.8:
            raise SelectionError(
                f"port_cutout():{_label_context(label)} {kind}: only {web:.2f} mm between the fan bore and a screw hole "
                "(need >= 0.8 to print).")
        cutter = _port_round(bore, length, wall)
        for sx in (-sq / 2.0, sq / 2.0):
            for sy in (-sq / 2.0, sq / 2.0):
                cutter = cutter + (Pos(sx, sy, wall / 2.0) * Cylinder(sd / 2.0, length))
        return cutter
    raise SelectionError(f"port_cutout():{_label_context(label)} bad table entry {spec!r}.")
# ---- components/cutouts/vent-grille.py ----


import math


# Thinnest bar between two openings that FDM still prints as a solid rib (two perimeters).
_VENT_MIN_BAR = 1.2
# Thinnest opening that stays open after perimeter squish.
_VENT_MIN_OPENING = 1.5


def _vent_stagger_points(pitch, half_w, half_h, inset_x, inset_y):
    """Centres of a staggered (hex) lattice with centre-to-centre `pitch`, every cell kept
    `inset_x` / `inset_y` inside the ±half_w × ±half_h window. Rows spaced pitch*sqrt(3)/2,
    odd rows shifted half a pitch; the whole pattern is centred on the origin."""
    dy = pitch * math.sqrt(3.0) / 2.0
    n_rows = int(math.floor((2.0 * (half_h - inset_y)) / dy + 1e-9)) + 1
    if half_h - inset_y < 0:
        n_rows = 0
    pts = []
    for j in range(n_rows):
        y = (j - (n_rows - 1) / 2.0) * dy
        shift = (pitch / 2.0) if (j % 2 == 1) else 0.0
        # cells in this row: centres at shift + k*pitch, mirrored about 0, inside ±(half_w - inset_x)
        reach = half_w - inset_x
        if reach < 0:
            continue
        if shift == 0.0:
            n = int(math.floor(reach / pitch + 1e-9))
            xs = [k * pitch for k in range(-n, n + 1)]
        else:
            n = int(math.floor((reach - shift) / pitch + 1e-9))
            xs = [] if reach < shift else [shift + k * pitch for k in range(-n - 1, n + 1)]
        for x in xs:
            pts.append((x, y))
    return pts


def vent_grille(width, height, wall, *, kind="slots", pitch=None, bar=1.6, margin=None, through=2.0, label=None):
    """CUTTER for a ventilation grille inside a ``width`` x ``height`` window of a wall — ``safe_cut`` it.

    Frame (shared by every cutouts helper): the wall's OUTER face is the plane z=0, the wall
    occupies 0..``wall`` along local +Z, and the cutter runs from z=-``through`` to
    z=``wall``+``through``. The window is centred on the origin, ``width`` along local X and
    ``height`` along local Y. Orient it with a Plane whose z_dir points INTO the wall::

        # side wall whose outer face is y=-40 (facing -Y), grille centred at x=0, z=20:
        body = safe_cut(body, Plane(origin=(0, -40, 20), x_dir=(1, 0, 0), z_dir=(0, 1, 0))
                        * vent_grille(50, 24, WALL, kind="hex"), label="vent")

    ``kind``: "slots" = horizontal rounded slots the full window width (classic, prints with
    no support when the slots run horizontally on a vertical wall); "hex" = honeycomb of
    hexagonal cells; "round" = staggered round holes. ``pitch`` = row pitch (slots) or
    centre-to-centre cell pitch (hex / round), default 5 mm (6 mm for hex); the opening is
    ``pitch - bar`` so ``bar`` (default 1.6, minimum 1.2) is the solid rib left between
    openings. ``margin`` (default ``bar``) is the solid border kept inside the window so the
    wall around it is never severed. Openings are auto-counted to fit; the pattern is centred.
    Returns one Part (all openings fused into one cutter).
    """
    from build123d import BuildSketch, Locations, Plane, Pos, RegularPolygon, Circle, SlotOverall, extrude
    kind = str(kind).lower()
    if width <= 0 or height <= 0 or wall <= 0:
        raise SelectionError(f"vent_grille():{_label_context(label)} width, height and wall must be > 0.")
    if bar < _VENT_MIN_BAR:
        raise SelectionError(
            f"vent_grille():{_label_context(label)} bar={bar} is thinner than {_VENT_MIN_BAR} mm — an FDM rib that thin does not print; keep bar >= {_VENT_MIN_BAR}.")
    if through < 0:
        raise SelectionError(f"vent_grille():{_label_context(label)} through must be >= 0.")
    margin = bar if margin is None else float(margin)
    if margin < 0:
        raise SelectionError(f"vent_grille():{_label_context(label)} margin must be >= 0.")
    if pitch is None:
        pitch = 6.0 if kind == "hex" else 5.0
    if pitch - bar < _VENT_MIN_OPENING:
        raise SelectionError(
            f"vent_grille():{_label_context(label)} pitch={pitch} - bar={bar} leaves a {pitch - bar:.2f} mm opening; "
            f"openings need >= {_VENT_MIN_OPENING} mm, raise pitch or lower bar.")
    half_w = width / 2.0 - margin
    half_h = height / 2.0 - margin
    if half_w <= 0 or half_h <= 0:
        raise SelectionError(f"vent_grille():{_label_context(label)} margin={margin} eats the whole {width}x{height} window.")
    length = wall + 2.0 * through
    opening = pitch - bar

    with BuildSketch(Plane.XY) as sk:
        if kind == "slots":
            slot_w = 2.0 * half_w
            if slot_w < 3.0 or slot_w <= opening:
                raise SelectionError(
                    f"vent_grille():{_label_context(label)} window too narrow for slots: usable width {slot_w:.1f} mm, need > max(3, {opening:.1f}).")
            n = int(math.floor((2.0 * half_h + bar) / pitch + 1e-9))
            if n < 1:
                raise SelectionError(
                    f"vent_grille():{_label_context(label)} window height {height} fits no slot of pitch {pitch} inside margin {margin}.")
            ys = [(j - (n - 1) / 2.0) * pitch for j in range(n)]
            with Locations(*[(0.0, y) for y in ys]):
                SlotOverall(slot_w, opening)
        elif kind == "hex":
            apothem = opening / 2.0
            circ = apothem / math.cos(math.pi / 6.0)
            pts = _vent_stagger_points(pitch, half_w, half_h, apothem, circ)
            if not pts:
                raise SelectionError(
                    f"vent_grille():{_label_context(label)} window {width}x{height} fits no hex cell of pitch {pitch} inside margin {margin}.")
            with Locations(*pts):
                RegularPolygon(circ, 6, rotation=30)
        elif kind == "round":
            r = opening / 2.0
            pts = _vent_stagger_points(pitch, half_w, half_h, r, r)
            if not pts:
                raise SelectionError(
                    f"vent_grille():{_label_context(label)} window {width}x{height} fits no hole of pitch {pitch} inside margin {margin}.")
            with Locations(*pts):
                Circle(r)
        else:
            raise SelectionError(f"vent_grille():{_label_context(label)} unknown kind {kind!r}; use 'slots', 'hex' or 'round'.")
    return extrude(sk.sketch, amount=length).moved(Pos(0, 0, -through))
# ---- components/enclosures/hinged-box.py ----
# magnet_pocket resolve at call time).


def _hb_rrect(length, width, radius):
    """Rounded rectangle sketch centered on the origin; plain rectangle once the corner
    radius is too small to matter (RectangleRounded needs both sides > 2*radius)."""
    from build123d import Rectangle, RectangleRounded
    r = min(float(radius), min(length, width) / 2.0 - 0.2)
    if r < 0.25:
        return Rectangle(length, width)
    return RectangleRounded(length, width, r)


def _hb_prism(length, width, radius, height, z0, y0=0.0):
    """Rounded-rectangle prism centred on (0, y0), from z0 up to z0 + height."""
    from build123d import Pos, extrude
    return Pos(0, y0, z0) * extrude(_hb_rrect(length, width, radius), amount=height)


def _hb_tray(length, width, radius, height, wall, floor, y0, label):
    """An open tray: the outline prism hollowed from `floor` up, rim at z = height."""
    outer = _hb_prism(length, width, radius, height, 0.0, y0)
    cavity = _hb_prism(length - 2.0 * wall, width - 2.0 * wall, radius - wall, height, floor, y0)
    return safe_cut(outer, cavity, min_through=0.2, label=label)


def _hb_profile(points, length):
    """A YZ polygon (y, z) extruded symmetrically along X by `length`."""
    from build123d import Plane, Polygon, extrude
    return extrude(Plane.YZ * Polygon(points, align=None), amount=length / 2.0, both=True)


def hinged_box(length, width, height, *, lid_height=None, wall=2.4, floor=None, corner_radius=3.0,
               hinge="print-in-place", latch="clip", knuckles=None, barrel_d=6.0, pin_d=None,
               hinge_gap=None, clip_width=8.0, clips=None, magnet="6x3", label=None):
    """HINGED BOX: a base tray and a lid tray joined along one long edge by a barrel
    hinge, printed OPEN — both trays flat on the bed, mouths up, side by side — and folded shut
    after printing; a front latch holds it closed. Returns ``(base, lid, parts, spec)``:

      - ``base`` = the open box, centred in XY, floor at z=0, rim at z=``height``; outer size
        ``length`` x ``width``, vertical corners rounded by ``corner_radius``. Its BACK is +Y:
        the hinge spine hangs off the back wall, the latch is on the front (-Y) wall.
      - ``lid``  = the lid tray (rim at z=``lid_height``, default ``height``), in PRINT pose:
        mouth up, beside the base on +Y, back walls facing across the hinge. Close it with
        ``spec.close * lid`` (a half turn about the hinge axis); its rim then lands on the
        base rim and its outside is flush with the base's.
      - ``parts`` = the loose parts by name, each one Body: ``"hinge pin"`` for ``hinge="pin"``
        (push it through from -X after printing; its split tail snaps out past the +X knuckle);
        ``"clasp"``, ``"pivot screw"`` and ``"catch screw"`` for ``latch="toolbox"`` (every clasp
        in one solid set, CLOSED, in the closed frame; ``spec.clasp_open * clasp`` swings them all
        open on their common pivot line). The clasps and pivot screws ride on the LID: ``spec.close
        * part`` carries one onto the print-pose lid; the catch screws stay with the base.
      - ``spec`` = ``close`` (Location), ``axis_y`` / ``axis_z`` (the hinge axis runs along +X
        there; a +X turn of 0..180° closes the lid), ``open_range`` = (0, 180), ``hinge`` (the
        pip_hinge / pin_hinge spec: pin_r, bore_r, knuckle_centers…), ``hinge_length``,
        ``seam`` (the gap between the back walls), ``lid_height``, ``inner`` (usable
        length, width, base depth, lid depth), ``clip`` (snap_clip spec) and ``latch_x``, or
        ``toolbox`` (toolbox_latch spec), ``latch_x``, ``clasp_pivot`` (y, z, closed frame),
        ``clasp_pivot_print`` (y, z, the print-pose lid's), ``clasp_open``, or
        ``magnet`` (magnet_pocket spec) and ``magnet_xy`` (base frame), plus the inputs.

    The hinge is the catalog's own: ``hinge="print-in-place"`` is ``pip_hinge`` (knuckles print
    already interleaved round a captured pin, ``hinge_gap`` default 0.3), ``hinge="pin"`` is
    ``pin_hinge`` (bored knuckles, a separate printed pin or an M3 screw, ``pin_d`` default 3).
    Its axis sits at z = (height + lid_height)/2, ``spec.seam``/2 behind the back walls, so the
    two rims meet when the lid has turned 180°. Each tray carries its leaf on a SPINE — a block
    on the back wall's outer face with a 45° underside (prints without support) — carved
    ``hinge_gap`` clear round every knuckle of the other leaf, so the hinge turns through its
    whole half turn with nothing rubbing. A shallower lid (lid_height < height) keeps its spine
    ``hinge_gap`` off the base's back wall where the closed lid overlaps it.

    ``latch``:
      - ``"clip"``: ``snap_clip(catch="wall")`` arms standing on pads on the BASE's front wall,
        rising past the rim along the outside of the closed lid, their barbs clicking into
        windows in the lid's front wall (a 1.5 mm strip of wall under each window holds the
        ledge). The lid lies wholly above the hinge axis, so its wall arrives from inside and
        moves out onto its place: nothing but the 0.8 mm click is ridden over at any pair of
        depths. Open it by pulling the arm's tip out. One clip, two from 100 mm long (``clips=``
        to choose); the arm is 16 mm long and 1.6 thick where the base allows, shorter and
        thinner (to 1.2) on a shallower one, so its click stays under 1% root strain; needs
        ``height`` >= 12.6 mm and ``lid_height - floor`` >= 6.35 mm (the window); a tall, narrow
        box needs a deeper lid still, or the lid swings past the barb (it says how deep).
      - ``"toolbox"``: ``toolbox_latch`` — the Rugged-Box clip latch: a flat latch hanging from a
        screw in two ribs on the lid's front wall, its lower eyelet hooked over a screw in two
        ribs on the base's (M3 screws, buy them). The pivot sits min(9, lid_height/2) above the
        seam and the screw spacing (<= 20) shrinks so the pull tab stops 1 mm above the base's
        floor; that needs ``height`` >= 22.25 - that pivot height. One latch, two from 100 mm long
        (``clips=``). The latches print flat on their side.
      - ``"magnet"``: a boss in each front inner corner of both trays with a
        ``magnet_pocket(magnet)`` flush with the rim — four disc magnets (default 6x3), the
        lid pair facing the base pair. Mind the polarity when gluing.
      - ``"none"``: nothing; the lid rests shut.

    Fit and print: both trays print as returned in one job (the pin separately for "pin"); the
    hinge leaves clear each other by ``hinge_gap`` everywhere, so do not scale the result.
    ``height`` and ``lid_height`` are OUTER heights including the floor; ``lid_height`` <=
    ``height``. Cut ports, labels or dividers into either tray afterwards in this frame (for
    the lid, cut in print pose, or map a closed-pose cutter back with ``spec.close``: the half
    turn is its own inverse).
    """
    from build123d import Box, Cylinder, Pos, Rot, Rotation
    L, W, H = float(length), float(width), float(height)
    Hl = H if lid_height is None else float(lid_height)
    wall = float(wall)
    floor = wall if floor is None else float(floor)
    r = max(0.0, float(corner_radius))
    ctx = _label_context(label)
    if hinge not in ("print-in-place", "pin"):
        raise SelectionError(f"hinged_box():{ctx} hinge must be \"print-in-place\" or \"pin\" (got {hinge!r}).")
    if latch not in ("clip", "toolbox", "magnet", "none"):
        raise SelectionError(f"hinged_box():{ctx} latch must be \"clip\", \"toolbox\", \"magnet\" or \"none\" "
                             f"(got {latch!r}).")
    if L <= 0 or W <= 0 or H <= 0 or Hl <= 0 or wall <= 0 or floor <= 0:
        raise SelectionError(f"hinged_box():{ctx} length, width, height, lid_height, wall and floor must be > 0.")
    if Hl > H + 1e-9:
        raise SelectionError(f"hinged_box():{ctx} lid_height {Hl:g} is taller than height {H:g}: make the base the deeper half.")
    if L - 2.0 * wall < 6.0 or W - 2.0 * wall < 6.0:
        raise SelectionError(f"hinged_box():{ctx} walls leave no cavity — length/width must exceed 2*wall + 6 mm.")
    if Hl - floor < 2.0:
        raise SelectionError(f"hinged_box():{ctx} lid_height must exceed floor + 2 mm so the lid is a tray.")

    # ---- the hinge: one catalog hinge in its own frame (axis +X at y=0, z=barrel_r) ----
    bd = float(barrel_d)
    rb = bd / 2.0
    pip = hinge == "print-in-place"
    g = (0.3 if pip else PRINT_GAP) if hinge_gap is None else float(hinge_gap)
    end_clear = 1.0 if pip else 3.0          # a pin hinge's head and snap tail stand past its ends
    straight = L - 2.0 * max(r, wall)        # the back wall's flat stretch
    hl = straight - 2.0 * end_clear
    if hl < 12.0:
        raise SelectionError(f"hinged_box():{ctx} the back wall's straight run leaves {hl:.1f} mm of hinge (need >= 12): "
                             "lengthen the box or shrink corner_radius.")
    n = int(knuckles) if knuckles is not None else max(3, min(9, int(hl / 12.0)))
    if knuckles is None and n % 2 == 0:
        n -= 1
    spine_min = 1.2                          # spine material left outside the other leaf's carve
    s = rb + g + spine_min                   # axis distance behind each back wall's outer face
    reach = s - g
    if pip:
        leaf_a, leaf_b, hspec = pip_hinge(hl, leaf_t=rb, barrel_d=bd, pin_d=pin_d, gap=g, knuckles=n, reach=reach,
                                          label=label)
        pin = None
        a_k, b_k = hspec.leaf_a_knuckles, hspec.leaf_b_knuckles
    else:
        leaf_a, leaf_b, pin, hspec = pin_hinge(hl, leaf_w=reach - g / 2.0, leaf_t=rb, barrel_d=bd,
                                               pin_d=3.0 if pin_d is None else pin_d, gap=g, knuckles=n, label=label)
        cs = hspec.knuckle_centers
        a_k = tuple(cs[i] for i in range(len(cs)) if i % 2 == 0)
        b_k = tuple(cs[i] for i in range(len(cs)) if i % 2 == 1)
    kw = hspec.knuckle_w

    y_a = W / 2.0 + s                        # hinge axis, behind the base's back wall
    za = (H + Hl) / 2.0
    lid_y = 2.0 * y_a                        # lid tray centre, print pose
    close = Pos(0, y_a, za) * Rot(X=180) * Pos(0, -y_a, -za)
    to_axis = Pos(0, y_a, za - rb)           # hinge frame -> this frame
    if za - rb - (s - g / 2.0) - 1.0 < 0.0:
        raise SelectionError(f"hinged_box():{ctx} the box is too shallow for a {bd:g} mm hinge barrel's spine: "
                             f"raise height + lid_height above {2.0 * (rb + s + 1.0):.1f} mm or thin barrel_d.")

    def _carve(spine, centres, bored):
        # Relief round each of the OTHER leaf's knuckles, and the pin's bore wherever this
        # leaf's own knuckles are bored (the spine fills the barrel's footprint below the axis).
        for cx in centres:
            relief = Pos(cx, y_a, za) * Rotation(0, 90, 0) * Cylinder(rb + g, kw + 2.0 * g)
            spine = safe_cut(spine, relief, label="hinged_box knuckle relief")
        if bored:
            bore = Pos(0, y_a, za) * Rotation(0, 90, 0) * Cylinder(hspec.bore_r, hl + 2.0)
            spine = safe_cut(spine, bore, label="hinged_box pin bore")
        return spine

    # ---- BASE: tray + spine + leaf A ----
    base = _hb_tray(L, W, r, H, wall, floor, 0.0, "hinged_box base cavity")
    drop = s - g / 2.0                       # the spine's 45° underside spans the seam once
    wb = -rb                                 # spine underside at the axis: flush with the barrel bottom
    spine_a = _hb_profile([(-s - 1.0, 0.0), (-g / 2.0, 0.0), (-g / 2.0, wb), (-s, wb - drop), (-s - 1.0, wb - drop)], hl)
    spine_a = _carve(Pos(0, y_a, za) * spine_a, b_k, not pip)   # pip: leaf A's pin is part of the base
    base = safe_union(base, spine_a, label="hinged_box base spine")
    base = safe_union(base, to_axis * leaf_a, label="hinged_box base leaf")

    # ---- LID: tray (print pose) + spine + leaf B ----
    lid = _hb_tray(L, W, r, Hl, wall, floor, lid_y, "hinged_box lid cavity")
    w_l = Hl - za                            # lid rim relative to the axis (<= 0)
    if w_l > -1e-6:
        wbl = -rb
        pts = [(g / 2.0, 0.0), (s + 1.0, 0.0), (s + 1.0, wbl - drop), (s, wbl - drop), (g / 2.0, wbl)]
    else:
        # Above the lid's rim the spine stays `g` short of the back wall's plane: closed, that
        # stretch stands beside the base's back wall, which rises past the axis.
        wbl = min(-rb, w_l - 1.0)
        pts = [(g / 2.0, 0.0), (s - g, 0.0), (s - g, w_l), (s + 1.0, w_l), (s + 1.0, wbl - drop), (s, wbl - drop),
               (g / 2.0, wbl)]
    if za + wbl - drop < 0.0:
        raise SelectionError(f"hinged_box():{ctx} lid_height {Hl:g} is too shallow to carry the hinge spine: "
                             f"raise it to >= {Hl - (za + wbl - drop):.1f} mm or thin barrel_d.")
    spine_b = _carve(Pos(0, y_a, za) * _hb_profile(pts, hl), a_k, True)
    lid = safe_union(lid, spine_b, label="hinged_box lid spine")
    lid = safe_union(lid, to_axis * leaf_b, label="hinged_box lid leaf")
    parts = {}
    if pin is not None:
        parts["hinge pin"] = to_axis * pin  # pushed home: head at -X, split tail sprung out past +X

    extra = {}
    # ---- LATCH ----
    if latch == "clip":
        # The arm stands on a pad on the BASE's front wall and rises past the rim along the outside
        # of the lid's front wall; its barb clicks into a window in the LID. The lid lies wholly
        # above the hinge axis (z = (height + lid_height)/2 <= height), so as it swings shut its wall
        # arrives from INSIDE and moves out onto its place: it never meets the arm on the way, and
        # the barb rides over nothing but its own 0.8 mm click, whatever the two depths. (An arm hung
        # from a lid shallower than the base had its upper part above the axis, which swung in
        # through the base's wall and jammed.) The window leaves a 1.5 mm strip of the lid's wall
        # under it for the ledge to hold. The arm is 16 long where the base allows (1.6 thick, its
        # 0.8 mm click at 0.97 % root strain, standing), shorter on a shallower base and THINNER with
        # it (to 1.2, three 0.4 perimeters) so the same click stays inside snap_clip's 1 % budget.
        strip = 1.5
        y_w = -W / 2.0                       # the base's front wall, outer face (closed frame = base frame)
        for t_arm in (1.6, 1.5, 1.4, 1.3, 1.2):
            rf = 0.5 * t_arm
            so = rf + 0.2                    # daylight between the arm's root toe and the wall
            d = so + t_arm + rf + 0.6        # how far the pad reaches out from the wall
            _, _, probe = snap_clip(16.0, width=float(clip_width), thickness=t_arm, hook=so + 0.8, catch="wall",
                                    catch_t=wall, standoff=so, max_strain=1.0, label=label)
            # The ledge sits `gap` over the strip; the pad's 45 degree wedge under the root stays on the base.
            arm_len = min(16.0, H + strip + probe.gap + probe.barb_h - 1.0 - d)
            try:
                hook, window, cspec = snap_clip(arm_len, width=float(clip_width), thickness=t_arm, hook=so + 0.8,
                                                catch="wall", catch_t=wall, standoff=so, label=label)
                break
            except SelectionError as err:
                if "strains the root" not in str(err) and "to flex at all" not in str(err):
                    raise
                if t_arm <= 1.2:
                    raise SelectionError(
                        f"hinged_box():{ctx} the base is {H - floor:.1f} mm deep inside, too shallow for the clip latch "
                        "(its arm stands on the base's front wall, and even a 1.2 mm arm that short would crack bending "
                        "past its catch): make the base deeper, or use latch=\"magnet\" / \"none\".")
        z_root = H + strip + cspec.gap - cspec.ledge_z
        lid_need = z_root + cspec.window_z[1] - H    # the window stays under the lid's floor
        if Hl - floor < lid_need - 1e-6:
            raise SelectionError(f"hinged_box():{ctx} the clip's window needs the lid {lid_need:.1f} mm deep inside "
                                 f"(lid_height >= {lid_need + floor:.1f}): deepen the lid, or use latch=\"magnet\" / \"none\".")
        # It holds only if, opening, the strip under the window meets the ledge before the swing has
        # carried it inward past the barb's tip: on a tall, narrow box under a shallow lid the strip
        # sits so high over the axis that it starts out almost straight inward and slips by.
        def _hold(lid_h):
            import math
            zc = (H + lid_h) / 2.0
            dy, dz = y_w - y_a, H + strip - zc
            th = 0.0
            while zc - dy * math.sin(th) + dz * math.cos(th) - (H + strip) < cspec.gap:
                th += 0.0002
            return cspec.engagement - (dy * math.cos(th) + dz * math.sin(th) - dy)

        held = _hold(Hl)
        if held < 0.4:
            need = next((h for h in [Hl + 0.5 * i for i in range(1, int(2 * (H - Hl)) + 1)] if _hold(h) >= 0.4), None)
            fix = (f"deepen the lid to lid_height >= {need:g}" if need is not None
                   else "no lid depth makes it catch on a box this tall and narrow")
            raise SelectionError(f"hinged_box():{ctx} under a {Hl - floor:.1f} mm deep lid the lid would swing past the "
                                 f"clip's barb instead of catching on it: {fix}, or use latch=\"magnet\" / \"none\".")
        k = (1 if L < 100.0 else 2) if clips is None else int(clips)
        xs = [0.0] if k == 1 else [-L / 2.0 + (i + 0.5) * L / k for i in range(k)]
        pad_w = float(clip_width) + 2.0
        for x in xs:
            place = Pos(x, y_w - so, z_root)              # barb faces +Y: into the lid's window once closed
            pad = _hb_profile([(y_w + 1.0, z_root), (y_w - d, z_root), (y_w - d, z_root - 1.0),
                               (y_w, z_root - 1.0 - d), (y_w + 1.0, z_root - 1.0 - d)], pad_w)
            base = safe_union(base, Pos(x, 0, 0) * pad, label="hinged_box clip pad")
            base = safe_union(base, place * hook, label="hinged_box clip")
            lid = safe_cut(lid, close * (place * window), label="hinged_box clip window")
        extra = {"clip": cspec, "latch_x": tuple(xs), "clip_count": k, "clip_root_z": z_root, "clip_hold": held}
    elif latch == "toolbox":
        k = (1 if L < 100.0 else 2) if clips is None else int(clips)
        xs = [0.0] if k == 1 else [-L / 2.0 + (i + 0.5) * L / k for i in range(k)]
        above = min(9.0, Hl / 2.0)
        spacing = min(20.0, H + above - 2.5 * 4.5 - 1.0)
        if spacing < 10.0:
            raise SelectionError(f"hinged_box():{ctx} the toolbox latch needs height >= {22.25 - above:.2f} mm (its "
                                 f"screws 10 mm apart and its pull tab above the floor).")
        lid_ribs, base_ribs, clasp, screws, tspec = toolbox_latch(spacing=spacing, above=above, label=label)
        # Each rib pair stops where its tray does: closed, the lid spans z = 0 .. Hl and the base
        # z = -H .. 0 in the latch's frame.
        lid_ribs = lid_ribs & (Pos(0, 0, Hl / 2.0) * Box(L, 4.0 * W, Hl))
        base_ribs = base_ribs & (Pos(0, 0, -H / 2.0) * Box(L, 4.0 * W, H))
        pivot_s, catch_s = sorted(screws.solids(), key=lambda sol: -sol.center().Z)
        clasps, pivots, catches = [], [], []
        for x in xs:
            at = Pos(x, -W / 2.0, H)
            base = safe_union(base, at * base_ribs, label="hinged_box latch catch ribs")
            lid = safe_union(lid, close * (at * lid_ribs), label="hinged_box latch pivot ribs")
            clasps.append(at * clasp)
            pivots.append(at * pivot_s)
            catches.append(at * catch_s)
        from build123d import Compound
        parts["clasp"] = clasps[0] if k == 1 else Compound(clasps)
        parts["pivot screw"] = pivots[0] if k == 1 else Compound(pivots)
        parts["catch screw"] = catches[0] if k == 1 else Compound(catches)
        py, pz = tspec.pivot
        cy, cz = -W / 2.0 + py, H + pz
        extra = {"toolbox": tspec, "latch_x": tuple(xs), "clip_count": k, "clasp_pivot": (cy, cz),
                 "clasp_pivot_print": (2.0 * y_a - cy, 2.0 * za - cz),
                 "clasp_open": Pos(0, cy, cz) * Rot(X=-tspec.open_angle) * Pos(0, -cy, -cz)}
    elif latch == "magnet":
        cutter, mspec = magnet_pocket(magnet)
        b = mspec.mouth_d + 2.0
        overlap = min(1.0, wall / 2.0)
        mx = L / 2.0 - wall - b / 2.0 + overlap / 2.0
        my = -W / 2.0 + wall + b / 2.0 - overlap / 2.0
        if mx < b / 2.0 + 1.0:
            raise SelectionError(f"hinged_box():{ctx} the two {magnet} magnet bosses ({b:.1f} mm square) do not fit side by "
                                 f"side along a {L:g} mm front: lengthen the box or pick a smaller magnet.")
        if Hl < mspec.depth + 1.0:   # the boss is solid down to the tray's underside
            raise SelectionError(f"hinged_box():{ctx} a {mspec.depth:g} mm deep magnet pocket needs lid_height >= "
                                 f"{mspec.depth + 1.0:g} mm.")
        base_hull = _hb_prism(L, W, r, H, 0.0)
        lid_hull = _hb_prism(L, W, r, Hl, 0.0, lid_y)
        for sx in (-1.0, 1.0):
            boss = Pos(sx * mx, my, H / 2.0) * Box(b + overlap, b + overlap, H)
            base = safe_union(base, boss & base_hull, label="hinged_box magnet boss")
            base = safe_cut(base, Pos(sx * mx, my, H) * cutter, label="hinged_box magnet pocket")
            ly = 2.0 * y_a - my               # the same corner, mirrored across the hinge
            boss = Pos(sx * mx, ly, Hl / 2.0) * Box(b + overlap, b + overlap, Hl)
            lid = safe_union(lid, boss & lid_hull, label="hinged_box magnet boss")
            lid = safe_cut(lid, Pos(sx * mx, ly, Hl) * cutter, label="hinged_box magnet pocket")
        extra = {"magnet": mspec, "magnet_xy": ((-mx, my), (mx, my))}

    if label:
        base.label = f"{label}_base"
        lid.label = f"{label}_lid"
    spec = Spec("hinged_box", {
        "length": L, "width": W, "height": H, "lid_height": Hl, "wall": wall, "floor": floor, "corner_radius": r,
        "hinge_type": hinge, "latch": latch, "close": close, "axis_y": y_a, "axis_z": za, "open_range": (0.0, 180.0),
        "hinge": hspec, "hinge_length": hl, "hinge_gap": g, "seam": 2.0 * s, "lid_y": lid_y,
        "inner": (L - 2.0 * wall, W - 2.0 * wall, H - floor, Hl - floor), **extra,
    })
    return base, lid, parts, spec
# ---- components/enclosures/lip-lid-box.py ----


def _llb_rrect(length, width, radius):
    """Rounded rectangle sketch centered on the origin; plain rectangle once the corner
    radius is too small to matter (RectangleRounded needs both sides > 2*radius)."""
    from build123d import Rectangle, RectangleRounded
    r = min(float(radius), min(length, width) / 2.0 - 0.2)
    if r < 0.25:
        return Rectangle(length, width)
    return RectangleRounded(length, width, r)


def _llb_prism(length, width, radius, height, z0):
    """Rounded-rectangle prism, centered in XY, from z0 up to z0 + height."""
    from build123d import Pos, extrude
    return Pos(0, 0, z0) * extrude(_llb_rrect(length, width, radius), amount=height)


def _llb_ring(length, width, radius, thick, height, z0, label):
    """A rounded-rectangle RING (wall `thick`) from z0 up to z0 + height — the inner
    cutter runs 1 mm past both ends, so it is a clean through-cut, never a sliver."""
    outer = _llb_prism(length, width, radius, height, z0)
    inner = _llb_prism(length - 2.0 * thick, width - 2.0 * thick, radius - thick, height + 2.0, z0 - 1.0)
    return safe_cut(outer, inner, min_through=0.5, label=label)


def lip_lid_box(length, width, height, *, wall=2.4, lid_thickness=2.4, lip_height=1.5,
                gap=None, floor=None, corner_radius=3.0, notch=True, magnets=None, lip_wall=None, label=None):
    """Matched LIP-LID BOX: an open box whose rim steps down to a raised inner LIP, and a
    flush lid whose outer skirt drops over that lip and sits on the step — a tin lid, held
    by friction and gravity, nothing to flex. Returns ``(box, lid, spec)``, each part in its
    OWN frame (``spec.seat`` is the Location that seats the lid: ``lid_on = spec.seat * lid``;
    also step_z, lip_top_z, lip_wall, skirt_t, skirt_h, seated_plate_z, plate_clear):

      - ``box``  = hollow open-top box, centered in XY, base at z=0, step (where the lid
        skirt lands) at z=``height``; the inner half of the wall continues up as the lip to
        z = height + lip_height. Outer size ``length`` x ``width``, corners rounded by
        ``corner_radius``. With ``notch=True`` a round finger scallop is cut into the outer
        wall below the step on the -X short side, so a nail gets under the lid's skirt.
      - ``lid``  = built RIGHT WAY UP FOR PRINTING: the flat plate lies on z=0..
        ``lid_thickness`` and a skirt (same outline as the box, flush outside) rises from
        it by ``lip_height + 0.2``. Print as returned (plate on the bed, skirt up).

    Seating it is one flip and one lift — the skirt's edge then rests on the step and the
    lid outside is flush with the box::

        box, lid, spec = lip_lid_box(60, 40, 25, lip_height=1.5)
        lid_on = spec.seat * lid     # = Pos(0, 0, 25 + 2.4 + 1.5 + 0.2) * (Rot(X=180) * lid)

    Give the two parts separate ``Body``s; pose the lid from model.py (as above) or from the
    managed assembly block. ``safe_cut`` your own feature holes into either part afterwards,
    in that part's own frame.

    Fit: the lip is ``wall/2`` thick (``lip_wall=`` to set it — ``(wall - gap)/2`` splits the wall
    evenly between lip and skirt, the thickest both can be on a thin wall); the skirt is the rest of
    the wall less ``gap`` and clears the lip by ``gap`` per side (default PRINT_GAP); the lip top clears the plate underside by 0.2 mm,
    so seated parts touch only skirt-edge-on-step. A 2.4 mm wall gives a 0.8 mm skirt (two
    perimeters) — use ``wall`` >= 3 for a lid that will be pried often.

    - ``floor`` = bottom thickness (default ``wall``); ``lip_height`` >= 0.6 and must fit
      below the step with 2 mm of cavity to spare.

    ``magnets=`` (a ``MAGNET_SIZES`` key such as ``"6x3"``, or ``(diameter, thickness)``) makes it a
    MAGNETIC lid: a square boss stands in each of the box's four inner corners up to the lip top,
    a ``magnet_pocket`` in its top face (magnet flush with the lip), and the lid's plate carries the
    four matching pockets in its underside — eight disc magnets, the lid's four facing the box's
    across the 0.2 mm plate clearance plus each pocket's 0.2 sink. The plate thickens to the pocket
    depth + 1 mm where it must (``spec.lid_thickness``). Glue each pair with opposite poles facing.
    The bosses take ``spec.magnet_boss`` x ``spec.magnet_boss`` out of each cavity corner;
    ``spec.magnet_xy`` = the four pocket centres (box frame; the lid's are the same, mirrored in y).
    """
    from build123d import Cylinder, Pos, Rot
    L, W, H = float(length), float(width), float(height)
    if L <= 0 or W <= 0 or H <= 0:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} length/width/height must be > 0.")
    wall = float(wall)
    t = float(lid_thickness)
    g = PRINT_GAP if gap is None else float(gap)
    lip_h = float(lip_height)
    floor = wall if floor is None else float(floor)
    r = max(0.0, float(corner_radius))
    if wall <= 0 or t <= 0 or floor <= 0 or g < 0:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} wall, lid_thickness and floor must be > 0; gap >= 0.")
    if L - 2.0 * wall < 4.0 or W - 2.0 * wall < 4.0:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} walls leave no cavity — length/width must exceed 2*wall + 4 mm.")
    if lip_h < 0.6:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} lip_height must be >= 0.6 mm to register the lid.")
    if H - floor < lip_h + 2.0:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} height - floor must exceed lip_height + 2 mm.")
    mspec = None
    if magnets is not None:
        cutter, mspec = magnet_pocket(*magnets) if isinstance(magnets, (tuple, list)) else magnet_pocket(magnets)
        t = max(t, mspec.depth + 1.0)          # 1 mm of plate left over each lid pocket
    lip_wall = wall / 2.0 if lip_wall is None else float(lip_wall)
    if lip_wall < 0.6 or lip_wall > wall - 0.6:
        raise SelectionError(f"lip_lid_box():{_label_context(label)} lip_wall {lip_wall:g} must leave both the lip and the "
                             f"outer band at least 0.6 mm of a {wall:g} mm wall.")
    skirt_t = wall - lip_wall - g
    if skirt_t < 0.6:
        raise SelectionError(
            f"lip_lid_box():{_label_context(label)} the lid skirt would be {skirt_t:.2f} mm thick (wall - lip_wall - gap); "
            f"use wall >= {2.0 * (g + 0.6):.1f} or a smaller gap."
        )
    plate_clear = 0.2                      # lip top to plate underside when seated
    skirt_h = lip_h + plate_clear          # skirt free height above the plate
    r_in = r - wall                        # cavity corner radius
    r_lip = r - (wall - lip_wall)          # lip outer corner radius

    # ---- BOX (own frame; step at z=H, lip to H+lip_h) ----
    box = _llb_prism(L, W, r, H + lip_h, 0.0)
    cavity = _llb_prism(L - 2.0 * wall, W - 2.0 * wall, r_in, H + lip_h, floor)
    box = safe_cut(box, cavity, min_through=0.2, label="lip_lid_box cavity")
    # Step: remove the OUTER half of the wall above z=H (the ring reaches 1 mm outside the
    # box and 1 mm above the lip so every face of the cut is a clean through-cut).
    step = _llb_ring(L + 2.0, W + 2.0, r + 1.0, (wall - lip_wall) + 1.0, lip_h + 1.0, H, "lip_lid_box step")
    box = safe_cut(box, step, min_through=0.1, label="lip_lid_box step")
    if notch:
        # Finger scallop on the -X short side: a cylinder along X through the outer band only
        # (the lip behind it stays whole), dipping 4 mm below the step.
        nr = min(7.0, W * 0.25)
        band = (wall - lip_wall) + 1.0
        scallop = Pos(-L / 2.0 - 1.0 + band / 2.0, 0, H + nr - 4.0) * Cylinder(nr, band, rotation=(0, 90, 0))
        box = safe_cut(box, scallop, min_through=0.1, label="lip_lid_box notch")

    magnet_extra = {}
    if mspec is not None:
        # A boss in each inner corner, the box's own wall and lip merged into it (1 mm overlap), from
        # the floor up to the lip top, the pocket flush with that top.
        from build123d import Box
        b = mspec.mouth_d + 2.0
        ov = min(1.0, lip_wall)
        mx = L / 2.0 - wall - b / 2.0 + ov / 2.0
        my = W / 2.0 - wall - b / 2.0 + ov / 2.0
        if mx < b / 2.0 + 1.0 or my < b / 2.0 + 1.0:
            raise SelectionError(f"lip_lid_box():{_label_context(label)} four {mspec.magnet_d:g} mm magnet bosses "
                                 f"({b:.1f} mm square) do not fit a {L - 2.0 * wall:g} x {W - 2.0 * wall:g} cavity: "
                                 "enlarge the box or pick a smaller magnet.")
        if H + lip_h - floor < mspec.depth + 1.0:
            raise SelectionError(f"lip_lid_box():{_label_context(label)} the box is too shallow for a "
                                 f"{mspec.depth:g} mm deep magnet pocket over the floor.")
        # Clipped to the LIP's outline, not the box's: above the step the outer band belongs to the
        # lid's skirt, and a square boss corner clipped only to the outer outline poked into it.
        band = wall - lip_wall
        hull = _llb_prism(L - 2.0 * band, W - 2.0 * band, r - band, H + lip_h, 0.0)
        top = H + lip_h
        xy = [(sx * mx, sy * my) for sx in (-1.0, 1.0) for sy in (-1.0, 1.0)]
        for x, y in xy:
            boss = Pos(x, y, top / 2.0) * Box(b + ov, b + ov, top)
            box = safe_union(box, boss & hull, label="lip_lid_box magnet boss")
            box = safe_cut(box, Pos(x, y, top) * cutter, label="lip_lid_box magnet pocket")
        magnet_extra = {"magnet": mspec, "magnet_xy": tuple(xy), "magnet_boss": b}

    # ---- LID (own frame, print orientation; plate z=0..t, skirt up to t+skirt_h) ----
    plate = _llb_prism(L, W, r, t, 0.0)
    skirt = _llb_ring(L, W, r, skirt_t, skirt_h + 1.0, t - 1.0, "lip_lid_box skirt")
    lid = safe_add(plate, skirt, min_overlap=0.9, label="lip_lid_box skirt")
    if mspec is not None:
        # The plate's top face here is its underside once seated: the pockets open there, over the bosses.
        for x, y in magnet_extra["magnet_xy"]:
            lid = safe_cut(lid, Pos(x, -y, t) * cutter, label="lip_lid_box lid magnet pocket")
    if label:
        box.label = f"{label}_box"
        lid.label = f"{label}_lid"
    seated_top = H + lip_h + plate_clear + t
    spec = Spec("lip_lid_box", {
        "length": L, "width": W, "height": H, "wall": wall, "floor": floor, "gap": g, "lid_thickness": t,
        "step_z": H, "lip_height": lip_h, "lip_top_z": H + lip_h, "lip_wall": lip_wall, "skirt_t": skirt_t,
        "skirt_h": skirt_h, "plate_clear": plate_clear, "seat": Pos(0, 0, seated_top) * Rot(X=180),
        "seated_plate_z": (seated_top - t, seated_top), "inner_clear": (L - 2.0 * wall, W - 2.0 * wall),
        **magnet_extra,
    })
    return box, lid, spec
# ---- components/enclosures/sliding-lid-box.py ----


import math


def _sld_rrect_prism(length, width, radius, height, z0=0.0):
    """Rounded-rectangle prism centred in XY from z0 up; a plain box once the radius is negligible."""
    from build123d import Box, Pos, RectangleRounded, extrude
    r = min(float(radius), min(length, width) / 2.0 - 0.2)
    if r < 0.25:
        return Pos(0, 0, z0 + height / 2.0) * Box(length, width, height)
    return Pos(0, 0, z0) * extrude(RectangleRounded(length, width, r), amount=height)


def sliding_lid_box(length, width, height, *, wall=2.0, floor=None, lid_thickness=4.0, rail_w=4.0,
                    rail_h=2.4, flare=1.0, land=6.0, gap=None, detent=None, corner_radius=0.0, label=None):
    """SLIDING-LID BOX: an open box whose two long rims carry dovetail rails, and a lid
    with the matching sockets that slides in from the +X end, stops against a raised wall at
    the -X end and clicks home on two detent pegs. Returns ``(box, lid, spec)``:

      - ``box``  = hollow box, centered in XY, base at z=0, long rims at z=``height``; inside
        each long wall a ``land`` wide ledge (45° under it, prints without support) carries a
        dovetail TAIL running along X; the -X end wall rises ``lid_thickness`` above the rims
        as the stop; the +X end wall's top carries two detent DIMPLES.
      - ``lid``  = built RIGHT WAY UP FOR PRINTING: the top face lies on z=0, the plate is
        ``lid_thickness`` thick, the two dovetail SOCKETS are cut into its z=``lid_thickness``
        face (the underside once seated) and run the lid's full length, open at both ends;
        two detent PEGS stand on that face near the +X end and drop into the dimples when the
        lid is home — sliding open lifts them over the rim edge for the first couple of mm,
        then they are past the box in free air. Print as returned (top on the bed; the pegs
        print standing, 1.3 mm tall).
      - ``spec`` = ``seat`` (the Location that seats the lid closed: ``lid_on = spec.seat *
        lid``; slide it open with ``Pos(d, 0, 0) * (spec.seat * lid)``), lid_length, lid_x,
        rail_y (±), rail_w / rail_h / flare, undercut, play (how far the lid can lift before
        the flanks touch), travel, entry ("+x"), stop_x, land, peg_h, detent_x / detent_y,
        plus the inputs.

    Mate: a ``circular`` mate from a lid peg's base ring (``spec.peg_r`` at z = ``spec.rim_z``, lid
    seated) to its dimple's mouth ring (``spec.dimple_r``) seats it exactly; add
    ``Slider(travel=(0, spec.travel), axis=(1, 0, 0), drive="sweep")`` for the motion (the demo
    does both).

    Fit: the sockets clear the tails by ``gap`` (default PRINT_GAP) on every face; the undercut
    is ``flare - gap`` per flank (the helper refuses a flare that cannot capture); the lid is
    ``wall + gap`` shorter than the box so it clears the stop; the pegs stand ``play + detent``
    tall, so closing forces the lid over them by ``detent`` (default 0.3 = a clean click on a 4 mm
    lid; where that would bend the lid past 2% the default eases down, to 0.15 at least). The
    pegs stand on the lid skin inboard of the sockets (``spec.detent_y``); the dimples sit
    ``spec.rim_land`` in from the end wall's outer face, on pads grown inside that wall (45° under
    them, no support) — that rim is what the pegs ride over.
    ``spec.detent_strain`` = the lid's bending strain riding over it (the strip between the
    rails as a beam); over 2% the helper refuses an explicit ``detent``. Prove the click in a check with
    ``measure.escape(spec.seat * lid, box, pull=(6, 0, 0), slack={"Z": (0, spec.play)})``: it
    must read HELD — a pull with no lift slack proves nothing, the dovetail play lifts it free. Keep ``lid_thickness >= rail_h + gap + 1.2`` (skin above the socket) and ``width``
    wide enough for two lands plus 4 mm between them.

    ``corner_radius`` rounds the box's four vertical corners (the cavity's by ``corner_radius - wall``)
    and the lid's two ENTRY-end corners to match, so the closed box reads as one rounded block; the
    lid's stop end stays square, it butts the stop wall. Rails, lands and the stop are clipped to the
    rounded outline. 0 (the default) is the square box.
    """
    from build123d import Box, Plane, Polygon, Pos, Rot, Rotation, extrude
    L, W, H = float(length), float(width), float(height)
    if L <= 0 or W <= 0 or H <= 0:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} length/width/height must be > 0.")
    wall = float(wall)
    floor = wall if floor is None else float(floor)
    t = float(lid_thickness)
    g = PRINT_GAP if gap is None else float(gap)
    rw, rh, fl, land = float(rail_w), float(rail_h), float(flare), float(land)
    if wall <= 0 or floor <= 0 or t <= 0 or rw <= 0 or rh <= 0 or land <= 0 or g < 0:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} wall, floor, lid_thickness, rail_w, rail_h and land must be > 0; gap >= 0.")
    if t < rh + g + 1.2:
        raise SelectionError(
            f"sliding_lid_box():{_label_context(label)} lid_thickness {t:g} leaves under 1.2 mm above the socket "
            f"(rail_h + gap = {rh + g:g}); use lid_thickness >= {rh + g + 1.2:.1f}.")
    if W - 2.0 * (wall + land) < 4.0:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} width must exceed 2*(wall + land) + 4 mm for the lands.")
    if H - floor < land + 2.0:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} height - floor must exceed land + 2 so the land's 45° support fits.")
    if L < 3.0 * wall + 12.0:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} length is too short for a stop, a lid and a detent.")

    # ---- the rails: one dovetail_pair sized once, its spec reused everywhere ----
    rail_len = L - wall                       # from the stop's inner face to the +X end
    tail, _socket, rail = dovetail_pair(rail_len, rw, rh, flare=fl, gap=g)
    lid_len = L - wall - g
    _tail2, socket, _ = dovetail_pair(lid_len + 2.0, rw, rh, flare=fl, gap=g)
    y_r = W / 2.0 - wall - land / 2.0         # rail centre, on each land
    skin = W / 2.0 - (y_r + rail.socket_top_w / 2.0)
    if skin < 1.0:
        raise SelectionError(
            f"sliding_lid_box():{_label_context(label)} the lid skin outside each socket would be {skin:.2f} mm; "
            "widen land or narrow rail_w.")

    # ---- BOX ----
    r = max(0.0, float(corner_radius))
    rounded = r >= 0.25
    box = _sld_rrect_prism(L, W, r, H)
    cavity = _sld_rrect_prism(L - 2.0 * wall, W - 2.0 * wall, r - wall, H - floor + 2.0, floor)
    box = safe_cut(box, cavity, min_through=0.5, label="sliding_lid_box cavity")
    # Everything added above the floor stays inside the rounded outline (a land's root, a rail's end
    # or the stop's corners would otherwise stand proud of a rounded corner).
    hull = _sld_rrect_prism(L, W, r, H + t + 2.0) if rounded else None
    land_t = 2.0
    for sign in (-1.0, 1.0):
        # Land profile in the YZ plane: a `land` wide strip under the rim with a 45° underside,
        # 1 mm into the wall so the union sees real overlap.
        y_in = sign * (W / 2.0 - wall)                       # wall inner face
        y_edge = sign * (W / 2.0 - wall - land)              # land's inner edge
        y_root = sign * (W / 2.0 - wall + 1.0)
        pts = [(y_root, H), (y_edge, H), (y_edge, H - land_t), (y_in, H - land_t - land), (y_root, H - land_t - land)]
        strip = extrude(Plane.YZ * Polygon(pts, align=None), amount=rail_len / 2.0, both=True)
        strip = strip.moved(Pos(wall / 2.0, 0, 0))
        rail_part = tail.moved(Pos(wall / 2.0, sign * y_r, H))
        if hull is not None:
            strip = strip & hull
            rail_part = rail_part & hull
        box = safe_union(box, strip, label="sliding_lid_box land")
        box = safe_union(box, rail_part, label="sliding_lid_box rail")
    stop = Pos(-L / 2.0 + wall / 2.0, 0, H + t / 2.0 - 0.5) * Box(wall, W, t + 1.0)
    if hull is not None:
        stop = stop & hull
    box = safe_union(box, stop, label="sliding_lid_box stop")
    # Detent: pegs on the LID (near its entry end), dimples in the box's entry end wall top — the
    # lid's pegs leave the box entirely once it is open, so only the first few mm of travel ride
    # over the rim; pegs on the box would sit under the lid for the whole slide.
    # The dimple must sit in SOLID rim: the material between it and the end wall's outer face
    # is what the peg rides over, both ways. Centred in a 2 mm wall, a Ø2.1 dimple cut through
    # both faces and left slivers no printer makes — the lid slid out once lifted by its play.
    # So the dimple sits `rim_land` in from the outer face, on a pad grown inside the end wall.
    # The pegs stand on solid lid skin INBOARD of the sockets: at W/4 on a box under ~40 mm wide
    # they landed inside the socket groove, standing on the rail (a 30 mm box could not lift its
    # lid at all and its pegs never reached their dimples).
    peg_d = 2.0
    detent_y = min(W / 4.0, y_r - rail.socket_top_w / 2.0 - peg_d / 2.0 - 0.4)
    if detent_y < peg_d / 2.0 + 0.5:
        raise SelectionError(f"sliding_lid_box():{_label_context(label)} no room for the detent pegs between the sockets; "
                             "widen the box or narrow rail_w.")
    # Riding over the rim the lid must bend by `bite` beyond its play: the strip between the
    # rails, simply supported at the rails, loaded at the pegs (a = peg to rail). Root strain of
    # that beam: 3*bite*t / (a*(3*span - 4*a)). The default bite eases off from 0.3 to stay at
    # 2%, down to 0.15 — under that the click is not felt.
    a_pr = y_r - detent_y
    span = 2.0 * y_r
    per_bite = 3.0 * t / (a_pr * (3.0 * span - 4.0 * a_pr))
    if detent is None:
        bite = min(0.3, math.floor(0.02 / per_bite * 100.0) / 100.0)
        if bite < 0.15:
            raise SelectionError(
                f"sliding_lid_box():{_label_context(label)} even a 0.15 mm detent bends the lid {100 * 0.15 * per_bite:.1f}% "
                "(limit 2%): widen the box or thin the lid.")
    else:
        bite = float(detent)
    detent_strain = bite * per_bite
    if detent_strain > 0.02:
        raise SelectionError(
            f"sliding_lid_box():{_label_context(label)} riding the detent bends the lid {100 * detent_strain:.1f}% "
            f"(limit 2%): lower detent ({bite:g}) or thin the lid.")
    peg_h = rail.play + bite
    rim_land = 1.0
    peg, dimple, peg_spec = pin_and_bore(peg_d, peg_h, fit="snug", through=None, lead_in=min(0.6, 0.5 * peg_h))
    dimple_r = peg_spec.bore_r
    detent_x = L / 2.0 - rim_land - dimple_r
    x_in = L / 2.0 - wall                       # end wall inner face
    x_pad = detent_x - dimple_r - 1.0           # pad's inner edge: 1 mm of rim behind the dimple too
    pad_d = x_in - x_pad
    pad_w = 2.0 * (dimple_r + 1.5)
    pad_t = peg_h + 0.5 + 0.5                   # flat under the dimple, then 45° to the wall
    for sign in (-1.0, 1.0):
        if pad_d > 0:
            prof = [(x_in + 1.0, H), (x_pad, H), (x_pad, H - pad_t), (x_in, H - pad_t - pad_d), (x_in + 1.0, H - pad_t - pad_d)]
            pad = extrude(Plane.XZ * Polygon(prof, align=None), amount=pad_w / 2.0, both=True)
            box = safe_union(box, pad.moved(Pos(0, sign * detent_y, 0)), label="sliding_lid_box detent pad")
        box = safe_cut(box, Pos(detent_x, sign * detent_y, H) * hang_from(dimple, 0.0), min_through=0.2, label="sliding_lid_box dimple")

    # ---- LID (print orientation: top on z=0, sockets cut from the z=t face) ----
    lid = Pos(0, 0, t / 2.0) * Box(lid_len, W, t)
    if rounded:
        # Rounded only at the entry (+X) end, where it is flush with the box's rounded corners once
        # home; the stop end stays square against the stop wall.
        x_c0 = (wall + g) / 2.0                 # the seated lid's centre in the box frame
        lid = lid & (Pos(-x_c0, 0, 0) * _sld_rrect_prism(L, W, r, t + 2.0, -1.0))
    x_c = (wall + g) / 2.0                     # lid centre, seated
    for sign in (-1.0, 1.0):
        cutter = Pos(0, sign * y_r, t) * (Rotation(180, 0, 0) * socket)
        lid = safe_cut(lid, cutter, min_through=0.5, label="sliding_lid_box socket")
        lid = safe_union(lid, stand_on(peg, t).moved(Pos(detent_x - x_c, sign * detent_y, 0)), label="sliding_lid_box detent peg")
    if label:
        box.label = f"{label}_box"
        lid.label = f"{label}_lid"
    spec = Spec("sliding_lid_box", {
        "length": L, "width": W, "height": H, "wall": wall, "floor": floor, "gap": g, "lid_thickness": t,
        "rim_z": H, "lid_length": lid_len, "lid_x": x_c, "seat": Pos(x_c, 0, H + t) * Rot(X=180),
        "entry": "+x", "stop_x": -L / 2.0 + wall, "travel": lid_len, "land": land, "land_t": land_t,
        "rail_y": y_r, "rail_w": rw, "rail_h": rh, "flare": fl, "undercut": rail.undercut, "play": rail.play,
        "socket_top_w": rail.socket_top_w, "lid_skin": skin, "detent_x": detent_x, "detent_y": detent_y,
        "peg_d": peg_d, "peg_r": peg_d / 2.0, "peg_h": peg_h, "dimple_r": dimple_r, "bite": bite,
        "rim_land": rim_land, "detent_strain": detent_strain,
    })
    return box, lid, spec
# ---- components/enclosures/snap-lid-box.py ----


def _slb_rrect(length, width, radius, label=None):
    """Rounded rectangle sketch centered on the origin; plain rectangle once the corner
    radius is too small to matter (RectangleRounded needs both sides > 2*radius). A radius
    larger than the short side allows is capped — and reported, because a box whose corner
    radius reaches half its width was meant to be ROUND, which this helper cannot make."""
    from build123d import Rectangle, RectangleRounded
    cap = min(length, width) / 2.0 - 0.2
    r = min(float(radius), cap)
    if float(radius) > cap + 1e-6 and label is not None:
        _note("corner-radius-capped",
              f"{label}: corner_radius {float(radius):g} capped to {cap:.2f} (half the short side less 0.2) — "
              "the box stays rectangular with 0.4 mm flats; a round container with a snap lid is snap_cap().",
              label)
    if r < 0.25:
        return Rectangle(length, width)
    return RectangleRounded(length, width, r)


def _slb_prism(length, width, radius, height, z0, label=None):
    """Rounded-rectangle prism, centered in XY, from z0 up to z0 + height."""
    from build123d import Pos, extrude
    return Pos(0, 0, z0) * extrude(_slb_rrect(length, width, radius, label), amount=height)


def _slb_inset_face(outline, length, width, radius, inset, label=None):
    """The box outline shrunk INWARD by `inset`, as a flat face at z=0."""
    from build123d import offset
    if outline is None:
        return _slb_rrect(length - 2.0 * inset, width - 2.0 * inset, radius - inset, label)
    return outline if abs(inset) < 1e-9 else offset(outline, amount=-float(inset))


def _slb_inset_prism(outline, length, width, radius, inset, height, z0, label=None):
    """The box outline shrunk INWARD by `inset`, as a prism from z0 up to z0 + height: the
    rounded rectangle with concentric corners (radius - inset), or an `offset` of the given
    outline. Every ring of the box and lid is two of these, so a custom outline gets the
    same bead / groove / skirt numbers as the rectangle."""
    from build123d import Pos, extrude, offset
    if outline is None:
        return _slb_prism(length - 2.0 * inset, width - 2.0 * inset, radius - inset, height, z0, label)
    face = outline if abs(inset) < 1e-9 else offset(outline, amount=-float(inset))
    try:
        area = face.area
    except Exception:
        area = None
    if area is not None and area <= 1e-6:
        raise SelectionError(
            f"snap_lid_box():{_label_context(label)} the outline vanishes when inset by {inset:g} mm — its "
            "narrowest part is thinner than 2*(wall + gap + skirt): widen it or thin the wall.")
    return Pos(0, 0, z0) * extrude(face, amount=height)


def _slb_ring(outline, length, width, radius, inset_out, inset_in, height, z0, label):
    """A RING between two insets of the outline, from z0 up to z0 + height — the inner cutter
    runs 1 mm past both ends, so it is a clean through-cut, never a sliver."""
    outer = _slb_inset_prism(outline, length, width, radius, inset_out, height, z0)
    inner = _slb_inset_prism(outline, length, width, radius, inset_in, height + 2.0, z0 - 1.0)
    return safe_cut(outer, inner, min_through=0.5, label=label)


def snap_lid_box(length=None, width=None, height=None, *, wall=2.4, lid_thickness=2.4, skirt_height=8.0,
                 gap=None, bead=0.6, floor=None, corner_radius=3.0, outline=None, label=None):
    """Matched snap-fit BOX + LID: an open box and a lid whose skirt nests INSIDE the opening
    and clicks into a groove below the rim. Returns ``(box, lid, spec)``, each part in its
    OWN frame:

      - ``box``  = hollow open-top box, centered in XY, base at z=0, rim at z=``height``
        (outer size ``length`` x ``width`` x ``height``, vertical corners rounded by
        ``corner_radius``). Its inner wall carries the snap GROOVE ``skirt_height`` below
        the rim.
      - ``lid``  = built RIGHT WAY UP FOR PRINTING: the flat top plate lies on z=0..
        ``lid_thickness`` and the skirt rises from it to z = lid_thickness + skirt_height,
        with the snap BEAD on the skirt's outer face just short of the tip. Print it as
        returned (plate on the bed, skirt up, no supports).
      - ``spec`` = the numbers, box frame unless named otherwise (print it): ``seat`` (the
        Location that seats the lid: ``lid_on = spec.seat * lid``), rim_z, seated_plate_z,
        groove_z (z0, z1), groove_depth, bead_h, bead_z_seated, skirt_height, skirt_tip_z
        (seated), under_skirt_z, skirt_reach (how far in from the outer face the seated skirt
        reaches — posts, dividers and magnets must stay inside ``inner_clear`` above
        ``under_skirt_z``; for an outline, inner_clear is the bounding size of the inward
        offset, not a clear band at every y), skirt_wall, engagement (bead - gap),
        wall_behind_groove, lid_skirt_z and lid_bead_z (lid frame), plus every input
        (length, width, height, wall, floor, gap, bead, lid_thickness).

    Seating it on the box is one flip and one lift — the plate then rests on the rim::

        box, lid, spec = snap_lid_box(60, 40, 25)
        lid_on = spec.seat * lid          # = Pos(0, 0, 25 + 2.4) * (Rot(X=180) * lid)

    Give the two parts separate ``Body``s; pose the lid from model.py (as above) or from the
    managed assembly block — a planar mate seats it: the lid side is the PLATE FACE THE SKIRT
    RISES FROM (z = lid_thickness in print orientation, the ring outside the skirt), the box
    side is the rim, both anchored with ``.nearest(p)`` at the same (x, y) if the rim has a
    notch. The mate's 180° flip turns about Y; for an asymmetric outline add ``spin=180`` and
    mirror the anchors in y, or just use ``spec.seat``. ``safe_cut`` your own feature holes
    (ports, vents, windows, a lens)
    into either part afterwards, in that part's own frame; the rim is only ``wall`` wide,
    so magnets and screws go on posts inside ``inner_clear``, not in the rim.

    ``outline=`` takes ANY closed outline (a Sketch / Face in the XY plane, centered where
    you want the box centered) instead of the rounded rectangle: a hexagon, a rectangle
    with one chamfered corner, a stadium. Pass ``length``/``width`` as None then (they are
    read from the outline's bounding box); the lid outline is mirrored in Y so
    ``spec.seat`` still seats it. The outline's inward offsets by wall + gap + skirt must
    survive, so keep its concave corner radii above ~``wall + gap + 2`` or its narrowest waist
    above ``2*(wall + gap + skirt_wall) + 2``; sharp CONVEX corners (a chamfer's vertices) are
    fine. ``corner_radius`` (default 3.0) is ignored with an outline.

    Why bead + groove, and why the skirt clears the wall: hand-rolled snap lids fail two
    ways — the skirt collides with the wall (no clearance), or the catch is a knife-edge
    through-window that prints as a sliver. Here the skirt clears every wall by ``gap`` per
    side (default PRINT_GAP), the bead is a continuous ring, and the groove is ``gap``
    larger than the bead in every direction, so seated parts touch only plate-on-rim.
    The click comes from the skirt flexing over ``bead - gap`` of engagement (0.2 mm at the
    defaults: a light, repeatable snap on a 2.4 mm wall; raise ``bead`` to 0.8 for a firmer one).
    The bead is a 45° ridge on both flanks: the tip-side flank cams the skirt in as it meets
    the rim, the other lets the lid pry off.

    - ``wall`` = box wall; ``floor`` = bottom thickness (default ``wall``); the groove leaves
      ``wall - bead - gap`` of wall behind it (must stay >= 0.8 mm).
    - ``skirt_height`` must fit between the floor and the rim with 2 mm to spare.
    - Thin walls or a tiny ``corner_radius`` fall back to square inner corners automatically;
      a ``corner_radius`` at or past half the short side is capped (warning
      ``corner-radius-capped``) — a ROUND box is ``snap_cap()``.
    """
    from build123d import Plane, Pos, Rot, extrude, mirror
    if outline is not None:
        try:
            bb = outline.bounding_box()
            ol, ow = float(bb.max.X - bb.min.X), float(bb.max.Y - bb.min.Y)
        except Exception:
            raise SelectionError(f"snap_lid_box():{_label_context(label)} outline must be a closed Sketch / Face in the XY plane.")
        if ol <= 0 or ow <= 0:
            raise SelectionError(f"snap_lid_box():{_label_context(label)} outline has no area.")
        if length is not None or width is not None:
            raise SelectionError(f"snap_lid_box():{_label_context(label)} pass EITHER length/width OR outline=, not both.")
        length, width = ol, ow
    if length is None or width is None or height is None:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} need length, width, height (or outline= and height).")
    L, W, H = float(length), float(width), float(height)
    if L <= 0 or W <= 0 or H <= 0:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} length/width/height must be > 0.")
    wall = float(wall)
    t = float(lid_thickness)
    g = PRINT_GAP if gap is None else float(gap)
    bead = float(bead)
    floor = wall if floor is None else float(floor)
    r = max(0.0, float(corner_radius))
    skirt_height = float(skirt_height)
    if wall <= 0 or t <= 0 or floor <= 0 or bead <= 0 or g < 0:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} wall, lid_thickness, floor and bead must be > 0; gap >= 0.")
    if L - 2.0 * wall < 4.0 or W - 2.0 * wall < 4.0:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} walls leave no cavity — length/width must exceed 2*wall + 4 mm.")
    if wall - bead - g < 0.8:
        raise SelectionError(
            f"snap_lid_box():{_label_context(label)} the groove would leave only {wall - bead - g:.2f} mm of wall "
            f"(wall - bead - gap); use wall >= {bead + g + 0.8:.1f} or a smaller bead."
        )
    if skirt_height < 3.0 or skirt_height > H - floor - 2.0:
        raise SelectionError(
            f"snap_lid_box():{_label_context(label)} skirt_height must be between 3 and height - floor - 2 "
            f"(= {H - floor - 2.0:.1f} mm) so the groove stays clear of the floor."
        )
    if bead > g + 1.0:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} bead {bead} is too deep to flex over; keep it <= gap + 1.0.")

    skirt_wall = max(1.2, wall * 0.7)
    bead_h = max(1.0, bead * 2.0)          # bead height along the skirt
    tip = 0.3                              # skirt tip left plain beyond the bead (lead-in)
    sox, soy = L / 2.0 - wall - g, W / 2.0 - wall - g   # skirt outer half-extents: nest + clear
    if 2.0 * sox - 2.0 * skirt_wall < 2.0 or 2.0 * soy - 2.0 * skirt_wall < 2.0:
        raise SelectionError(f"snap_lid_box():{_label_context(label)} box too small for a skirt — enlarge length/width.")
    box_outline = outline
    lid_outline = None if outline is None else mirror(outline, about=Plane.XZ)   # Rot(X=180) maps y -> -y
    box_label = f"{label}_box" if label else "snap_lid_box"

    # ---- BOX (own frame; rim at z=H) ----
    box = _slb_inset_prism(box_outline, L, W, r, 0.0, H, 0.0, box_label)
    cavity = _slb_inset_prism(box_outline, L, W, r, wall, H, floor)
    box = safe_cut(box, cavity, min_through=0.2, label="snap_lid_box cavity")
    # Groove: the seated bead's envelope grown by `gap` all round; its inner boundary runs
    # 0.5 mm into the cavity so the cut meets the wall face head-on, never flush.
    z_groove = H - skirt_height + tip - g
    groove_h = bead_h + 2.0 * g
    groove = _slb_ring(box_outline, L, W, r, wall - bead - g, wall + 0.5, groove_h, z_groove, "snap_lid_box groove")
    box = safe_cut(box, groove, min_through=0.1, label="snap_lid_box groove")

    # ---- LID (own frame, print orientation; plate z=0..t, skirt up to t+skirt_height) ----
    plate = _slb_inset_prism(lid_outline, L, W, r, 0.0, t, 0.0)
    skirt = _slb_ring(lid_outline, L, W, r, wall + g, wall + g + skirt_wall, skirt_height + 1.0, t - 1.0, "snap_lid_box skirt")
    lid = safe_add(plate, skirt, min_overlap=0.9, label="snap_lid_box skirt")
    z_bead = t + skirt_height - tip - bead_h
    # The bead is a RIDGE, 45° on both flanks, peaking `bead` proud of the skirt at mid-height.
    # A square bead met the square rim edge flat-on-flat: pressing the lid down had nothing to
    # cam the skirt inward, so it did not go on. The tip-side flank is that cam; the plate-side
    # flank prints without support and lets the lid pry off again.
    half = bead_h / 2.0
    peak = _slb_inset_face(lid_outline, L, W, r, wall + g - bead)
    ridge = (Pos(0, 0, z_bead + half) * extrude(peak, amount=half, taper=45.0)
             + Pos(0, 0, z_bead + half) * extrude(peak, amount=half, dir=(0, 0, -1), taper=45.0))
    ridge = safe_cut(ridge, _slb_inset_prism(lid_outline, L, W, r, wall + g + 0.4, bead_h + 2.0, z_bead - 1.0),
                     min_through=0.5, label="snap_lid_box bead")
    lid = safe_add(lid, ridge, min_overlap=0.3, label="snap_lid_box bead")
    if label:
        box.label = f"{label}_box"
        lid.label = f"{label}_lid"
    skirt_reach = wall + g + skirt_wall
    spec = Spec("snap_lid_box", {
        "length": L, "width": W, "height": H, "wall": wall, "floor": floor, "gap": g, "bead": bead,
        "lid_thickness": t, "rim_z": H, "seat": Pos(0, 0, H + t) * Rot(X=180),
        "seated_plate_z": (H, H + t), "skirt_height": skirt_height, "skirt_wall": skirt_wall,
        "skirt_reach": skirt_reach, "skirt_tip_z": H - skirt_height, "under_skirt_z": H - skirt_height - g,
        "inner_clear": (L - 2.0 * skirt_reach, W - 2.0 * skirt_reach),
        "groove_z": (z_groove, z_groove + groove_h), "groove_depth": bead + g,
        "wall_behind_groove": wall - bead - g, "bead_h": bead_h, "engagement": bead - g,
        "bead_z_seated": (H - skirt_height + tip, H - skirt_height + tip + bead_h),
        "lid_skirt_z": (t, t + skirt_height), "lid_bead_z": (z_bead, z_bead + bead_h),
    })
    return box, lid, spec

import math

# Screw clearance holes, normal fit (mm) — the ISO 273 "medium" row, as tabulated (normal fit) at
# https://amesweb.info/Screws/Metric-Clearance-Hole-Chart.aspx (M5 5.5, M6 6.6).
_EB_CLEARANCE = {"M5": 5.5, "M6": 6.6}
# Screw lengths Misumi lists for mounting brackets on its rails (p2_557 / p2_617 tables).
_EB_LENGTHS = (6.0, 8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 22.0)


def _eb_teardrop(r, length, plane_axis):
    """A clearance hole of radius r, `length` long, centred on the origin, with a 45° roof pointing
    +X (print up). plane_axis "Z": the hole runs along Z; "Y": along Y."""
    from build123d import Cylinder, Plane, Polygon, Rot, extrude
    s = r / math.sqrt(2.0)
    roof = [(0.0, s), (s, s), (r * math.sqrt(2.0), 0.0), (s, -s), (0.0, -s)]
    if plane_axis == "Z":
        return Cylinder(r, length) + extrude(Polygon(roof, align=None), amount=length / 2.0, both=True)
    return Rot(X=90) * Cylinder(r, length) + extrude(Plane.XZ * Polygon(roof, align=None), amount=length / 2.0, both=True)


def extrusion_bracket(series="2020", *, kind="corner", leg=None, thickness=None, rib=None, gap=None, label=None):
    """PRINTED CORNER BRACKET joining two ``extrusion(series)`` rails at 90°, bolted
    through T-nuts in their slots. Built in the CORNER frame: rail A lies with a slot face on the
    plane z=0 (metal below, its slot running along Y, centred on x=0) and rail B stands with a slot
    face on the plane y=0 (metal at y<0, its slot running along Z, centred on x=0); the bracket
    sits in the inside corner, leg A on rail A (y 0..leg, z 0..thickness), leg B on rail B
    (y 0..thickness, z 0..leg), ``spec.width`` (= one slot cell) wide in X. Returns
    ``(bracket, nut_poses, spec)``:

      - ``bracket`` = the printed part: two legs, a triangular gusset on its -X side, a KEY under
        each leg that drops into the slot opening (``spec.key_w`` = opening - 2*gap at the face,
        45° sides, ``spec.key_depth`` deep — it stops above the T-nut's neck), and a screw
        clearance hole through each leg and key (``spec.screw_clearance``). The keys square the
        bracket to the rails and stop it turning on its screw. Print it ON ITS -X SIDE (the gusset
        on the bed): the holes have 45° teardrop roofs, the keys 45° sides, nothing needs support.
      - ``nut_poses`` = two Locations, leg A's then leg B's: ``pose * t_nut(series)[0]`` seats a
        T-nut under each hole (the t_nut slot frame mapped onto each rail's slot).
      - ``spec`` (print it): width, leg, thickness, rib, gap, key_w, key_depth, screw (M5 / M6),
        screw_clearance, screw_length (the Misumi bracket length that reaches through the nut and
        stops >= 1 mm short of the cavity floor), screw_axes ((point on the leg's top face,
        direction) per leg), plus the inputs. A bracket is printed: no ``part`` / purchased flag;
        the screws and T-nuts are the bought parts.

    ``gap`` (default PRINT_GAP / 2 = 0.2 a side) is a printed key in a metal slot. To place the
    corner elsewhere, move the bracket and the poses together (``loc * bracket``, ``loc * pose``).
    """
    from build123d import Box, Plane, Polygon, Pos, Rot, extrude
    ctx = _label_context(label)
    key = str(series)
    if key not in EXTRUSIONS:
        raise SelectionError(f"extrusion_bracket():{ctx} unknown series '{series}'; use one of {list(EXTRUSIONS)}.")
    if kind != "corner":
        raise SelectionError(f"extrusion_bracket():{ctx} unknown kind '{kind}'; only 'corner' is built.")
    prof = EXTRUSIONS[key]
    slot_key = prof["slot"]
    slot = EXTRUSION_SLOTS[slot_key]
    W = prof["pitch"]
    t = (5.0 if W <= 20.0 else 6.0) if thickness is None else float(thickness)
    L = W + t if leg is None else float(leg)
    rb = (3.0 if W <= 20.0 else 4.0) if rib is None else float(rib)
    g = PRINT_GAP / 2.0 if gap is None else float(gap)
    if t <= 0 or rb <= 0 or g < 0:
        raise SelectionError(f"extrusion_bracket():{ctx} thickness and rib must be > 0, gap >= 0.")
    sc = slot["screw"]
    clr = _EB_CLEARANCE[sc]
    head = 1.75 * float(sc[1:])                 # socket head Ø ~ 1.5 d: keep 0.25 d of room round it
    if L < t + head + 1.0:
        raise SelectionError(f"extrusion_bracket():{ctx} leg {L:g} leaves no room for an {sc} head beside a "
                             f"{t:g} mm leg: use leg >= {t + head + 1.0:.1f}.")
    if rb > W / 2.0 - head / 2.0:
        raise SelectionError(f"extrusion_bracket():{ctx} rib {rb:g} reaches the screw head: use rib <= "
                             f"{W / 2.0 - head / 2.0:.1f}.")
    neck = max(n["t"] - n["body"] for n in T_NUTS[slot_key].values())
    kd = round(slot["lip"] - neck - 0.2, 3)      # key stops 0.2 above the tallest T-nut neck
    kw = slot["open"] - 2.0 * g
    if kd <= 0.2 or kw - 2.0 * kd <= 0.4:
        raise SelectionError(f"extrusion_bracket():{ctx} gap {g:g} leaves no key in a {slot['open']:g} mm opening.")
    ys = t + (L - t) / 2.0                      # screw on the middle of each free leg

    leg_a = Pos(0, L / 2.0, t / 2.0) * Box(W, L, t)
    leg_b = Pos(0, t / 2.0, L / 2.0) * Box(W, t, L)
    tri = [(t - 0.5, t - 0.5), (L, t - 0.5), (t - 0.5, L)]
    gusset = Pos(-W / 2.0 + rb / 2.0, 0, 0) * extrude(Plane.YZ * Polygon(tri, align=None), amount=rb / 2.0, both=True)
    bracket = leg_a + leg_b + gusset
    prof_k = [(-kw / 2.0, 0.5), (kw / 2.0, 0.5), (kw / 2.0, 0.0), (kw / 2.0 - kd, -kd), (-kw / 2.0 + kd, -kd),
              (-kw / 2.0, 0.0)]
    k0, k1 = 0.5, L - 0.5
    half = (k1 - k0) / 2.0                      # both=True: symmetric about the sketch plane, winding-proof
    key_a = Pos(0, (k0 + k1) / 2.0, 0) * extrude(Plane.XZ * Polygon(prof_k, align=None), amount=half, both=True)
    key_b = Pos(0, 0, (k0 + k1) / 2.0) * extrude(Polygon(prof_k, align=None), amount=half, both=True)
    bracket = bracket + key_a + key_b
    hole_l = 2.0 * (t + kd + 2.0)
    bracket = bracket - Pos(0, ys, t / 2.0) * _eb_teardrop(clr / 2.0, hole_l, "Z")
    bracket = bracket - Pos(0, t / 2.0, ys) * _eb_teardrop(clr / 2.0, hole_l, "Y")

    fits = [s for s in _EB_LENGTHS if s <= t + slot["depth"] - 1.0 and s >= t + slot["lip"] + 1.0]
    if not fits:
        raise SelectionError(f"extrusion_bracket():{ctx} no stock {sc} length reaches the nut through a {t:g} mm leg "
                             f"and stops short of the cavity floor: use thickness <= "
                             f"{max(_EB_LENGTHS) - slot['lip'] - 1.0:g}.")
    screw_len = fits[-1]
    nut_poses = [Pos(0, ys, 0) * Rot(X=90), Pos(0, 0, ys)]
    if label:
        bracket.label = label
    spec = Spec("extrusion_bracket", {
        "series": key, "kind": kind, "width": W, "leg": L, "thickness": t, "rib": rb, "gap": g, "key_w": kw,
        "key_depth": kd, "screw": sc, "screw_clearance": clr, "screw_length": screw_len,
        "screw_axes": [((0.0, ys, t), (0.0, 0.0, -1.0)), ((0.0, t, ys), (0.0, -1.0, 0.0))],
        "screw_part": f"{sc}x{screw_len:g} socket head cap screw",
    })
    return bracket, nut_poses, spec
# ---- components/extrusions/extrusion.py ----


# T-slot cross-sections, mm, keyed by nominal slot width. u runs along the face, v into the
# profile from the face: an OPENING `open` wide through the LIP (v 0..lip), then the undercut
# cavity `inner` wide under the lip whose walls close in at 45° down to its floor at v=`depth`.
#   "6": Misumi HFS5 "Details of slot 6": opening 6, cavity 12, lip 2 + 4 below it = depth 6
#        (= (20 - core 8) / 2; the nut page gives "Depth h 6" for slot 6 / 20 square).
#        https://download.lulzbot.com/TAZ/1.0/hardware/mechanical/spec_sheets/p2239.pdf (Misumi p.2239-2240)
#        https://in.misumi-ec.com/pdf/fa/2014/p2_557.pdf (Misumi 5-series nuts: slot depth h = 6)
#   "8": Misumi HFS6-3030 drawing: opening 8, cavity 16.5, lip 2 + 7 below it = depth 9, core 12
#        (the nut page gives "Depth h 9" for slot 8 / 30 square).
#        https://in.misumi-ec.com/pdf/fa/2014/p2_571.pdf (Misumi 6-series 30 mm extrusions, p.2-571)
#        https://in.misumi-ec.com/pdf/fa/2014/p2_617.pdf (Misumi 6-series nuts: slot depth h = 9)
#   The cavity WALL ANGLE is not dimensioned on those drawings: 45° is this model's reading of the
#   diagonal webs; the vendor nuts' chamfered bodies (T_NUTS) clear it.
EXTRUSION_SLOTS = {
    "6": {"open": 6.0, "lip": 2.0, "inner": 12.0, "depth": 6.0, "screw": "M5"},
    "8": {"open": 8.0, "lip": 2.0, "inner": 16.5, "depth": 9.0, "screw": "M6"},
}
# Profiles: outer size (x, y) in mm, the slot family, the cell pitch (one slot per face per cell,
# centred on the cell), the centre bore per cell and the thread it is tapped with at the ends,
# outer corner radius. Exterior and slot geometry are the vendor's; the interior is simplified to
# solid metal around the slots and bores (it never mates with anything; mass reads high).
#   2020 / 2040 / 4040: Misumi HFS5-2020 / -2040 / -4040 drawings (20 square cells, Ø4.2 per cell,
#     4-R1 corners; end tap M5 depth 15) — p2239 above and https://stg0-my.misumi-ec.com/pdf/fa/2014/p2_757.pdf
#     (Misumi end-tapping table: HFS5 2020/2040/4040 "M5 Depth 15").
#   3030: Misumi HFS6-3030 drawing (Ø6.8 centre bore, 4-R2 corners; end tap "M8 Depth 24") — p2_571 / p2_757.
EXTRUSIONS = {
    "2020": {"size": (20.0, 20.0), "slot": "6", "pitch": 20.0, "bore": 4.2, "tap": "M5", "corner_r": 1.0},
    "2040": {"size": (20.0, 40.0), "slot": "6", "pitch": 20.0, "bore": 4.2, "tap": "M5", "corner_r": 1.0},
    "4040": {"size": (40.0, 40.0), "slot": "6", "pitch": 20.0, "bore": 4.2, "tap": "M5", "corner_r": 1.0},
    "3030": {"size": (30.0, 30.0), "slot": "8", "pitch": 30.0, "bore": 6.8, "tap": "M8", "corner_r": 2.0},
}


def _ext_series(series, caller, label):
    key = str(series)
    if key not in EXTRUSIONS:
        raise SelectionError(f"{caller}():{_label_context(label)} unknown series '{series}'; use one of {list(EXTRUSIONS)}.")
    return key, EXTRUSIONS[key], EXTRUSION_SLOTS[EXTRUSIONS[key]["slot"]]


def _ext_slot_faces(prof):
    """Every slot on the profile: (face, (x, y) of the slot's mouth centre, inward normal, tangent)."""
    W, H = prof["size"]
    p = prof["pitch"]
    xs = [-W / 2.0 + p / 2.0 + k * p for k in range(int(round(W / p)))]
    ys = [-H / 2.0 + p / 2.0 + k * p for k in range(int(round(H / p)))]
    out = []
    for x in xs:
        out.append(("+Y", (x, H / 2.0), (0.0, -1.0), (1.0, 0.0)))
        out.append(("-Y", (x, -H / 2.0), (0.0, 1.0), (1.0, 0.0)))
    for y in ys:
        out.append(("+X", (W / 2.0, y), (-1.0, 0.0), (0.0, 1.0)))
        out.append(("-X", (-W / 2.0, y), (1.0, 0.0), (0.0, 1.0)))
    return out, xs, ys


def extrusion(series="2020", length=100.0, *, label=None):
    """ALUMINIUM T-SLOT EXTRUSION, a BOUGHT part: the profile ``series`` ("2020", "2040",
    "4040" — Misumi HFS5 class, 6 mm slot, M5 hardware; "3030" — Misumi HFS6 class, 8 mm slot, M6
    hardware)
    cut to ``length``. Built along +Z from z=0 to z=``length``, the cross-section centred on the
    Z axis: faces at x = +-size[0]/2 and y = +-size[1]/2. Returns ``(rail, spec)``.

    One slot per face per CELL (``spec.pitch`` square: 20 for the slot-6 family, 30 for 3030),
    centred on the cell, with a centre bore in each cell (``spec.bore``, tapped ``spec.tap`` at the
    ends for an end screw). The slot (``spec.open`` / ``lip`` / ``inner`` / ``depth``, see
    EXTRUSION_SLOTS) is the vendor's geometry — printed keys, T-nuts and brackets mate with it;
    the interior web is simplified to solid metal.

    ``spec`` (print it): series, length, size, slot (nominal width), open (slot opening), lip
    (lip thickness = how deep a printed key may go before it reaches the cavity), inner (cavity
    width under the lip), depth (face to cavity floor), pitch, bore, tap, screw (the T-nut
    thread the slot takes: M5 / M6), corner_r, slots (every slot: (face, (x, y) mouth centre),
    face in "+X", "-X", "+Y", "-Y"), cells_x / cells_y (slot centre coordinates along the faces),
    and ``part`` — the BOM line ("2020 aluminium extrusion, 6 mm slot, L=200 mm"). Mark the body
    bought: ``Body("rail", geometry=rail, purchased=spec.part)``. To lay it along another axis,
    rotate it: ``Pos(...) * Rot(X=-90) * rail`` runs it along +Y with its -Y face on top.
    """
    from build123d import Cylinder, Polygon, Pos, RectangleRounded, extrude
    key, prof, slot = _ext_series(series, "extrusion", label)
    L = float(length)
    if L <= 0:
        raise SelectionError(f"extrusion():{_label_context(label)} length must be > 0.")
    W, H = prof["size"]
    rail = extrude(RectangleRounded(W, H, prof["corner_r"]), amount=L)
    o, lip, inner, depth = slot["open"], slot["lip"], slot["inner"], slot["depth"]
    floor_half = inner / 2.0 - (depth - lip)
    uv = [(-o / 2.0, -1.0), (o / 2.0, -1.0), (o / 2.0, lip), (inner / 2.0, lip), (floor_half, depth),
          (-floor_half, depth), (-inner / 2.0, lip), (-o / 2.0, lip)]
    faces, xs, ys = _ext_slot_faces(prof)
    for _face, (cx, cy), (nx, ny), (tx, ty) in faces:
        pts = [(cx + tx * u + nx * v, cy + ty * u + ny * v) for (u, v) in uv]
        # both=True: the (u, v) -> (x, y) map mirrors on two faces, which flips the polygon's winding
        rail = rail - Pos(0, 0, L / 2.0) * extrude(Polygon(pts, align=None), amount=L / 2.0 + 1.0, both=True)
    for x in xs:
        for y in ys:
            rail = rail - Pos(x, y, L / 2.0) * Cylinder(prof["bore"] / 2.0, L + 2.0)
    if label:
        rail.label = label
    spec = Spec("extrusion", {
        "series": key, "length": L, "size": (W, H), "slot": float(prof["slot"]), "open": o, "lip": lip,
        "inner": inner, "depth": depth, "pitch": prof["pitch"], "bore": prof["bore"], "tap": prof["tap"],
        "screw": slot["screw"], "corner_r": prof["corner_r"],
        "slots": [(f, c) for f, c, _n, _t in faces], "cells_x": xs, "cells_y": ys,
        "part": f"{key} aluminium extrusion, {prof['slot']} mm slot, L={L:g} mm",
    })
    return rail, spec


# Bought T-nuts by slot family (mm): body width w across the slot, length l along it, overall
# thickness t = body + the NECK that rises into the slot opening (neck = its width), and the
# threads offered. The body's lower corners are chamfered to clear the cavity walls.
#   "slide"  = pre-assembly insertion nut (slid in from the rail's end; wide, so little play):
#              Misumi HNTT5 (10 x 10, T 4.1 / body 3.3, neck 5.8, M3-M5) and HNTT6 (15 x 14,
#              T 6.3 / body 5.5, neck 7.8, M3-M6).
#   "drop-in" = post-assembly insertion nut (dropped into the slot after assembly):
#              Misumi HNTA5 (8.3 x 15, T 3.2 / body 2.5, neck 5.8) and HNTA6 (11.5 x 17, T 6.3 /
#              body 5.5, neck 7.8). Misumi offsets their thread from the nut's centre (L1); this
#              model centres it — place the nut by its thread, not by its ends.
#   https://in.misumi-ec.com/pdf/fa/2014/p2_557.pdf (5 series / slot 6 nuts, p.2-557/558)
#   https://in.misumi-ec.com/pdf/fa/2014/p2_617.pdf (6 series / slot 8 nuts, p.2-617/618)
T_NUTS = {
    "6": {
        "slide": {"w": 10.0, "l": 10.0, "t": 4.1, "body": 3.3, "neck": 5.8, "screws": ("M3", "M4", "M5"), "ref": "Misumi HNTT5"},
        "drop-in": {"w": 8.3, "l": 15.0, "t": 3.2, "body": 2.5, "neck": 5.8, "screws": ("M3", "M4", "M5"), "ref": "Misumi HNTA5"},
    },
    "8": {
        "slide": {"w": 15.0, "l": 14.0, "t": 6.3, "body": 5.5, "neck": 7.8, "screws": ("M3", "M4", "M5", "M6"), "ref": "Misumi HNTT6"},
        "drop-in": {"w": 11.5, "l": 17.0, "t": 6.3, "body": 5.5, "neck": 7.8, "screws": ("M3", "M4", "M5", "M6"), "ref": "Misumi HNTA6"},
    },
}


def t_nut(series="2020", *, kind="slide", screw=None, label=None):
    """T-NUT, a BOUGHT part, seated in a slot of an ``extrusion(series)``: ``kind``
    "slide" (pre-assembly, slid in from the rail's end) or "drop-in" (post-assembly, dropped in
    later), tapped ``screw`` (default the slot's: M5 for the 6 mm slot, M6 for the 8 mm slot).
    Returns ``(nut, spec)`` in the SLOT frame: the slot's FACE is the plane y=0 with the profile's
    metal at y<0, the slot runs along Z and is centred on x=0; the nut sits CLAMPED (its body
    pulled up against the underside of the lips, its neck up in the opening), its thread on the
    Y axis at z=0. Place it in a rail's slot with a Location that takes +Y to the face's outward
    normal and Z along the slot — ``extrusion_bracket`` hands you those as ``spec.nut_poses``;
    for an ``extrusion`` standing on Z, its +Y face slot at x is ``Pos(x, size[1]/2, z) * nut``
    and its +X face slot at y is ``Pos(size[0]/2, y, z) * Rot(Z=-90) * nut``.

    Sizes are the vendor's (T_NUTS: Misumi HNTT / HNTA classes); the thread is modelled as a
    plain bore at the nominal diameter, so a screw body of that diameter passes it clean.
    ``spec`` (print it): kind, screw, w (across the slot), l (along it), t, body, neck, top_v
    (depth below the face of the neck's top — a printed key in the opening must stop above it),
    bottom_v (the body's underside), ref (vendor class), and ``part`` — the BOM line
    ("M5 slide T-nut for 6 mm slot (2020, Misumi HNTT5 class)"). Mark the body bought:
    ``Body("nut", geometry=..., purchased=spec.part)``.
    """
    from build123d import Cylinder, Polygon, Pos, Rot, extrude
    ctx = _label_context(label)
    key = str(series)
    if key not in EXTRUSIONS:
        raise SelectionError(f"t_nut():{ctx} unknown series '{series}'; use one of {list(EXTRUSIONS)}.")
    slot_key = EXTRUSIONS[key]["slot"]
    slot = EXTRUSION_SLOTS[slot_key]
    kinds = T_NUTS[slot_key]
    if kind not in kinds:
        raise SelectionError(f"t_nut():{ctx} unknown kind '{kind}'; use one of {list(kinds)}.")
    n = kinds[kind]
    sc = slot["screw"] if screw is None else str(screw)
    if sc not in n["screws"]:
        raise SelectionError(f"t_nut():{ctx} a {kind} nut for the {slot_key} mm slot comes in {', '.join(n['screws'])}, "
                             f"not {sc}.")
    lip = slot["lip"]
    w, ln, t, body, neck = n["w"], n["l"], n["t"], n["body"], n["neck"]
    nh = t - body
    bh = max(w / 2.0 - body, 1.5)            # chamfered underside, inside the cavity's 45° walls
    uv = [(-neck / 2.0, lip - nh), (neck / 2.0, lip - nh), (neck / 2.0, lip), (w / 2.0, lip), (bh, lip + body),
          (-bh, lip + body), (-w / 2.0, lip), (-neck / 2.0, lip)]
    nut = extrude(Polygon([(u, -v) for u, v in uv], align=None), amount=ln / 2.0, both=True)   # winding-proof
    d = float(sc[1:])
    nut = nut - Pos(0, -lip, 0) * Rot(X=90) * Cylinder(d / 2.0, 2.0 * (t + 2.0))
    if label:
        nut.label = label
    spec = Spec("t_nut", {
        "series": key, "slot": float(slot_key), "kind": kind, "screw": sc, "w": w, "l": ln, "t": t, "body": body,
        "neck": neck, "top_v": round(lip - nh, 6), "bottom_v": round(lip + body, 6), "ref": n["ref"],
        "part": f"{sc} {kind} T-nut for {slot_key} mm slot ({key}, {n['ref']} class)",
    })
    return nut, spec


EU_SLOT = {"open": 6.2, "lip": 1.8, "inner": 11.0, "drop": 0.7, "depth": 6.1, "screw": "M5"}
# EU-standard profiles: outer size (x, y), one slot per face per 20 mm cell, a Ø4.2 centre bore per cell (tapped
# M5 at the ends), outer corner radius. The interior is simplified to solid metal around the slots and bores.
EU_EXTRUSIONS = {
    "2020": {"size": (20.0, 20.0), "pitch": 20.0, "bore": 4.2, "corner_r": 1.5},
    "2040": {"size": (20.0, 40.0), "pitch": 20.0, "bore": 4.2, "corner_r": 1.5},
    "4040": {"size": (40.0, 40.0), "pitch": 20.0, "bore": 4.2, "corner_r": 1.5},
}
# ISO 4035 is not needed: a regular ISO 4032 M3 nut (NUT_TRAP_ACROSS_FLATS / NUT_TRAP_HEIGHT) is the only hex
# nut whose width and height both fit under the lips of a 6 mm slot with plastic round it.
PRINTED_T_NUT_HOLDS = ("tap", "nut")


def _eu_slot_uv(slot, grow=0.0):
    """The EU slot's section as (u, v) points (v into the profile), grown by ``grow`` all round."""
    o, lip, inner, drop, depth = slot["open"], slot["lip"], slot["inner"], slot["drop"], slot["depth"]
    fh = inner / 2.0 - (depth - lip - drop)
    return [(-o / 2.0 - grow, -1.0), (o / 2.0 + grow, -1.0), (o / 2.0 + grow, lip - grow), (inner / 2.0 + grow, lip - grow),
            (inner / 2.0 + grow, lip + drop), (fh + grow, depth + grow), (-fh - grow, depth + grow),
            (-inner / 2.0 - grow, lip + drop), (-inner / 2.0 - grow, lip - grow), (-o / 2.0 - grow, lip - grow)]


def eu_extrusion(series="2020", length=100.0, *, label=None):
    """EU-STANDARD ALUMINIUM T-SLOT EXTRUSION, a BOUGHT part: "2020", "2040" or "4040" with the
    EU 6 mm slot (6.2 opening, 1.8 lip, 11 cavity, 6.1 deep — EU_SLOT) cut to ``length``. The rail
    ``printed_t_nut`` is sized for; ``extrusion()`` is the Misumi HFS5 series, whose slot differs (6.0
    opening, 2.0 lip, 12 cavity) — do not mix their accessories. Built along +Z from z=0 to z=``length``, the
    section centred on the Z axis: faces at x = +-size[0]/2 and y = +-size[1]/2. Returns ``(rail, spec)``.

    One slot per face per 20 mm cell, centred on the cell, a Ø4.2 bore in each cell (tapped M5 at the ends);
    the interior web is simplified to solid metal. ``spec`` (print it): series, length, size, open, lip, inner,
    drop, depth, pitch, bore, corner_r, screw ("M5"), slots (every slot: (face, (x, y) mouth centre)), cells_x /
    cells_y, and ``part`` — the BOM line ("2020 EU-standard aluminium extrusion, 6.2 mm slot, L=200 mm"). Place a
    nut in its +Y face slot at x with ``Pos(x, size[1]/2, z) * nut`` and in its +X face slot at y with
    ``Pos(size[0]/2, y, z) * Rot(Z=-90) * nut`` (the slot frame of ``t_nut`` / ``printed_t_nut``).
    """
    from build123d import Cylinder, Polygon, Pos, RectangleRounded, extrude
    ctx = _label_context(label)
    key = str(series)
    if key not in EU_EXTRUSIONS:
        raise SelectionError(f"eu_extrusion():{ctx} unknown series '{series}'; use one of {list(EU_EXTRUSIONS)}.")
    L = float(length)
    if L <= 0:
        raise SelectionError(f"eu_extrusion():{ctx} length must be > 0.")
    prof = EU_EXTRUSIONS[key]
    W, H = prof["size"]
    p = prof["pitch"]
    rail = extrude(RectangleRounded(W, H, prof["corner_r"]), amount=L)
    xs = [-W / 2.0 + p / 2.0 + k * p for k in range(int(round(W / p)))]
    ys = [-H / 2.0 + p / 2.0 + k * p for k in range(int(round(H / p)))]
    faces = []
    for x in xs:
        faces += [("+Y", (x, H / 2.0), (0.0, -1.0), (1.0, 0.0)), ("-Y", (x, -H / 2.0), (0.0, 1.0), (1.0, 0.0))]
    for y in ys:
        faces += [("+X", (W / 2.0, y), (-1.0, 0.0), (0.0, 1.0)), ("-X", (-W / 2.0, y), (1.0, 0.0), (0.0, 1.0))]
    uv = _eu_slot_uv(EU_SLOT)
    for _f, (cx, cy), (nx, ny), (tx, ty) in faces:
        pts = [(cx + tx * u + nx * v, cy + ty * u + ny * v) for (u, v) in uv]
        rail = rail - Pos(0, 0, L / 2.0) * extrude(Polygon(pts, align=None), amount=L / 2.0 + 1.0, both=True)
    for x in xs:
        for y in ys:
            rail = rail - Pos(x, y, L / 2.0) * Cylinder(prof["bore"] / 2.0, L + 2.0)
    if label:
        rail.label = label
    spec = Spec("eu_extrusion", {
        "series": key, "length": L, "size": (W, H), "open": EU_SLOT["open"], "lip": EU_SLOT["lip"],
        "inner": EU_SLOT["inner"], "drop": EU_SLOT["drop"], "depth": EU_SLOT["depth"], "pitch": p, "bore": prof["bore"],
        "corner_r": prof["corner_r"], "screw": EU_SLOT["screw"], "slots": [(f, c) for f, c, _n, _t in faces],
        "cells_x": xs, "cells_y": ys, "part": f"{key} EU-standard aluminium extrusion, 6.2 mm slot, L={L:g} mm",
    })
    return rail, spec


def printed_t_nut(series="2020", *, screw="M5", hold="tap", length=12.0, gap=0.2, label=None):
    """PRINTED T-SLOT NUT for a 2020 / 2040 / 4040 rail's 6 mm slot — sized to the EU
    standard (6.2 opening, 1.8 lip, 11 cavity, EU_SLOT; the rail is ``eu_extrusion``) and with
    clearance in a Misumi HFS5 slot too (``extrusion("2020")``: 6.0 / 2.0 / 12). Slides in from the
    rail's end. The bought steel nut is ``t_nut``: take it where the joint carries real load. Returns
    ``(nut, spec)`` in the SLOT frame ``t_nut`` uses: the slot's face is the plane y=0 with the metal at
    y<0, the slot runs along Z centred on x=0; the nut sits CLAMPED — its body pulled up against the
    underside of an EU slot's lips, its neck up in the opening, stopping short of the face so the part
    you bolt on bears on the rail, not on the nut — with its screw axis on the Y axis at z=0.

    Section: a NECK the slot's narrower opening (6.0) less ``gap`` a side, 1.5 mm tall; a BODY the EU cavity
    (11) less ``gap`` a side, straight for 0.5 mm then closing in at 45° along the cavity's walls, 3.1 mm
    thick; ``length`` mm along the slot. ``hold``:
      - "tap" (default): a pilot hole the screw forms its own thread in (SCREW_HOLE_SELF_TAP: M3 2.6,
        M4 3.5, M5 4.4) straight through neck and body — any of ``screw`` M3 / M4 / M5;
      - "nut": a captive ISO 4032 HEX NUT pocket opening on the bottom (across-flats + 0.25 a flat, nut
        height + 0.2 deep, flats across the slot) under a clearance hole through the neck — M3 only: an M4
        or M5 nut is too wide and too tall to sit under a 6 mm slot's lips with plastic round it (that is
        why the bought ones are one piece of steel); it is refused with what fits.
    Drop the nut into its pocket before sliding the T-nut into the rail; the screw pulls it up against the
    plastic over it.

    ``spec`` (print it): series, screw, hold, length, gap, neck_w, neck_h, body_w, body_t, top_v / bottom_v
    (depth below the face of the neck's top and the body's underside, clamped in an EU slot; *_misumi in a
    Misumi one: 0.2 deeper), hole_d (the pilot or clearance hole), nut_af / nut_h (hold="nut"), max_screw
    (how far a screw may reach below the rail's face before it meets the core: 5.8), fits, and
    ``nut_part`` — the captive nut's BOM line for hold="nut" ("M3 hex nut ISO 4032"), else None. The
    printed nut itself is not bought: put it in a Body without ``purchased``. Print it lying on its neck
    side up (body flat on the bed): no overhang but the 45° flanks.
    """
    import math
    from build123d import Box, Cylinder, Polygon, Pos, RegularPolygon, Rot, extrude
    ctx = _label_context(label)
    key = str(series)
    if key not in EU_EXTRUSIONS:
        raise SelectionError(f"printed_t_nut():{ctx} unknown series '{series}'; it fits the 6 mm slot of "
                             f"{', '.join(EU_EXTRUSIONS)} (EU standard, or Misumi HFS5).")
    if hold not in PRINTED_T_NUT_HOLDS:
        raise SelectionError(f"printed_t_nut():{ctx} unknown hold '{hold}'; use one of {list(PRINTED_T_NUT_HOLDS)}.")
    if screw not in ("M3", "M4", "M5"):
        raise SelectionError(f"printed_t_nut():{ctx} a 6 mm slot takes M3, M4 or M5 screws, not {screw!r}.")
    if hold == "nut" and screw != "M3":
        raise SelectionError(
            f"printed_t_nut():{ctx} an {screw} hex nut ({NUT_TRAP_ACROSS_FLATS[screw]:g} across flats, "
            f"{NUT_TRAP_HEIGHT[screw]:g} tall) does not fit under the lips of a 6 mm slot with plastic round it: use "
            f"hold=\"tap\" (a self-tapping {screw} pilot hole), an M3 nut, or the bought t_nut().")
    L, g = float(length), float(gap)
    if L < 6.0:
        raise SelectionError(f"printed_t_nut():{ctx} length {L:g} is too short to stay square in the slot (need >= 6).")
    if not 0.0 <= g <= 0.5:
        raise SelectionError(f"printed_t_nut():{ctx} gap {g:g} must be 0..0.5 mm a side.")
    misumi = EXTRUSION_SLOTS["6"]
    lip = EU_SLOT["lip"]
    nw = min(EU_SLOT["open"], misumi["open"]) - 2.0 * g
    nh = lip - 0.3                                     # the neck stops 0.3 under the EU face
    bw = EU_SLOT["inner"] - 2.0 * g
    straight, bt = 0.5, 3.1
    bh = bw / 2.0 - (bt - straight)                    # half-width of the 45° body's underside
    uv = [(-nw / 2.0, lip - nh), (nw / 2.0, lip - nh), (nw / 2.0, lip), (bw / 2.0, lip), (bw / 2.0, lip + straight),
          (bh, lip + bt), (-bh, lip + bt), (-bw / 2.0, lip + straight), (-bw / 2.0, lip), (-nw / 2.0, lip)]
    nut = extrude(Polygon([(u, -v) for u, v in uv], align=None), amount=L / 2.0, both=True)
    axis = Rot(X=90)                                   # Cylinder's Z onto the screw axis (Y)
    if hold == "tap":
        hole_d = SCREW_HOLE_SELF_TAP[screw]
        nut = nut - Pos(0, -lip, 0) * axis * Cylinder(hole_d / 2.0, 2.0 * (lip + bt + 2.0))
        af = nh_ = None
        nut_part = None
    else:
        hole_d = SCREW_HOLE_CLEARANCE[screw]
        af, nh_ = NUT_TRAP_ACROSS_FLATS[screw], NUT_TRAP_HEIGHT[screw]
        s = af + 2.0 * 0.25
        depth = nh_ + 0.2
        circ = s / math.sqrt(3.0)
        if L < 2.0 * circ + 1.2 - 1e-9:
            raise SelectionError(f"printed_t_nut():{ctx} a {L:g} mm nut leaves under 0.6 mm round the {screw} nut's "
                                 f"corners: use length >= {2.0 * circ + 1.2:.1f}.")
        # Hex prism along the screw axis, flats facing ±X (across the slot), from the body's underside up.
        pocket = extrude(RegularPolygon(circ, 6, rotation=30.0), amount=depth + 1.0)
        pocket = Pos(0, -(lip + bt) - 1.0, 0) * Rot(X=-90) * pocket
        nut = nut - pocket
        nut = nut - Pos(0, -lip, 0) * axis * Cylinder(hole_d / 2.0, 2.0 * (lip + bt + 2.0))
        nut_part = f"{screw} hex nut ISO 4032"
    if label:
        nut.label = label
    spec = Spec("printed_t_nut", {
        "series": key, "screw": screw, "hold": hold, "length": L, "gap": g, "neck_w": nw, "neck_h": nh, "body_w": bw,
        "body_t": bt, "top_v": round(lip - nh, 6), "bottom_v": round(lip + bt, 6),
        "top_v_misumi": round(misumi["lip"] - nh, 6), "bottom_v_misumi": round(misumi["lip"] + bt, 6),
        "hole_d": hole_d, "nut_af": af, "nut_h": nh_, "max_screw": round(EU_SLOT["depth"] - 0.3, 6),
        "fits": "EU 6 mm slot (6.2 / 1.8 / 11) and Misumi HFS5 6 mm slot (6.0 / 2.0 / 12)", "nut_part": nut_part,
    })
    return nut, spec


from build123d import Cone, Cylinder, Pos


# Brass heat-set (thermal) insert tables, mm, by metric screw size — ONE family throughout: CNC
# Kitchen's knurled brass inserts, from their own store's "Dimensions & Design Guidelines — METRIC SIZE
# INSERTS" table (table image of 2026-04-10, read 2026-10-20):
#   https://cnckitchen.store/products/heat-set-insert-m3-x-5-7-100-pieces
# Older copies of that table, still on resellers (3djake), give the M4 / M5 / M6 holes as 5.6 / 6.4 / 8.0;
# CNC Kitchen's current values are 5.7 / 6.5 / 8.1 (ruthex and McMaster stay at 5.6 / 6.4 / 8.0 — the
# site's clearance-hole calculator lists each maker). ruthex sells the same bodies for M3 / M4 / M5 but
# other lengths for M2 (4.0) and M2.5 (5.7): pass ``length=4.0`` etc. for those. The current table also
# lists M1.6, an M6 short (6.8), M8 and M10, not carried here yet. The install hole is STRAIGHT, no
# taper: the insert's own knurl displaces the plastic when it melts in, and a tapered hole only holds at
# the mouth.
# screw -> variant -> (length L, knurl OD D1, centre point Ø D2, hole Ø D3, vendor min wall W).
# "short" exists for M3 / M4 / M5 only; "voron" is the M3 x 5 x 4 Voron insert (wider, shorter).
# There is no long metric insert in the range — pass a number for a custom length (standard Ø).
HEAT_SET_INSERTS = {
    "M2": {"standard": (3.0, 3.6, 3.1, 3.2, 1.3)},
    "M2.5": {"standard": (4.0, 4.6, 3.9, 4.0, 1.6)},
    "M3": {"standard": (5.7, 4.6, 3.9, 4.0, 1.6), "short": (3.0, 4.6, 3.9, 4.0, 1.6),
           "voron": (4.0, 5.0, 4.25, 4.4, 1.3)},
    "M4": {"standard": (8.1, 6.3, 5.5, 5.7, 2.1), "short": (4.0, 6.3, 5.5, 5.7, 2.1)},
    "M5": {"standard": (9.5, 7.1, 6.3, 6.5, 2.6), "short": (5.8, 7.1, 6.3, 6.5, 2.6)},
    "M6": {"standard": (12.7, 8.7, 7.9, 8.1, 3.3)},
}
# The standard-length view, by screw (read by standoffs() and by models written against it).
HEAT_SET_HOLE = {k: v["standard"][3] for k, v in HEAT_SET_INSERTS.items()}
HEAT_SET_INSERT_OD = {k: v["standard"][1] for k, v in HEAT_SET_INSERTS.items()}
HEAT_SET_INSERT_LENGTH = {k: v["standard"][0] for k, v in HEAT_SET_INSERTS.items()}
# Smallest boss that still has a solid ring of plastic around the INSERT (not the hole): the insert's
# knurl OD + 1.2 mm a side (three perimeters — melting the insert in pushes plastic outward), rounded
# up to 0.5 (M5 / M6 a little more). A design rule of ours, not a vendor number: the vendor's W column
# (spec.min_wall) does not say what it is measured from, so it is reported, not enforced.
HEAT_SET_BOSS_MIN_OD = {"M2": 6.0, "M2.5": 7.0, "M3": 7.0, "M4": 9.0, "M5": 10.0, "M6": 12.0}
# ISO 273 "medium" clearance hole for the screw that passes through the MATING part into the insert.
# Read from IS 1821:1987, the Indian Standard identical to ISO 273 (ISO 273:1979, confirmed 2024);
# the German Wikipedia table "Durchgangsbohrung" agrees on every row. (Some online charts — optimas.com
# among them — give M12 / M16 as 13 / 14 / 15 and 17 / 18 / 19: not ISO 273.)
HEAT_SET_SCREW_CLEARANCE = {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5, "M6": 6.6}
# The insert's internal thread: ISO 965 basic minor diameter D1 (coarse pitch), the bore of the body
# (https://cdefasteners.com/sites/default/files/product-specs/metintthread.pdf, 6H min minor Ø).
HEAT_SET_THREAD_MINOR = {"M2": 1.567, "M2.5": 2.013, "M3": 2.459, "M4": 3.242, "M5": 4.134, "M6": 4.917}


def _heat_set_size(screw, length, fn, label):
    """(variant name, L, knurl OD, tip Ø, hole Ø, boss min OD, vendor min wall) for a screw and a length."""
    import math
    if screw not in HEAT_SET_INSERTS:
        raise SelectionError(f"{fn}():{_label_context(label)} unknown screw '{screw}'; use one of {list(HEAT_SET_INSERTS)}.")
    sizes = HEAT_SET_INSERTS[screw]
    if isinstance(length, str):
        if length not in sizes:
            raise SelectionError(
                f"{fn}():{_label_context(label)} no {length!r} {screw} insert; {screw} comes as {list(sizes)} — "
                "or pass a number for a custom length (mm).")
        L, od, tip, hole, wall = sizes[length]
        name = length
    else:
        L = float(length)
        if L <= 0:
            raise SelectionError(f"{fn}():{_label_context(label)} length must be > 0 mm (got {length!r}).")
        _, od, tip, hole, wall = sizes["standard"]
        name = "custom"
    boss = HEAT_SET_BOSS_MIN_OD[screw] if od == HEAT_SET_INSERT_OD[screw] else math.ceil(round((od + 2.4) * 2.0, 6)) / 2.0
    return name, L, od, tip, hole, boss, wall


def heat_set_hole(screw="M3", *, length="standard", depth=None, lead_in=0.5, through=1.0, installed=False,
                  label=None):
    """Install-hole CUTTER for a brass heat-set insert, sunk DOWN from a surface at z=0.

    Returns one solid to ``safe_cut`` from the part: a straight bore Ø the insert's install hole
    (``HEAT_SET_INSERTS``; standard: M2 3.2, M2.5 4.0, M3 4.0, M4 5.7, M5 6.5, M6 8.1) from z=0
    down to z=-``depth`` (default = the insert's length + 1 mm so the insert sits flush with
    nothing pushing back), plus a 45° lead-in cone ``lead_in`` mm wide at the mouth (0 disables)
    and a short stub ``through`` mm ABOVE the surface so the cut never leaves a skin. The hole is
    blind: the wall under it keeps the melted plastic in.

        wall = safe_cut(wall, heat_set_hole("M3").moved(Pos(x, y, WALL_TOP)), label="M3 insert")

    ``length`` = "standard" (default), "short" (M3 3.0, M4 4.0, M5 5.8), "voron" (M3 x 5 x 4: hole
    4.4) or a number (custom length, standard Ø) — the same key you give ``heat_set_insert``.
    ``installed=True`` models the part AFTER the insert went in: the knurled length of the bore is
    widened to the insert's knurl OD (the plastic it displaced), so a ``heat_set_insert`` body posed
    in the hole shows no body-interference. That is for an assembly view only — PRINT the default:
    an installed-size hole leaves the insert nothing to melt into, and it falls out.

    The surface the insert goes into is z=0 of the cutter — ``moved(Pos(..., top_z))`` it there;
    do NOT ``stand_on`` it (the cutter extends below z=0 by design). Keep ≥ 1 mm of plastic under
    the hole and the boss/wall OD ≥ ``HEAT_SET_BOSS_MIN_OD[screw]``; print the hole axis vertical
    for a round, accurately sized bore (horizontal holes print undersize at the top).
    """
    _, L, od, _tip, hole_d, _, _ = _heat_set_size(screw, length, "heat_set_hole", label)
    depth = L + 1.0 if depth is None else float(depth)
    if depth <= 0:
        raise SelectionError(f"heat_set_hole():{_label_context(label)} depth must be > 0 (got {depth}).")
    lead_in = 0.0 if lead_in is None else max(0.0, float(lead_in))
    through = max(0.0, float(through))
    r = hole_d / 2.0
    cutter = Pos(0, 0, -depth / 2.0) * Cylinder(r, depth)
    if lead_in > 0:
        # Cone from r at z=-lead_in up to r+lead_in at the mouth (45°), joined to a stub above.
        cutter = cutter + (Pos(0, 0, -lead_in / 2.0) * Cone(r, r + lead_in, lead_in))
    if through > 0:
        cutter = cutter + (Pos(0, 0, through / 2.0) * Cylinder(r + lead_in, through))
    if installed:
        knurl = min(L - _heat_set_pilot(L), depth)
        cutter = cutter + (Pos(0, 0, -knurl / 2.0) * Cylinder(od / 2.0, knurl))
    return cutter


def heat_set_boss(screw="M3", *, length="standard", height=None, boss_d=None, hole_depth=None, lead_in=0.5,
                  installed=False, label=None):
    """Standing BOSS for a brass heat-set insert + the mating part's screw CLEARANCE cutter.

    Returns ``(boss, clearance)``, both along local +Z with their base at z=0:
      - ``boss`` = a cylinder Ø ``boss_d`` (default: the insert's knurl OD + 1.2 mm a side,
        ``HEAT_SET_BOSS_MIN_OD[screw]`` for the standard bodies: M3 7.0, M4 9.0, M5 10.0 …) and
        ``height`` tall, bored from its TOP with ``heat_set_hole(screw, length=length)`` (straight,
        ``hole_depth`` deep = insert length + 1 mm by default, 45° ``lead_in`` at the mouth).
        Default ``height`` = hole depth + 2 mm of floor. ``safe_union`` it onto part A
        (``stand_on(boss, floor_top)``), or merge it into a wall.
      - ``clearance`` = a plain cutter Ø ``HEAT_SET_SCREW_CLEARANCE[screw]`` (ISO 273 medium: M3 3.4,
        M4 4.5 …), ``height`` long, base at z=0. ``stand_on`` it just below part B's underside and
        ``safe_cut`` so the screw drops through B into the insert sitting in A.

        boss, clr = heat_set_boss("M3", height=8)
        base = safe_union(base, stand_on(boss, BASE_T).moved(Pos(x, y, 0)), label="M3 boss")
        lid  = safe_cut(lid, stand_on(clr, LID_Z - 1.0).moved(Pos(x, y, 0)), label="M3 clearance")

    ``length`` = "standard", "short", "voron" or a number, as for ``heat_set_hole``; a short insert
    makes a shorter default boss. ``installed=True``: the boss as it is after the insert went in
    (see ``heat_set_hole``) — for showing a ``heat_set_insert`` body in it, never for printing.
    When the boss stands on a floor the insert hole must stay blind: ``hole_depth`` < ``height``.
    Print the boss axis vertical (the hole comes out round and the insert seats square); for
    anything taller than ~3× its diameter, add a fillet or gussets at the root — a lone boss is
    the first thing to snap off an FDM part.
    """
    _, L, od, _tip, hole_d, boss_min, _ = _heat_set_size(screw, length, "heat_set_boss", label)
    hd = L + 1.0 if hole_depth is None else float(hole_depth)
    h = hd + 2.0 if height is None else float(height)
    bd = boss_min if boss_d is None else float(boss_d)
    if hd <= 0 or h <= 0:
        raise SelectionError(f"heat_set_boss():{_label_context(label)} height and hole_depth must be > 0.")
    if hd >= h:
        raise SelectionError(
            f"heat_set_boss():{_label_context(label)} hole_depth {hd} must be < height {h} — a boss keeps a floor under "
            f"the insert; for a through hole in a wall use heat_set_hole() instead."
        )
    if bd < hole_d + 1.0:
        raise SelectionError(
            f"heat_set_boss():{_label_context(label)} boss_d {bd} leaves < 0.5 mm of wall around a Ø{hole_d} install hole; "
            f"use ≥ {boss_min} for {screw}."
        )
    if bd < od + 2.4 - 1e-9:
        _note("heat-set-thin-boss", f"heat_set_boss{_label_context(label)}: boss_d {bd:g} leaves "
              f"{(bd - od) / 2.0:.2f} mm outside the {screw} insert's knurl (want >= 1.2): "
              f"it bulges or splits as the insert melts in — use >= {boss_min}.", label)
    boss = Pos(0, 0, h / 2.0) * Cylinder(bd / 2.0, h)
    hole = heat_set_hole(screw, length=length, depth=hd, lead_in=lead_in, through=1.0, installed=installed, label=label)
    boss = boss - hole.moved(Pos(0, 0, h))
    clearance = Pos(0, 0, h / 2.0) * Cylinder(HEAT_SET_SCREW_CLEARANCE[screw] / 2.0, h)
    return boss, clearance


def _heat_set_pilot(L):
    """Length of the plain pilot tip under the knurl (the insert's centring point)."""
    return round(min(2.0, max(0.5, 0.18 * L)), 2)


def heat_set_insert(screw="M3", *, length="standard", label=None):
    """The bought BRASS HEAT-SET INSERT itself, as a body — to show it in an assembly, check what
    reaches it, and list it on the BOM. Returns ``(insert, spec)``.

    Frame = ``heat_set_hole``'s: axis Z, the insert's top face flush at z=0, its body going DOWN
    to z=-L, so ``Pos(x, y, z_top) * heat_set_hole(...)`` and ``Pos(x, y, z_top) * insert`` land
    together. Exact where it matters, simplified elsewhere: the knurl is its envelope (a plain
    Ø ``spec.od`` cylinder with one groove between two bands, 0.2 mm top chamfer), a plain pilot
    tip Ø ``spec.tip_d`` for the last ``spec.pilot`` mm, and the thread as its minor-diameter bore
    Ø ``spec.thread_d`` right through. ``length`` = "standard", "short" (M3 / M4 / M5), "voron"
    (M3 x 5 x 4) or a number — the key the hole and boss take, from ``HEAT_SET_INSERTS``.

    The knurl is WIDER than the install hole (that is how it holds), so the insert in a plain
    printed hole is body-interference by design: cut the shown part with
    ``heat_set_hole(..., installed=True)`` / ``heat_set_boss(..., installed=True)`` — the part
    after installation — and print the default hole.

    ``spec``: screw, length (the variant name, or "custom"), L, od, tip_d, hole_d, thread_d, pilot,
    hole_depth (L + 1, the default hole), boss_min_od, min_wall (the vendor's W column), and ``part`` — the BOM line ("M3×5.7 brass
    heat-set insert, OD 4.6, hole Ø4.0"). Mark the body bought with
    ``Body("insert", geometry=insert, purchased=spec.part)``.
    """
    from build123d import Axis, Plane, Polygon, revolve
    name, L, od, tip, hole_d, boss_min, wall = _heat_set_size(screw, length, "heat_set_insert", label)
    R, rt = od / 2.0, tip / 2.0
    rb = HEAT_SET_THREAD_MINOR[screw] / 2.0
    pilot = min(_heat_set_pilot(L), 0.5 * L)
    k = L - pilot                                   # knurled length
    ch = min(0.2, (R - rb) / 2.0)
    pts = [(rb, 0.0), (R - ch, 0.0), (R, -ch)]
    if k >= 2.5:
        # one groove between the two knurl bands (the reverse-knurl gap real inserts have)
        gw, gd = round(0.12 * k, 3), 0.6 * (R - rt)
        g0 = k / 2.0 - gw / 2.0
        pts += [(R, -g0), (R - gd, -g0), (R - gd, -g0 - gw), (R, -g0 - gw)]
    pts += [(R, -k), (rt, -k), (rt, -L), (rb, -L)]
    insert = revolve(Plane.XZ * Polygon(pts, align=None), axis=Axis.Z)
    if label:
        insert.label = f"{label}_insert"
    variant = {"voron": " Voron", "custom": " custom-length"}.get(name, "")
    mm = lambda v: f"{v:.1f}" if abs(v * 10.0 - round(v * 10.0)) < 1e-9 else f"{v:g}"   # 4 -> "4.0", 4.25 kept
    part = f"{screw}×{mm(L)}{variant} brass heat-set insert, OD {mm(od)}, hole Ø{mm(hole_d)}"
    spec = Spec("heat_set_insert", {
        "screw": screw, "length": name, "L": L, "od": od, "tip_d": tip, "hole_d": hole_d,
        "thread_d": 2.0 * rb, "pilot": pilot, "hole_depth": L + 1.0, "boss_min_od": boss_min,
        "min_wall": wall, "part": part,
    })
    return insert, spec


import math


def ribbed_heat_set_boss(screw="M3", *, length="standard", height=None, wall=None, hole_depth=None, guide=None,
                         ribs=4, rib_t=None, rib_h=None, rib_reach=None, rib_angle=0.0, root_fillet=1.0,
                         top_chamfer=0.4, installed=False, label=None):
    """RIBBED heat-set insert boss + the mating part's screw CLEARANCE cutter: the
    free-standing boss of a printed enclosure, made to survive the insert going in and the screw pulling on
    it. Same insert, hole and clearance numbers as ``heat_set_boss`` (``HEAT_SET_INSERTS``, CNC Kitchen's
    table: M2 / M2.5 / M3 / M4 / M5 / M6, "standard" / "short" / "voron" or a number for ``length``); what
    this one adds is what a plain cylinder lacks:

      - a crack-safe WALL: ``wall`` mm of plastic outside the insert's KNURL (not the hole), default the
        vendor's minimum wall for that insert or 1.6 mm (four 0.4 mm perimeters), whichever is more —
        M2 1.6, M2.5 1.6, M3 1.6, M4 2.1, M5 2.6, M6 3.3. The melting insert pushes plastic outward;
        under 1.2 mm (three perimeters) the boss bulges or splits along a seam, which is reported as a
        ``heat-set-thin-boss`` warning; under 0.5 mm round the hole it is refused;
      - a GUIDE chamfer at the mouth: 45°, ``guide`` mm wide (default: out to the knurl + 0.2 mm), so the
        insert starts square and centred instead of riding in on one side;
      - RIBS at the root: ``ribs`` triangular gussets (0 for none; 3, 4, 6 … spaced evenly from
        ``rib_angle`` degrees off +X), ``rib_t`` thick (default = the wall), ``rib_h`` tall where they meet
        the boss (default 60% of the height, kept 1 mm under the top) and reaching ``rib_reach`` mm past
        the boss along the floor (default half the boss diameter). A gusset narrows as it rises, so it
        prints standing with nothing hanging;
      - a concave ``root_fillet`` (default 1 mm; 0 for none) flaring the boss into the floor between the
        ribs, and a ``top_chamfer`` on the outer top edge (default 0.4 mm).

    Returns ``(boss, clearance, spec)``, both along local +Z with their base on z=0:
      - ``boss`` = the boss with its ribs and fillet, ``height`` tall (default: hole depth + 2 mm of
        floor), bored from the top with a STRAIGHT blind hole Ø ``spec.hole_d``, ``hole_depth`` deep
        (default the insert length + 1 mm, room for the plastic the insert displaces). ``safe_union`` it
        onto the floor of part A with ``stand_on(boss, floor_top)``; the ribs end on that floor.
      - ``clearance`` = a plain cutter Ø ``HEAT_SET_SCREW_CLEARANCE[screw]`` (ISO 273 medium: M3 3.4,
        M4 4.5 …) and ``height`` long, base at z=0: ``stand_on`` it just under part B's underside and
        ``safe_cut``, so the screw drops through B into the insert in A.
      - ``spec`` (print it): screw, length (the insert variant), L, insert_od, hole_d, hole_depth, height,
        od (boss diameter), wall (outside the knurl), wall_hole (outside the hole), vendor_wall, guide,
        ribs, rib_t, rib_h, rib_reach, rib_angle, footprint_r (how far the ribs reach from the axis — the
        floor area the boss needs), root_fillet, top_chamfer, insert_z0 (where an installed insert's
        bottom sits: height - L), clearance_d.
    ``installed=True`` is the boss AFTER the insert went in (the knurled length of the bore widened to the
    knurl), for showing a ``heat_set_insert`` body in it without a clash — never for printing: print the
    default, whose hole is narrower than the knurl so the insert melts in and grips.

        boss, clr, b = ribbed_heat_set_boss("M3", height=12)
        base = safe_union(base, stand_on(boss, FLOOR_T).moved(Pos(x, y, 0)), label="M3 boss")
        lid = safe_cut(lid, stand_on(clr, LID_Z - 1.0).moved(Pos(x, y, 0)), label="M3 clearance")

    Print the boss axis vertical (round hole, square insert); keep ``b.footprint_r`` of floor round it and
    other bosses at least 2 * footprint_r apart. Taller than ~3x its diameter and alone, a boss is the first
    thing to snap off an FDM part: that is what the ribs are for.
    """
    from build123d import Box, Cone, Cylinder, Plane, Polygon, Pos, Rot, Torus, extrude
    ctx = _label_context(label)
    name, L, od, _tip, hole_d, boss_min, vendor_wall = _heat_set_size(screw, length, "ribbed_heat_set_boss", label)
    w = max(vendor_wall, 1.6) if wall is None else float(wall)
    hd = L + 1.0 if hole_depth is None else float(hole_depth)
    h = hd + 2.0 if height is None else float(height)
    if w <= 0 or hd <= 0 or h <= 0:
        raise SelectionError(f"ribbed_heat_set_boss():{ctx} wall, hole_depth and height must be > 0.")
    if hd >= h - 0.8 + 1e-9:
        raise SelectionError(
            f"ribbed_heat_set_boss():{ctx} a {hd:g} mm hole in a {h:g} mm boss leaves {h - hd:.2f} mm of floor "
            f"under the insert (need >= 0.8): make the boss at least {hd + 2.0:g} mm tall (hole + 2 mm), or use "
            f"length=\"short\" where {screw} has one.")
    od_boss = math.ceil(round((od + 2.0 * w) * 10.0, 6)) / 10.0
    R = od_boss / 2.0
    wall_hole = R - hole_d / 2.0
    if wall_hole < 0.5:
        raise SelectionError(
            f"ribbed_heat_set_boss():{ctx} wall {w:g} leaves {wall_hole:.2f} mm round the Ø{hole_d:g} hole "
            f"(need >= 0.5); use wall >= {max(vendor_wall, 1.6):g} for {screw}.")
    if w < 1.2 - 1e-9:
        _note("heat-set-thin-boss", f"ribbed_heat_set_boss{ctx}: wall {w:g} leaves under 1.2 mm (three perimeters) "
              f"outside the {screw} insert's knurl: it bulges or splits as the insert melts in — use wall >= "
              f"{max(vendor_wall, 1.6):g}.", label)
    g = round(max(0.3, (od - hole_d) / 2.0 + 0.2), 3) if guide is None else max(0.0, float(guide))
    if g > wall_hole - 0.4:
        raise SelectionError(f"ribbed_heat_set_boss():{ctx} guide {g:g} cuts the mouth to under 0.4 mm of wall; "
                             f"keep guide <= {wall_hole - 0.4:.2f}.")
    tc = max(0.0, min(float(top_chamfer), wall_hole - g - 0.4, 0.25 * h))
    rf = max(0.0, float(root_fillet))
    n = int(ribs)
    if n < 0 or n == 1 or n == 2:
        raise SelectionError(f"ribbed_heat_set_boss():{ctx} ribs must be 0 or >= 3 (got {ribs!r}): one or two ribs "
                             "stiffen the boss in one direction only.")
    rt = w if rib_t is None else float(rib_t)
    rh = min(0.6 * h, h - 1.0) if rib_h is None else float(rib_h)
    rr = R if rib_reach is None else float(rib_reach)
    if n:
        if rt <= 0 or rh <= 0 or rr <= 0:
            raise SelectionError(f"ribbed_heat_set_boss():{ctx} rib_t, rib_h and rib_reach must be > 0.")
        if rh > h - tc - 0.5 + 1e-9:
            raise SelectionError(f"ribbed_heat_set_boss():{ctx} rib_h {rh:g} reaches the top chamfer of a {h:g} mm "
                                 f"boss; keep rib_h <= {h - tc - 0.5:.2f}.")
        if rt > R:
            raise SelectionError(f"ribbed_heat_set_boss():{ctx} rib_t {rt:g} is wider than the boss radius {R:g}.")
    if rf > 0:
        rf = min(rf, 0.5 * rh if n else 0.3 * h, 0.5 * R)

    boss = Pos(0, 0, h / 2.0) * Cylinder(R, h)
    if tc > 0:
        # Outer top edge: keep the cylinder up to h - tc, then a 45° frustum to the top face.
        boss = (Pos(0, 0, (h - tc) / 2.0) * Cylinder(R, h - tc)) + (Pos(0, 0, h - tc / 2.0) * Cone(R, R - tc, tc))
    if rf > 0:
        # Concave fillet ring: a disc out to R + rf, rf tall, minus the torus whose tube leaves the arc.
        ring = (Pos(0, 0, rf / 2.0) * Cylinder(R + rf, rf)) - (Pos(0, 0, rf) * Torus(R + rf, rf))
        boss = boss + ring
    if n:
        embed = min(0.5 * w, 0.8)
        r0 = R - embed
        tri = Plane.XZ * Polygon([(r0, 0.0), (R + rr, 0.0), (r0, rh)], align=None)
        rib = extrude(tri, amount=rt / 2.0, both=True)
        for k in range(n):
            boss = boss + (Rot(Z=float(rib_angle) + 360.0 * k / n) * rib)
    hole = heat_set_hole(screw, length=length, depth=hd, lead_in=g, through=1.0, installed=installed, label=label)
    boss = boss - hole.moved(Pos(0, 0, h))
    if label:
        boss.label = label
    clearance_d = HEAT_SET_SCREW_CLEARANCE[screw]
    clearance = Pos(0, 0, h / 2.0) * Cylinder(clearance_d / 2.0, h)
    spec = Spec("ribbed_heat_set_boss", {
        "screw": screw, "length": name, "L": L, "insert_od": od, "hole_d": hole_d, "hole_depth": hd, "height": h,
        "od": od_boss, "wall": round(R - od / 2.0, 6), "wall_hole": round(wall_hole, 6), "vendor_wall": vendor_wall,
        "guide": g, "ribs": n, "rib_t": rt if n else 0.0, "rib_h": rh if n else 0.0, "rib_reach": rr if n else 0.0,
        "rib_angle": float(rib_angle), "footprint_r": R + (rr if n else rf), "root_fillet": rf, "top_chamfer": tc,
        "insert_z0": round(h - L, 6), "clearance_d": clearance_d,
    })
    return boss, clearance, spec


import math

from build123d import Box, Cylinder, Pos, RegularPolygon, extrude


# ISO 4032 hex nut: across-flats s / height m, mm, by screw size.
NUT_TRAP_ACROSS_FLATS = {"M2": 4.0, "M2.5": 5.0, "M3": 5.5, "M4": 7.0, "M5": 8.0, "M6": 10.0}
NUT_TRAP_HEIGHT = {"M2": 1.6, "M2.5": 2.0, "M3": 2.4, "M4": 3.2, "M5": 4.7, "M6": 5.2}
# ISO 273 medium clearance hole for the bolt that reaches the trapped nut.
NUT_TRAP_BOLT_CLEARANCE = {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5, "M6": 6.6}


def nut_trap(screw="M3", *, depth=None, slot=0.0, gap=0.25, bolt_len=20.0, bolt_through=2.0, through=1.0, label=None):
    """Hex pocket CUTTER that captures an ISO 4032 nut, with the bolt hole continuing on.

    Returns one solid to ``safe_cut``. Frame: z=0 is the face the nut is pushed in from; the hex
    pocket runs DOWN to z=-``depth`` (default nut height + 0.3 mm) and the bolt clearance hole
    (Ø ``NUT_TRAP_BOLT_CLEARANCE[screw]``: M3 3.4, M4 4.5 …) continues from the pocket floor another
    ``bolt_len`` mm down and pokes ``bolt_through`` beyond — so a bolt entering from the far face
    threads into the nut. The pocket also sticks ``through`` mm above z=0.

    Across-flats (M2 4, M2.5 5, M3 5.5, M4 7, M5 8, M6 10) is grown by ``gap`` per flat (0.25
    default: slides in by hand, no rattle; FDM pockets print ~0.1–0.2 mm small). Two flats face
    local ±Y, two vertices point along ±X.

    ``slot`` > 0 adds a side channel along local +X, ``slot`` mm long and as wide as the pocket,
    so the nut slides in from an edge instead of dropping in from the top (the classic "nut trap"
    in a printed wall): point +X at the edge the nut comes from and make ``slot`` reach it.

        trap = nut_trap("M3", slot=12)                       # nut slides in from +X
        wall = safe_cut(wall, trap.moved(Pos(x, y, WALL_TOP)), label="M3 nut trap")

    Place with ``.moved(Pos(x, y, mouth_z))``, not ``stand_on`` (the cutter extends below z=0).
    Print the pocket mouth facing up or sideways; a hex printed as a downward-facing ceiling
    needs support or a one-layer sacrificial skin over the bolt hole.
    """
    if screw not in NUT_TRAP_ACROSS_FLATS:
        raise SelectionError(f"nut_trap():{_label_context(label)} unknown screw '{screw}'; use one of {list(NUT_TRAP_ACROSS_FLATS)}.")
    s = NUT_TRAP_ACROSS_FLATS[screw] + 2.0 * max(0.0, float(gap))
    depth = NUT_TRAP_HEIGHT[screw] + 0.3 if depth is None else float(depth)
    if depth <= 0:
        raise SelectionError(f"nut_trap():{_label_context(label)} depth must be > 0 (got {depth}).")
    slot = max(0.0, float(slot))
    bolt_len = max(0.0, float(bolt_len))
    bolt_through = max(0.0, float(bolt_through))
    through = max(0.0, float(through))

    circ_r = s / math.sqrt(3.0)  # across-flats s → circumradius; vertex on +X, flats face ±Y
    pocket_h = depth + through
    pocket = extrude(RegularPolygon(circ_r, 6), amount=pocket_h).moved(Pos(0, 0, -depth))
    cutter = pocket
    if slot > 0:
        cutter = cutter + Box(slot, s, pocket_h).moved(Pos(slot / 2.0, 0, -depth + pocket_h / 2.0))
    bolt_total = bolt_len + bolt_through
    if bolt_total > 0:
        # Overlap the pocket floor by 0.5 so the two cuts share no coincident face.
        bolt = Cylinder(NUT_TRAP_BOLT_CLEARANCE[screw] / 2.0, bolt_total + 0.5)
        cutter = cutter + bolt.moved(Pos(0, 0, -depth + 0.5 - (bolt_total + 0.5) / 2.0))
    return cutter


import math

from build123d import Axis, BuildSketch, Cylinder, Edge, Plane, Polygon, Pos, Vector, sweep


_THREAD_SAMPLES_PER_TURN = 24


def _thread_ridge(r_in, r_out, w_in, w_out, pitch, z0, z1, phase):
    """Helical ridge about +Z from z0 to z1: half-width w_in at radius r_in, w_out at r_out.

    Its centre line sits at angle 2*pi*z/pitch + phase — ABSOLUTE z, not z - z0 — so every ridge
    with the same pitch belongs to one helix family, wherever along the axis it starts.
    """
    turns = (z1 - z0) / pitch
    n = int(turns * _THREAD_SAMPLES_PER_TURN) + 1
    a0 = 2 * math.pi * z0 / pitch + phase
    pts = [
        Vector(r_in * math.cos(a0 + 2 * math.pi * turns * i / (n - 1)),
               r_in * math.sin(a0 + 2 * math.pi * turns * i / (n - 1)),
               z0 + (z1 - z0) * i / (n - 1))
        for i in range(n)
    ]
    with BuildSketch(Plane.XZ) as section:
        Polygon((r_in, -w_in), (r_out, -w_out), (r_out, w_out), (r_in, w_in))
    profile = section.sketch.rotate(Axis.Z, math.degrees(a0 % (2 * math.pi))).moved(Pos(0, 0, z0))
    return sweep(profile, path=Edge.make_spline(pts), is_frenet=True)


def thread_pair(major_d, pitch, length, *, clearance=0.3, depth=None, closed_top=False, label=None):
    """A PRINTED screw thread and the nut it screws into, along local +Z from z=0 to `length`.

    Returns ``(screw, bore, nut_ridge, spec)``:
      - ``screw``     = a threaded rod Ø ``major_d`` (core plus helical ridge) — add it to the
        knob / cap / bolt it belongs to, or use it as is. It is SOLID: for an external thread
        on a hollow neck (a jar) pick ``major_d = neck_od + 2*depth`` so the core lands on the
        neck's outer wall, ``safe_union`` it at ``screw.moved(Pos(0, 0, neck_top - length))``,
        then cut the cavity through jar and neck together (this is the one place a hand-cut
        cavity beats a shell: shelling a helix is not trustworthy, and the cavity is a plain
        cylinder you can measure with ``measure.walls``).
      - ``bore``      = a plain cutter Ø ``major_d + 2*clearance`` — ``safe_cut`` it from the nut part.
        It runs 1 mm PAST both ends (z = -1 .. length + 1) so it cuts clean through a nut;
        for a cap closed at the top pass ``closed_top=True`` and it stops at z = ``length``
        (the cap's plate underside), leaving the plate whole.
      - ``nut_ridge`` = the nut's inward ridge — then ``safe_union`` it onto that same part.
      - ``spec``      = major_d, pitch, length, depth, clearance, hand ("right"), turns, core_r,
        crest_r, bore_r, bore_z, ridge_z, nut_ridge_z, nut_ridge_outer_r.
    A CAP for that neck: build it in the THREAD's frame (z=0 = the thread's bottom, the plate
    underside at z = ``length``), cut ``bore`` (``closed_top=True``) and union ``nut_ridge`` there,
    then move the cap by the same ``Pos(0, 0, neck_top - length)`` — or mate its bore-end circle
    (radius ``spec.bore_r`` at z = length) onto the neck top circle with a ``circular`` mate,
    which keeps the authored spin and so keeps the helices meshed.

            screw, bore, ridge, _ = thread_pair(12, 2, 15)
            boss = safe_union(safe_cut(boss, bore, label="thread bore"), ridge, label="nut thread")

    For a thread that is PRINTED on both sides: a jar lid, a knob screwing into a printed boss, a
    collet nut. A metal screw wants a tapped hole or a heat-set insert instead, never a modelled
    helix. Print the axis vertical; below about M8 (or a pitch under 1.25) the flanks are finer than
    an FDM layer can hold.

    Why the nut is a big bore plus an added ridge, not a groove cut with a grown copy of the screw:
    two sweeps on the same helix are near-coincident surfaces, and the kernel's boolean on them is
    not trustworthy — a groove cutter has come back "not intersecting" a nut its ridge plainly runs
    through, and an intersection has come back larger than either operand. A union onto a bore that
    clears the ridge entirely is the one boolean here that never meets a coincident face.

    MESHING: the screw and the nut ridge share one helix only in the frame they were built in. Place
    the two parts with the SAME move along and about the axis (or move one by a whole number of
    pitches); otherwise the ridges no longer interleave and the nut "interferes" with its own screw.
    The thread is RIGHT-handed (angle grows with z). Screwing in is that motion: rotate by ``-deg``
    while dropping ``pitch * deg / 360``. A ``circular`` mate keeps the authored spin, which keeps a
    cap built in the neck's frame meshed; ``spin=`` on the mate unmeshes it.

    - ``clearance`` (default 0.3) is per flank and on the diameter: printed nut over printed screw.
    - ``depth`` defaults to half the pitch — a trapezoid with a 0.8*pitch root and 0.2*pitch crest,
      flanks steep enough to print without support when the axis is vertical.
    - Both ridges stop short of the ends so no flank pokes out of a face: the screw ridge by half its
      root, the nut ridge by 0.6*pitch.

    Expect a meshed screw and nut to make ``body-interference`` slow: two helical solids whose boxes
    always overlap are the worst case for that check. It still runs, and it still answers.
    """
    if major_d <= 0 or pitch <= 0 or length <= 0:
        raise SelectionError(f"thread_pair():{_label_context(label)} major_d, pitch and length must be > 0.")
    depth = pitch * 0.5 if depth is None else float(depth)
    core_r = major_d / 2.0 - depth
    if core_r <= 0:
        raise SelectionError(f"thread_pair():{_label_context(label)} depth {depth} leaves no core on a Ø{major_d} thread.")
    if length < 2 * pitch:
        raise SelectionError(f"thread_pair():{_label_context(label)} length {length} is under two turns of a {pitch} pitch.")
    clr = float(clearance)
    root_half, crest_half = 0.4 * pitch, 0.1 * pitch

    # screw: core + ridge sunk 0.4 mm into it, ridge inset half its root from each end
    screw = Pos(0, 0, length / 2.0) * Cylinder(core_r, length)
    screw = screw + _thread_ridge(core_r - 0.4, core_r + depth, root_half, crest_half,
                                  pitch, root_half, length - root_half, 0.0)

    # nut: the bore clears the screw's crest; the ridge sits half a turn round from the screw's,
    # leaves `clr` to its flanks and to the screw's core, and is sunk 0.4 mm into the nut's wall
    bore_z = (-1.0, length) if closed_top else (-1.0, length + 1.0)
    bore = Pos(0, 0, (bore_z[0] + bore_z[1]) / 2.0) * Cylinder(major_d / 2.0 + clr, bore_z[1] - bore_z[0])
    r_c, r_o = core_r + clr, major_d / 2.0 + clr + 0.4

    def screw_half(r):
        return root_half - (root_half - crest_half) * (r - (core_r - 0.4)) / (depth + 0.4)

    nut_ridge = _thread_ridge(r_c, r_o,
                              max(pitch / 2 - screw_half(r_c) - clr, 0.15),
                              max(pitch / 2 - screw_half(r_o) - clr, 0.15),
                              pitch, 0.6 * pitch, length - 0.6 * pitch, math.pi)
    spec = Spec("thread_pair", {
        "major_d": major_d, "pitch": pitch, "length": length, "depth": depth, "clearance": clr, "hand": "right",
        "core_r": core_r, "crest_r": major_d / 2.0, "bore_r": major_d / 2.0 + clr, "bore_z": bore_z,
        "ridge_z": (root_half, length - root_half), "nut_ridge_z": (0.6 * pitch, length - 0.6 * pitch),
        "nut_ridge_outer_r": r_o, "turns": length / pitch,
    })
    return screw, bore, nut_ridge, spec


import math

from build123d import Box, Cone, Cylinder, Pos, Rot


# Metric screw hole tables, mm, by screw size.
# ISO 273 "medium" clearance hole: the screw passes freely, no thread engagement.
SCREW_HOLE_CLEARANCE = {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5, "M6": 6.6}
# Pilot hole for a machine screw to FORM its own thread in FDM plastic (~70-75% of the nominal Ø).
SCREW_HOLE_SELF_TAP = {"M2": 1.7, "M2.5": 2.1, "M3": 2.6, "M4": 3.5, "M5": 4.4, "M6": 5.3}
# Countersunk head Ø (ISO 10642 / DIN 7991 flat head, 90° cone).
SCREW_HOLE_CSK_HEAD = {"M2": 3.8, "M2.5": 4.7, "M3": 6.0, "M4": 8.0, "M5": 10.0, "M6": 12.0}
# Socket cap head Ø (ISO 4762 / DIN 912); head height = nominal screw Ø.
SCREW_HOLE_CAP_HEAD = {"M2": 3.8, "M2.5": 4.5, "M3": 5.5, "M4": 7.0, "M5": 8.5, "M6": 10.0}
SCREW_HOLE_NOMINAL = {"M2": 2.0, "M2.5": 2.5, "M3": 3.0, "M4": 4.0, "M5": 5.0, "M6": 6.0}
SCREW_HOLE_KINDS = ("clearance", "countersunk", "counterbore", "self-tap")


def screw_hole(screw="M3", length=10.0, *, kind="clearance", head=None, through=2.0, print_tol=0.2,
               blind=False, teardrop=False, label=None):
    """One metric screw-hole CUTTER, head side UP, along local Z.

    Frame: z=0 is the surface the screw head sits on (or where its countersink/counterbore opens);
    the shank runs DOWN to z=-``length`` (the thickness it passes through) and pokes ``through`` mm
    beyond, and the cutter also sticks ``through`` mm ABOVE z=0 so no skin is left. Place it with
    ``.moved(Pos(x, y, top_z))`` — not ``stand_on`` (it extends below z=0 on purpose).

        plate = safe_cut(plate, screw_hole("M3", PLATE_T, kind="countersunk").moved(Pos(x, y, PLATE_T)))

    ``kind``:
      - "clearance"   plain through hole, ISO 273 medium (M3 3.4, M4 4.5, M5 5.5 …) + ``print_tol``.
      - "countersunk" the clearance hole + a 90° cone for an ISO 10642 flat head
                       (head Ø M3 6.0, M4 8.0, M5 10.0 … + ``print_tol``), flush when driven home.
      - "counterbore" the clearance hole + a flat-bottomed recess for an ISO 4762 socket cap
                       (Ø M3 5.5, M4 7.0 … + 0.5 mm; depth = nominal Ø so the head sits flush).
      - "self-tap"    a pilot hole the screw forms its own thread in (M3 2.6, M4 3.5 …): for
                       a boss or a wall ≥ 2 perimeters thick; set ``blind=True`` for a blind
                       pilot ending exactly at -``length``.
    ``head`` overrides the recess: a number = head Ø, or ``(Ø, depth)`` for a counterbore.
    ``blind=True`` stops the shank at z=-``length`` (no overshoot below). ``teardrop=True`` adds a
    45° roof on the shank pointing local +Y, for a hole that prints with its axis HORIZONTAL —
    rotate the cutter so +Y ends up as the printer's up; vertical holes don't need it.

    FDM holes print 0.1–0.3 mm small; ``print_tol`` is added to the shank and countersink Ø. A
    countersink printed on the underside (cone facing down) needs support or a 0.3 mm chamfer at
    the rim; prefer orienting the head side up.
    """
    if screw not in SCREW_HOLE_CLEARANCE:
        raise SelectionError(f"screw_hole():{_label_context(label)} unknown screw '{screw}'; use one of {list(SCREW_HOLE_CLEARANCE)}.")
    if kind not in SCREW_HOLE_KINDS:
        raise SelectionError(f"screw_hole():{_label_context(label)} unknown kind '{kind}'; use one of {list(SCREW_HOLE_KINDS)}.")
    length = float(length)
    if length <= 0:
        raise SelectionError(f"screw_hole():{_label_context(label)} length must be > 0 (got {length}).")
    through = max(0.0, float(through))
    tol = max(0.0, float(print_tol))

    shank_d = (SCREW_HOLE_SELF_TAP[screw] if kind == "self-tap" else SCREW_HOLE_CLEARANCE[screw] + tol)
    shank_r = shank_d / 2.0
    below = 0.0 if blind else through
    shank_len = length + below + through
    # Shank spans z ∈ [-(length + below), +through].
    cutter = Pos(0, 0, (through - (length + below)) / 2.0) * Cylinder(shank_r, shank_len)

    if teardrop:
        # Circle ∪ the cap of a 45°-rotated square of side 2r above its tangent points
        # (y ≥ r/√2): the two 45° flanks meet at (0, r·√2) on local +Y, so the roof bridges
        # without support when +Y is the printer's up. Keeping only y ≥ r/√2 is what stops the
        # square's side corners at (±r√2, 0) from widening the hole.
        tangent_y = shank_r / math.sqrt(2.0)
        roof = Rot(0, 0, 45) * Box(2.0 * shank_r, 2.0 * shank_r, shank_len)
        roof = roof & Box(4.0 * shank_r, 2.0 * shank_r, shank_len).moved(Pos(0, tangent_y + shank_r, 0))
        cutter = cutter + roof.moved(Pos(0, 0, (through - (length + below)) / 2.0))

    head_d = None
    head_h = None
    if head is not None:
        if isinstance(head, (tuple, list)):
            head_d = float(head[0])
            head_h = float(head[1]) if len(head) > 1 else None
        else:
            head_d = float(head)
    if kind == "countersunk":
        hd = (SCREW_HOLE_CSK_HEAD[screw] if head_d is None else head_d) + tol
        head_r = hd / 2.0
        depth = head_r - shank_r  # 90° cone: depth = (D - d) / 2
        if depth <= 0:
            raise SelectionError(f"screw_hole():{_label_context(label)} countersink head Ø {hd} is not wider than the shank Ø {shank_d}.")
        if depth >= length:
            raise SelectionError(f"screw_hole():{_label_context(label)} a {screw} countersink is {depth:.1f} deep but the part is only {length} thick.")
        cone = Pos(0, 0, -depth / 2.0) * Cone(shank_r, head_r, depth)
        cutter = cutter + cone
        if through > 0:
            cutter = cutter + (Pos(0, 0, through / 2.0) * Cylinder(head_r, through))
    elif kind == "counterbore":
        hd = (SCREW_HOLE_CAP_HEAD[screw] + 0.5) if head_d is None else head_d
        hh = SCREW_HOLE_NOMINAL[screw] if head_h is None else head_h
        if hd <= shank_d:
            raise SelectionError(f"screw_hole():{_label_context(label)} counterbore Ø {hd} is not wider than the shank Ø {shank_d}.")
        if hh >= length:
            raise SelectionError(f"screw_hole():{_label_context(label)} a {hh} deep counterbore does not fit in a {length} thick part.")
        cutter = cutter + (Pos(0, 0, (through - hh) / 2.0) * Cylinder(hd / 2.0, hh + through))
    return cutter


from build123d import Pos


# Deep-groove ball bearings the maker world runs on: key -> (bore ID, OD, width) in mm.
# Widths are the SHIELDED / sealed (ZZ / 2RS) part — what makers buy; a few open miniatures are
# narrower (683 open 2, 684 open 2.5, 688 open 4, MR105 / MR115 open 3, MR85 open 2).
# Every row checked online 2026-10-11 (608 = skateboard / spool / idler):
#   MinebeaMitsumi (NMB) per-part sheets, d / D / B and flange D1 x C1 —
#     https://product.minebeamitsumi.com/en/product/category/bearing/miniature_small/parts/<P>.pdf
#     (608ZZ, R1450ZZ=605, 607ZZ, 609ZZ, R1650=625, 626ZZ, 627ZZ, 629ZZ, R1030ZZ=623, R1340HH=624,
#      L730ZZ=683, L940ZZ=684, L1680HH=688, R1350ZZ=695, DDR1560ZZ=696, 6000ZZ, 6200ZZ, 6201ZZ,
#      6202ZZ, L850ZZ=MR85, L1050ZZ=MR105, L1150=MR115 open, RF2280HH=F608, RF1650HH=F625,
#      RF1030ZZ=F623, LF1680HH=F688);
#   SKF-branded listings, https://www.simplybearings.co.uk/products/<slug> (619-7-2z-skf = 697,
#     6001-2z-skf, 6002-2z-skf, 61800/61801/61802-2z-skf = 6800/6801/6802, 619-6-2z-skf confirms 696);
#   MR115ZZ width 4: https://minibearings.com.au/products/5x11x4-bearings-mr115zzmc3 (NMB's
#     L-1150ZZ is 5 wide — that is the 685ZZ width, not MR115ZZ).
BEARINGS = {
    # 60x / 62x / 6xx miniature series (ISO 15 dimension series 0 / 2 / 9)
    "608": (8.0, 22.0, 7.0), "F608": (8.0, 22.0, 7.0),
    "605": (5.0, 14.0, 5.0), "607": (7.0, 19.0, 6.0), "609": (9.0, 24.0, 7.0),
    "625": (5.0, 16.0, 5.0), "F625": (5.0, 16.0, 5.0), "626": (6.0, 19.0, 6.0), "627": (7.0, 22.0, 7.0),
    "629": (9.0, 26.0, 8.0),
    "623": (3.0, 10.0, 4.0), "F623": (3.0, 10.0, 4.0), "624": (4.0, 13.0, 5.0),
    "683": (3.0, 7.0, 3.0), "684": (4.0, 9.0, 4.0),
    "688": (8.0, 16.0, 5.0), "F688": (8.0, 16.0, 5.0),
    "695": (5.0, 13.0, 4.0), "696": (6.0, 15.0, 5.0), "697": (7.0, 17.0, 5.0),
    # 6000 / 6200 series
    "6000": (10.0, 26.0, 8.0), "6001": (12.0, 28.0, 8.0), "6002": (15.0, 32.0, 9.0),
    "6200": (10.0, 30.0, 9.0), "6201": (12.0, 32.0, 10.0), "6202": (15.0, 35.0, 11.0),
    # 6800 thin section (ISO 15 dimension series 18)
    "6800": (10.0, 19.0, 5.0), "6801": (12.0, 21.0, 5.0), "6802": (15.0, 24.0, 5.0),
    # MR metric miniatures
    "MR85": (5.0, 8.0, 2.5), "MR105": (5.0, 10.0, 4.0), "MR115": (5.0, 11.0, 4.0),
}
# Flanged variants: key -> (flange Ø, flange thickness), the flange flush with one face (NMB /
# Misumi F-series tables). The seat gets a counterbore for it, the bearing body carries it.
BEARING_FLANGE = {"F608": (25.0, 1.5), "F625": (18.0, 1.0), "F623": (11.5, 1.0), "F688": (18.0, 1.1)}
# Diametral allowance on the seat (mm). An FDM pocket prints ~0.1 mm small a side, so
# "press" at -0.1 already grips a steel ring hard; "slip" drops in and is held by a cap or
# the axle shoulder; "loose" is for a bearing that must come out again by hand.
BEARING_SEAT_FIT = {"press": -0.1, "slip": 0.2, "loose": 0.4}


def bearing_seat(bearing="608", *, fit="slip", depth=None, shoulder=1.0, axle_length=None, axle_fit="snug",
                 lead_in=0.5, through=2.0, label=None):
    """Printed SEAT cutter for a ball bearing + the AXLE that runs in it, along local Z.

    Returns ``(seat, axle, spec)`` (``spec``: seat_r, bore_r, pocket_depth, mouth_r, axle_d, axle_h, ID/OD/width):
      - ``seat`` = a cutter opening at z=0 and going DOWN: a pocket Ø ``OD + BEARING_SEAT_FIT[fit]``
        and ``depth`` deep (default = the bearing width, so the ring sits flush), then a
        smaller through-bore Ø ``(OD + ID) / 2`` for a further ``shoulder + through`` — the
        LIP that remains under the ring is what the OUTER race rests on; the inner race and
        the cage hang free over the bore and can turn. ``safe_cut`` it from the housing where
        the bearing's top face should sit (``Pos(x, y, z_face) * seat``); set ``shoulder`` to
        the material left under the pocket so the bore exits the part. A flanged key ("F608")
        adds the flange counterbore at the mouth.
      - ``axle`` = a plain shaft Ø ``ID - fit_clearance(axle_fit)`` standing on z=0 up to
        ``axle_length`` (default = width + 2 x shoulder; extend to what the design needs) —
        add it to the turning part, or print it as its own body. A printed axle holds a
        bearing by the inner race only, so give the turning part a shoulder or a cap each side
        to stop the axle walking.

    ``bearing`` = a BEARINGS key ("608", "625", "688", "6000", "6800", "MR105", …) or your own
    ``(ID, OD, width)`` in mm. ``fit``: "press" (the ring is pushed in with a vice and stays),
    "slip" (default: drops in, retained by a cap / shoulder) or "loose". Print with the seat
    axis VERTICAL (the pocket is then a true circle; a horizontal round pocket prints as a
    polygon with a sagging top and grips the ring unevenly). Never let the housing touch the
    inner race: the bore under the pocket must be wider than the inner race, which is what
    ``(OD + ID) / 2`` gives. For a wheel, the seat goes in the wheel hub and the axle is a
    bolt or a printed shaft through the fork. The bearing itself (for the assembly) is
    ``bearing(key)``, in this same frame: ``Pos(x, y, z_face) * body``.
    """
    from build123d import Cone, Cylinder
    inner_d, outer_d, width, flange = _bearing_dims(bearing, "bearing_seat", label)
    if not (0 < inner_d < outer_d) or width <= 0:
        raise SelectionError(f"bearing_seat():{_label_context(label)} need 0 < ID < OD and width > 0; got ID={inner_d}, OD={outer_d}, width={width}.")
    if fit not in BEARING_SEAT_FIT:
        raise SelectionError(f"bearing_seat():{_label_context(label)} unknown fit '{fit}'; use one of {list(BEARING_SEAT_FIT)}.")
    if shoulder <= 0 or through < 0 or lead_in < 0:
        raise SelectionError(f"bearing_seat():{_label_context(label)} shoulder must be > 0, through and lead_in >= 0.")
    pocket_depth = width if depth is None else float(depth)
    if pocket_depth <= 0:
        raise SelectionError(f"bearing_seat():{_label_context(label)} depth must be > 0.")
    seat_r = (outer_d + BEARING_SEAT_FIT[fit]) / 2.0
    bore_r = (outer_d + inner_d) / 4.0
    seat = Pos(0, 0, -pocket_depth / 2.0) * Cylinder(seat_r, pocket_depth)
    bore_h = shoulder + through
    seat = seat + (Pos(0, 0, -pocket_depth - bore_h / 2.0) * Cylinder(bore_r, bore_h))
    mouth_r = seat_r
    if flange:
        flange_d, flange_t = flange
        mouth_r = (flange_d + BEARING_SEAT_FIT[fit]) / 2.0
        seat = seat + (Pos(0, 0, -flange_t / 2.0) * Cylinder(mouth_r, flange_t))
    c = min(float(lead_in), pocket_depth * 0.4)
    if c > 0:
        try:  # 45° lead-in at the mouth so the ring starts square
            seat = seat + (Pos(0, 0, -c / 2.0) * Cone(mouth_r, mouth_r + c, c))
        except Exception:
            _note("lead-in-skipped", f"bearing_seat{_label_context(label)}: the {c:g} mm mouth lead-in did not apply "
                  "(the seat mouth is square; the ring starts less easily).", label)
            c = 0.0
    if through > 0:
        seat = seat + (Pos(0, 0, through / 2.0) * Cylinder(mouth_r + c, through))
    axle_d = inner_d - fit_clearance(axle_fit)
    axle_h = (width + 2.0 * shoulder) if axle_length is None else float(axle_length)
    if axle_d <= 0 or axle_h <= 0:
        raise SelectionError(f"bearing_seat():{_label_context(label)} axle Ø {axle_d:.2f} / length {axle_h} must be > 0.")
    axle = Pos(0, 0, axle_h / 2.0) * Cylinder(axle_d / 2.0, axle_h)
    spec = Spec("bearing_seat", {"inner_d": inner_d, "outer_d": outer_d, "width": width, "seat_r": seat_r, "bore_r": bore_r,
                                 "pocket_depth": pocket_depth, "mouth_r": mouth_r + c, "shoulder": float(shoulder),
                                 "axle_d": axle_d, "axle_h": axle_h})
    return seat, axle, spec


def _bearing_dims(bearing, caller, label):
    """(ID, OD, width, flange or None) for a BEARINGS key or an (ID, OD, width) tuple."""
    if isinstance(bearing, str):
        if bearing not in BEARINGS:
            raise SelectionError(f"{caller}():{_label_context(label)} unknown bearing '{bearing}'; use one of "
                                 f"{list(BEARINGS)} or pass (ID, OD, width) in mm.")
        inner_d, outer_d, width = BEARINGS[bearing]
        return inner_d, outer_d, width, BEARING_FLANGE.get(bearing)
    try:
        inner_d, outer_d, width = (float(v) for v in bearing)
    except Exception:
        raise SelectionError(f"{caller}():{_label_context(label)} bearing must be a BEARINGS key or (ID, OD, width) in mm.")
    return inner_d, outer_d, width, None


def bearing(key="608", *, label=None):
    """The BOUGHT ball bearing itself (a purchased part — never printed): a body for the
    assembly, exact where it mates and simplified elsewhere. Returns ``(body, spec)``.

    Frame = ``bearing_seat``'s: axis Z, the bearing's TOP face on z=0, its body going DOWN to
    z=-width, so ``Pos(x, y, z_face) * seat`` and ``Pos(x, y, z_face) * body`` land together — the
    same Location seats both. A flanged key ("F608", "F625", "F623", "F688") carries its flange flush
    with the top face (z = -flange_t .. 0), which is where bearing_seat counterbores for it.

    Exact: the bore (Ø ID), the outside (Ø OD), the width, the flange, and the two RING faces each
    side. Simplified: no balls or cage; between the rings sits a shield (ZZ / 2RS look) recessed
    ``spec.shield_recess`` (0.3) below the ring faces, so nothing that rests on a face can touch it.
    The ring bands are estimates of a real ring's land (inner ring OD = ID + 0.3*(OD - ID), outer
    ring ID = OD - 0.22*(OD - ID); a 608 reads 12.2 / 18.9 against SKF's 12.1 / 19.2 shoulders).
    0.2 mm chamfers on the ring edges (the measured cylinders still read ID/2 and OD/2).

    What may touch it: the HOUSING only on the outer ring — its OD, and its face out from
    ``spec.outer_ring_id`` (bearing_seat's lip starts at Ø (OD + ID)/2, inside the shield band, and
    the shield is recessed, so the lip bears on the outer ring alone); the AXLE only on the inner
    ring — the bore, and an axle shoulder / spacer no wider than ``spec.inner_ring_od``. A part that
    touches both rings' faces stops the bearing turning.

    It is bought: mark its body ``Body("bearing", geometry=..., purchased=spec.part)`` so it lands on
    the bill of materials instead of the print list; ``spec.part`` is that BOM line ("608 deep-groove
    ball bearing 8×22×7 mm (shielded, ZZ / 2RS)" — the widths are the shielded parts').

    ``key`` = a BEARINGS key or your own ``(ID, OD, width)`` in mm. ``spec``: key, part, inner_d,
    outer_d, width, flange ((Ø, t) or None), inner_ring_od, outer_ring_id, shield_recess, chamfer.
    """
    from build123d import Axis, Plane, Polygon, revolve
    inner_d, outer_d, width, flange = _bearing_dims(key, "bearing", label)
    if not (0 < inner_d < outer_d) or width <= 0:
        raise SelectionError(f"bearing():{_label_context(label)} need 0 < ID < OD and width > 0; got ID={inner_d}, "
                             f"OD={outer_d}, width={width}.")
    span = outer_d - inner_d
    dims = "×".join(f"{v:g}" for v in (inner_d, outer_d, width))
    name = f"{key} " if isinstance(key, str) else ""
    kind = "flanged deep-groove ball bearing" if flange else "deep-groove ball bearing"
    part = f"{name}{kind} {dims} mm" + (f", flange Ø{flange[0]:g}×{flange[1]:g}" if flange else "") + \
        " (shielded, ZZ / 2RS)"
    ri, ro = inner_d / 2.0, outer_d / 2.0
    rin = (inner_d + 0.3 * span) / 2.0
    rout = (outer_d - 0.22 * span) / 2.0
    w = float(width)
    s = min(0.3, w / 6.0)
    c = min(0.2, span / 20.0, w / 8.0)
    pts = [(ri, -c), (ri, -w + c), (ri + c, -w), (rin, -w), (rin, -w + s), (rout, -w + s), (rout, -w),
           (ro - c, -w), (ro, -w + c)]
    if flange:
        fd, ft = (float(v) for v in flange)
        cf = min(c, ft / 3.0)
        pts += [(ro, -ft), (fd / 2.0 - cf, -ft), (fd / 2.0, -ft + cf), (fd / 2.0, -cf), (fd / 2.0 - cf, 0.0)]
    else:
        pts += [(ro, -c), (ro - c, 0.0)]
    pts += [(rout, 0.0), (rout, -s), (rin, -s), (rin, 0.0), (ri + c, 0.0)]
    body = revolve(Plane.XZ * Polygon(pts, align=None), axis=Axis.Z)
    if label:
        body.label = label
    spec = Spec("bearing", {
        "key": key if isinstance(key, str) else None, "part": part, "inner_d": inner_d, "outer_d": outer_d, "width": w,
        "flange": None if not flange else (float(flange[0]), float(flange[1])),
        "inner_ring_od": 2.0 * rin, "outer_ring_id": 2.0 * rout, "shield_recess": s, "chamfer": c,
    })
    return body, spec
# ---- components/fits/magnet-pocket.py ----


from build123d import Pos


# Common neodymium disc magnets (mm): "ØxT". Printed pockets are sized from the magnet, so
# the table is only a reminder of what is cheap and on the shelf.
MAGNET_SIZES = {"6x2": (6.0, 2.0), "6x3": (6.0, 3.0), "8x2": (8.0, 2.0), "8x3": (8.0, 3.0), "10x2": (10.0, 2.0),
                "10x3": (10.0, 3.0), "12x3": (12.0, 3.0)}


def magnet_pocket(diameter=6.0, thickness=3.0, *, clearance=0.2, extra_depth=0.2, chamfer=0.4, through=2.0, label=None):
    """Blind round POCKET cutter for a disc magnet, opening at local z=0 and going DOWN (-Z).

    Returns ``(cutter, spec)``: a cutter Ø ``diameter + clearance``, ``thickness + extra_depth``
    deep below z=0, with a ``chamfer`` x 45° lead-in at the mouth and a ``through`` stub above
    z=0 so it cuts the surface clean; ``spec`` = pocket_d, depth, floor_z and mouth_d (the
    mouth is ``pocket_d + 2*chamfer`` — the circle a selector finds at the surface). The
    pocket needs ``depth + 1 mm`` of material under the surface (a 2 mm magnet in a 2.4 mm
    plate leaves 0.2 mm: thicken the plate). ``safe_cut`` it from the part at the point where the magnet's
    face should sit flush (its pocket floor is ``thickness + extra_depth`` below that face).
    Place with ``Pos(x, y, z_face) * cutter``; for a pocket in a DOWNWARD face rotate it
    first (``cutter.rotate(Axis.X, 180)``). ``diameter``/``thickness`` may also be given as a
    MAGNET_SIZES key, e.g. ``magnet_pocket("8x3")``.

    Why the numbers: an FDM pocket prints ~0.1 mm small a side (perimeter squish), so
    ``clearance`` 0.2 on the diameter gives a push fit a drop of CA glue secures; a magnet
    that must never work loose can go to 0.1. ``extra_depth`` 0.2 (one layer) sinks the
    magnet just under flush so it does not scrape the mating part — when the pocket FLOOR is
    printed as a bridge (pocket mouth facing DOWN on the bed) add another layer, the bridge
    sags. Pair pockets face to face with the magnets' opposite poles facing each other:
    mark polarity before pressing (a pocket is not reversible once glued); for a lid that
    must close in one orientation flip one pair. Pause-and-insert (closing the pocket with a
    layer over it) is the alternative when the magnet must be fully captive — then set
    ``through=0`` and bury the cutter.
    """
    from build123d import Cone, Cylinder
    if isinstance(diameter, str):
        if diameter not in MAGNET_SIZES:
            raise SelectionError(f"magnet_pocket():{_label_context(label)} unknown magnet '{diameter}'; use one of {list(MAGNET_SIZES)} or pass diameter, thickness in mm.")
        diameter, thickness = MAGNET_SIZES[diameter]
    if diameter <= 0 or thickness <= 0:
        raise SelectionError(f"magnet_pocket():{_label_context(label)} diameter and thickness must be > 0.")
    if clearance < 0 or extra_depth < 0 or chamfer < 0 or through < 0:
        raise SelectionError(f"magnet_pocket():{_label_context(label)} clearance, extra_depth, chamfer and through must be >= 0.")
    r = (diameter + clearance) / 2.0
    depth = thickness + extra_depth
    c = min(float(chamfer), depth * 0.5)
    tool = Pos(0, 0, -depth / 2.0) * Cylinder(r, depth)
    if c > 0:
        try:  # 45° lead-in: a frustum from Ø pocket at z=-c to Ø pocket + 2c at z=0
            tool = tool + (Pos(0, 0, -c / 2.0) * Cone(r, r + c, c))
        except Exception:
            _note("lead-in-skipped", f"magnet_pocket{_label_context(label)}: the {c:g} mm mouth chamfer did not apply "
                  "(the pocket mouth is square); the magnet still fits, it just starts less easily.", label)
            c = 0.0
    if through > 0:
        tool = tool + (Pos(0, 0, through / 2.0) * Cylinder(r + c, through))
    spec = Spec("magnet_pocket", {"magnet_d": diameter, "magnet_t": thickness, "pocket_d": 2.0 * r, "depth": depth,
                                  "floor_z": -depth, "chamfer": c, "mouth_d": 2.0 * (r + c), "through": through})
    return tool, spec
# ---- components/fits/magnet-pocket-mount.py ----
# magnet table for every pocket).


# Diametral clearance (mm) of a PLAIN round seat for a disc magnet, by fit. An FDM hole prints ~0.1 mm small
# a side, so "snug" (+0.1) is already a tight push and "glue" (+0.2) slides in for a drop of CA (the
# magnet_pocket default). "press" is not a plain bore: see MAGNET_CRUSH.
MAGNET_FIT = {"snug": 0.1, "glue": 0.2}
# "press" = CRUSH RIBS: a bore that clears the magnet (+0.3) with narrow ribs standing in from its wall
# whose tips leave the magnet 0.2 mm too little (0.1 a side). The ribs, not the whole wall, take the
# interference, so the grip barely depends on how accurately a printer makes holes — the usual way to
# press-fit into FDM parts.
MAGNET_CRUSH = {"bore": 0.3, "tip": -0.2, "rib_w": 0.8}


def magnet_mount(magnet="6x3", *, style="blind", fit="press", clearance=None, ribs=None, back=None, eject=None,
                 eject_d=None, extra_depth=0.2, chamfer=0.4, skin=0.6, slot_len=None, pinch=0.3,
                 installed=False, label=None):
    """Seat CUTTER for a neodymium DISC MAGNET — a press-fit blind pocket with an eject hole, or a
    side-insert slot that hides the magnet under a skin — for the common sizes (MAGNET_SIZES keys "6x2",
    "6x3", "8x2", "8x3", "10x2", "10x3", "12x3", or a ``(diameter, thickness)`` tuple). ``magnet_pocket``
    is the plain glued pocket; this one holds the magnet without glue and lets it out again. Returns
    ``(cutter, spec)``; ``safe_cut`` the cutter from the part.

    ``style="blind"`` — an axial pocket opening at local z=0 and going DOWN (-Z), the magnet's face
    ``extra_depth`` (0.2, one layer) under the surface so it never scrapes the mating part:
      - ``fit="press"`` (default): CRUSH RIBS — a bore Ø magnet + 0.3 with ``ribs`` narrow ribs (default 4,
        6 from Ø10 up) standing in from its wall to Ø magnet - 0.2. Pressed in (a vise, a flat block), the
        rib tips crush and the magnet stays put with no glue. ``fit="snug"`` / ``"glue"`` are plain bores
        (+0.1 / +0.2, MAGNET_FIT); ``clearance=`` gives a plain bore of your own.
      - a 45° ``chamfer`` lead-in at the mouth (the magnet starts square) and a 1 mm stub above z=0 so the
        cut leaves no skin;
      - the EJECT hole: pass ``back`` = how far below z=0 the part's opposite face is (the plate's
        thickness there) and a hole Ø ``eject_d`` (default about a third of the magnet, 1.5..3 mm) runs
        from the pocket floor out through that face, so a pin pushes the magnet out. ``eject`` defaults to
        True when ``back`` is given; True without ``back`` is refused. Under the pocket the part keeps
        ``back - depth`` (>= 0.8 mm, else refused).
    ``style="side"`` — the magnet lies flat (axis Z) with its top face ``skin`` mm under z=0 (default 0.6:
    three layers, enough to print over, thin enough to keep the pull) and slides in along -X from a side
    face ``slot_len`` mm out along +X (default the magnet's diameter): a round seat Ø magnet + 0.3
    (``clearance`` overrides), the slot as wide, both ``thickness + 0.2`` tall, and two small round bumps
    at the slot's mouth into the seat that leave it ``pinch`` mm narrower than the magnet (default 0.3), so
    it clicks past them into the seat and stays there. ``back`` here = how far the part's -X face is from
    the seat centre; given, an eject hole runs from the seat out through that face (push the magnet back
    out along the slot). ``skin=0`` opens the seat and slot at the surface (a visible face, no bridge).

    ``installed=True`` (press ribs only) is the seat AFTER the magnet went in — rib tips at the magnet's
    diameter — so a magnet body posed in it shows no clash; print the default.
    ``spec`` (print it): magnet_d, magnet_t, style, fit, clearance (diametral, of the plain bore), bore_d,
    ribs, rib_tip_d, depth, floor_z, floor_t (blind, with back), top_z / skin (side), mouth_d, slot_len,
    slot_w, neck_w (side: the width at the bumps), eject, eject_d, back, and ``part`` — the magnet's BOM
    line ("Ø6×3 mm neodymium disc magnet"): ``Body("magnet", geometry=..., purchased=spec.part)``.
    Pair magnets face to face with opposite poles toward each other; mark the polarity before pressing.
    Print the blind pocket mouth up (a round, accurately sized bore); print the side seat with the part
    flat — the skin over the seat bridges.
    """
    import math
    from build123d import Box, Cone, Cylinder, Pos, Rot
    ctx = _label_context(label)
    if isinstance(magnet, str):
        if magnet not in MAGNET_SIZES:
            raise SelectionError(f"magnet_mount():{ctx} unknown magnet '{magnet}'; use one of {list(MAGNET_SIZES)} or "
                                 "a (diameter, thickness) tuple in mm.")
        d, t = MAGNET_SIZES[magnet]
    else:
        try:
            d, t = (float(v) for v in magnet)
        except Exception:
            raise SelectionError(f"magnet_mount():{ctx} magnet must be a MAGNET_SIZES key or a (diameter, thickness) "
                                 f"tuple; got {magnet!r}.")
    if d <= 0 or t <= 0:
        raise SelectionError(f"magnet_mount():{ctx} the magnet's diameter and thickness must be > 0.")
    if style not in ("blind", "side"):
        raise SelectionError(f"magnet_mount():{ctx} style must be \"blind\" or \"side\" (got {style!r}).")
    mm = lambda v: f"{v:g}"
    part = f"Ø{mm(d)}×{mm(t)} mm neodymium disc magnet"
    ed = round(max(1.5, min(3.0, d / 3.0)), 1) if eject_d is None else float(eject_d)
    do_eject = (back is not None) if eject is None else bool(eject)
    if do_eject and back is None:
        raise SelectionError(f"magnet_mount():{ctx} eject=True needs back= — how far the part's opposite face is "
                             "(blind: the plate thickness under the mouth; side: the -X face from the seat centre).")
    if do_eject and ed >= d - 1.0:
        raise SelectionError(f"magnet_mount():{ctx} eject_d {ed:g} is too wide for a Ø{d:g} magnet (keep < {d - 1.0:g}).")

    if style == "blind":
        if clearance is not None:
            fit_name, c, n = "custom", float(clearance), 0
        elif fit == "press":
            fit_name, c = "press", MAGNET_CRUSH["bore"]
            n = (4 if d < 10.0 else 6) if ribs is None else int(ribs)
        elif fit in MAGNET_FIT:
            fit_name, c, n = fit, MAGNET_FIT[fit], 0
        else:
            raise SelectionError(f"magnet_mount():{ctx} unknown fit '{fit}'; use 'press', "
                                 f"{', '.join(repr(k) for k in MAGNET_FIT)} or clearance=mm.")
        if c < -0.2:
            raise SelectionError(f"magnet_mount():{ctx} clearance {c:g} would crack the magnet's plating or the part.")
        if fit_name == "press" and n < 3 and n != 0:
            raise SelectionError(f"magnet_mount():{ctx} ribs must be 0 or >= 3 (got {n}): fewer push the magnet off-centre.")
        r = (d + c) / 2.0
        depth = t + max(0.0, float(extra_depth))
        ch = max(0.0, min(float(chamfer), 0.5 * depth))
        tool = Pos(0, 0, -depth / 2.0) * Cylinder(r, depth)
        if ch > 0:
            tool = tool + (Pos(0, 0, -ch / 2.0) * Cone(r, r + ch, ch))
        tool = tool + (Pos(0, 0, 0.5) * Cylinder(r + ch, 1.0))
        tip_d = None
        if fit_name == "press" and n:
            tip_d = d if installed else d + MAGNET_CRUSH["tip"]
            prot = r - tip_d / 2.0
            rw = MAGNET_CRUSH["rib_w"]
            # Each rib: a block from inside the wall out to the tip radius, the pocket's full depth under the
            # chamfer; it stays MATERIAL (subtracted from the cutter).
            rib_len = depth - ch
            rib = Pos(r - prot / 2.0 + 0.25, 0, -ch - rib_len / 2.0) * Box(prot + 0.5, rw, rib_len)
            for k in range(n):
                tool = tool - (Rot(Z=360.0 * k / n + 45.0) * rib)
        floor_t = None
        if back is not None:
            b = float(back)
            floor_t = b - depth
            if floor_t < 0.8 - 1e-9:
                raise SelectionError(f"magnet_mount():{ctx} a {b:g} mm part under a {depth:g} mm pocket leaves "
                                     f"{floor_t:.2f} mm of floor (need >= 0.8): thicken it to {depth + 0.8:g} mm.")
            if do_eject:
                L = b - depth + 1.5
                tool = tool + (Pos(0, 0, -depth + 0.5 - L / 2.0) * Cylinder(ed / 2.0, L))
        spec = Spec("magnet_mount", {
            "magnet_d": d, "magnet_t": t, "style": "blind", "fit": fit_name, "clearance": c, "bore_d": 2.0 * r,
            "ribs": n if fit_name == "press" else 0, "rib_tip_d": tip_d, "depth": depth, "floor_z": -depth,
            "floor_t": floor_t, "mouth_d": 2.0 * (r + ch), "eject": do_eject, "eject_d": ed if do_eject else None,
            "back": None if back is None else float(back), "part": part,
        })
        return tool, spec

    # style == "side"
    c = 0.3 if clearance is None else float(clearance)
    if c < 0.1:
        raise SelectionError(f"magnet_mount():{ctx} a side seat needs clearance >= 0.1 for the magnet to slide in.")
    sk = max(0.0, float(skin))
    pn = max(0.0, float(pinch))
    if pn >= 0.25 * d:
        raise SelectionError(f"magnet_mount():{ctx} pinch {pn:g} is too much for a Ø{d:g} magnet (keep < {0.25 * d:g}).")
    r = (d + c) / 2.0
    hgt = t + 0.2
    z1 = -sk
    z0 = z1 - hgt
    zt = z1 + (1.0 if sk <= 0 else 0.0)              # skin 0: open the seat and slot at the surface
    sl = d if slot_len is None else float(slot_len)
    if sl < r + 1.0:
        raise SelectionError(f"magnet_mount():{ctx} slot_len {sl:g} ends inside the seat: the side face must be at "
                             f"least {r + 1.0:g} mm from the seat centre.")
    zc = (z0 + zt) / 2.0
    hz = zt - z0
    tool = Pos(0, 0, zc) * Cylinder(r, hz)
    tool = tool + Pos((sl + 1.0) / 2.0, 0, zc) * Box(sl + 1.0, 2.0 * r, hz)
    neck = None
    if pn > 0:
        rb = 1.0
        prot = (c + pn) / 2.0
        # Bumps at the slot's mouth into the seat: far enough out that the seated magnet clears them.
        xb = math.sqrt(max(0.0, (d / 2.0) ** 2 - ((d - pn) / 2.0) ** 2)) + 0.6
        for s in (1.0, -1.0):
            tool = tool - Pos(xb, s * (r + rb - prot), zc) * Cylinder(rb, hz + 2.0)
        neck = d - pn
    if do_eject:
        b = float(back)
        if b < r + 0.8:
            raise SelectionError(f"magnet_mount():{ctx} back {b:g} puts the -X face inside the seat (need >= {r + 0.8:g}).")
        L = b - r + 1.5
        tool = tool + Pos(-r + 0.5 - L / 2.0, 0, z0 + hgt / 2.0) * Rot(Y=90) * Cylinder(ed / 2.0, L)
    spec = Spec("magnet_mount", {
        "magnet_d": d, "magnet_t": t, "style": "side", "fit": "slide", "clearance": c, "bore_d": 2.0 * r, "ribs": 0,
        "rib_tip_d": None, "depth": sk + hgt, "floor_z": z0, "top_z": z1, "skin": sk, "height": hgt,
        "slot_len": sl, "slot_w": 2.0 * r, "pinch": pn, "neck_w": neck, "eject": do_eject,
        "eject_d": ed if do_eject else None, "back": None if back is None else float(back), "part": part,
    })
    return tool, spec
# ---- components/fits/pin-and-bore.py ----


from build123d import Axis, GeomType, chamfer


def pin_and_bore(diameter, length, *, fit="running", clearance=None, through=2.0, lead_in=None, label=None):
    """Matched PIN + BORE-cutter along local +Z, sized so the pin fits the bore — a pivot
    pin / axle / dowel in a THROUGH bore, or a locating peg in a BLIND socket (registering /
    stacking parts).

    Returns ``(pin, bore, spec)``:
      - ``pin``  = ``Cylinder(diameter/2, length)`` — add it to one body.
      - ``bore`` = ``Cylinder((diameter + clr)/2, length + 2*overshoot)`` — ``safe_cut`` it
        from the other body. ``clr = fit_clearance(fit, clearance)`` (diametral, FDM-tuned):
        "running" (default, 0.30) turns / slides freely; "snug" (0.10) locates, hand-assembled,
        no slop; "loose" 0.60, "fixed" 0.00, "press" -0.04 (never turns).
      - ``through`` = the overshoot (mm) at EACH end. Default 2.0: a through bore that cuts
        clean through the part. ``through=None`` = a BLIND socket: 0.25 each end, so with pin
        and socket on the SAME centre point the socket cuts clean through the mating face and
        stops 0.25 past the pin tip — the pin seats on the mating FACES, not the hole bottom.
      - ``spec`` = pin_r, bore_r (the radius a selector needs), clearance, fit, length,
        blind, bore_length, bore_z, lead_in.
    Both cylinders are CENTRED on the origin (z = ±length/2; the bore ±(length/2 + overshoot)):
    move both to the same centre point — ``stand_on(pin, seam)`` with
    ``stand_on(bore, seam - overshoot)``, or ``Pos(0, 0, seam + length/2) * each`` — so the
    bore overshoots both pin ends equally. The lead-in chamfer is on the +Z end, so a pin
    pointing DOWN is ``pin.rotate(Axis.X, 180)`` first.

    Pivot: place the pin and the bore at the SAME axis (each in its own body's local frame);
    for a one-piece axle shared by two parts, give the rotating part a "running" bore and the
    fixed part a "press" bore. Locating peg: ``pin_and_bore(d, h, fit="snug", through=None)``.
    As a slide DETENT (a peg riding over a rim into a dimple) make the peg stand taller than
    the slide's vertical play (``dovetail_pair`` spec.play) by the bite you want, ~0.3 mm for
    a click on a 4 mm lid. ``lead_in`` = chamfer (mm) on the pin tip for easy insertion
    (capped below the pin radius; if it cannot apply you get a ``lead-in-skipped`` warning,
    never a silent sharp tip).
    """
    from build123d import Cylinder
    if diameter <= 0 or length <= 0:
        raise SelectionError(f"pin_and_bore():{_label_context(label)} diameter and length must be > 0.")
    if through is not None and through < 0:
        raise SelectionError(f"pin_and_bore():{_label_context(label)} through must be >= 0 mm "
                             "(or None for a blind socket).")
    blind = through is None
    over = 0.25 if blind else float(through)
    clr = fit_clearance(fit, clearance)
    pin = Cylinder(diameter / 2.0, length)
    if lead_in:
        try:
            tip = pin.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z)[-1]
            pin = chamfer(tip, min(float(lead_in), diameter / 2.0 - 1e-3))
        except Exception:
            _note("lead-in-skipped", f"pin_and_bore{_label_context(label)}: the {float(lead_in):g} mm lead-in chamfer "
                  "did not apply (the pin tip is sharp); lower lead_in below the pin radius.", label)
    bore_length = length + 2.0 * over
    bore = Cylinder((diameter + clr) / 2.0, bore_length)
    spec = Spec("pin_and_bore", {"pin_r": diameter / 2.0, "bore_r": (diameter + clr) / 2.0, "clearance": clr,
                                 "fit": fit if clearance is None else "custom", "length": length,
                                 "blind": blind, "bore_length": bore_length,
                                 "bore_z": (-bore_length / 2.0, bore_length / 2.0),
                                 "lead_in": float(lead_in) if lead_in else 0.0})
    return pin, bore, spec

_GEAR_ADDENDUM = 1.0      # ISO 53 profile A, in modules: tooth height above the pitch circle,
_GEAR_DEDENDUM = 1.25     # how deep the rack cuts below it,
_GEAR_TIP_RADIUS = 0.38   # and the radius on the rack's tips (a full round where 0.38 leaves no land)
_GEAR_MIN_RIM = 1.0       # mm of material kept between the bore and the tooth roots


def _gear_inv(a):
    return math.tan(a) - a


def _gear_tooth(module, teeth, pressure_angle, backlash, fillet_points=14, involute_points=12, samples=40):
    """One tooth as an ISO 53 rack rolled round the blank cuts it: the flank on the negative side of a tooth
    centred on +X, as (radius, angle, unit tangent) root to tip — the root fillet, then the exact involute — and
    the radii. ``land``: the angle of the first root point, or None where the rack tip is a full round."""
    alpha = math.radians(pressure_angle)
    tan_a, sin_a, cos_a = math.tan(alpha), math.sin(alpha), math.cos(alpha)
    pitch_r = module * teeth / 2.0
    base_r = pitch_r * cos_a
    tip_r = pitch_r + _GEAR_ADDENDUM * module
    depth = _GEAR_DEDENDUM * module
    root_r = pitch_r - depth
    # half the tooth's thickness at the pitch circle, as an angle, less this gear's half of its own backlash
    half_tooth = math.pi / (2.0 * teeth) - (backlash / 2.0) / pitch_r

    def involute_angle(rho):
        return _gear_inv(math.acos(min(1.0, base_r / rho))) - half_tooth - _gear_inv(alpha)

    # The cutter in rack coordinates: u along the pitch line, v the depth below it. The cutter tooth centred on
    # u = -pitch/2 cuts this flank; it fills a gear space, so it is half a pitch plus the backlash wide.
    half_width = math.pi * module / 4.0 + backlash / 2.0
    tip_rad = _GEAR_TIP_RADIUS * module
    fillet_u = half_width - (depth - tip_rad) * tan_a - tip_rad / cos_a
    if fillet_u < 0.02 * module:
        tip_rad = (half_width - depth * tan_a) / (1.0 / cos_a - tan_a)
        fillet_u = 0.0
    fillet_v = depth - tip_rad
    flank_end_v = fillet_v + tip_rad * sin_a
    cutter_u = -math.pi * module / 2.0

    def cutter_edge(s):
        # s in 0..1 the straight flank from the pitch line down, 1..2 the tip fillet, 2..3 half the tip land
        if s <= 1.0:
            v = flank_end_v * s
            return cutter_u + half_width - v * tan_a, v
        if s <= 2.0:
            b = alpha + (math.pi / 2.0 - alpha) * (s - 1.0)
            return cutter_u + fillet_u + tip_rad * math.cos(b), fillet_v + tip_rad * math.sin(b)
        return cutter_u + fillet_u * (3.0 - s), depth

    def reach(s, rho, sign):
        # where cutter-edge point s passes radius rho while the rack rolls: (gear-frame angle, roll angle)
        u, v = cutter_edge(s)
        d = pitch_r - v
        if rho < d:
            return -10.0, 0.0
        w = sign * math.sqrt(rho * rho - d * d)
        roll = (w - u) / pitch_r
        return math.atan2(w, d) - roll, roll

    def cut(rho):
        # how far toward the tooth the rolling cutter cuts at radius rho, and at what roll: sampled over its
        # edge, then refined by golden section
        n = 3 * samples
        best, best_s, best_sign = (-10.0, 0.0), 0.0, 1.0
        for i in range(n + 1):
            for sign in (1.0, -1.0):
                a = reach(3.0 * i / n, rho, sign)
                if a[0] > best[0]:
                    best, best_s, best_sign = a, 3.0 * i / n, sign
        lo, hi = max(0.0, best_s - 3.0 / n), min(3.0, best_s + 3.0 / n)
        for _ in range(40):
            m1 = hi - (hi - lo) * 0.6180339887
            m2 = lo + (hi - lo) * 0.6180339887
            if reach(m1, rho, best_sign)[0] < reach(m2, rho, best_sign)[0]:
                lo = m1
            else:
                hi = m2
        final = reach((lo + hi) / 2.0, rho, best_sign)
        return final if final[0] > best[0] else best

    # The rack's straight flank makes the involute down to where its contact runs off its lower end; the tip
    # fillet cuts the rest. Past the base circle's tangent point the fillet cuts into the involute too (undercut),
    # and the involute starts where the cutter stops beating it.
    run_off = pitch_r * sin_a - flank_end_v / sin_a
    if run_off > 0.0:
        form_r = math.sqrt(base_r * base_r + run_off * run_off)
    else:
        lo, hi = base_r, tip_r
        for _ in range(32):
            mid = (lo + hi) / 2.0
            if cut(mid)[0] > involute_angle(mid) + 1.0e-9:
                lo = mid
            else:
                hi = mid
        form_r = hi

    def involute_tangent(rho):
        ang = involute_angle(rho)
        slope = math.sqrt(max(0.0, (rho / base_r) ** 2 - 1.0))
        n = math.sqrt(1.0 + slope * slope)
        return ((math.cos(ang) - slope * math.sin(ang)) / n, (math.sin(ang) + slope * math.cos(ang)) / n)

    def fillet_tangent(rho, ang, roll):
        # the cut curve's normal passes through the pitch point (the law of gearing)
        x, y = rho * math.cos(ang), rho * math.sin(ang)
        nx, ny = x - pitch_r * math.cos(roll), y + pitch_r * math.sin(roll)
        n = math.sqrt(nx * nx + ny * ny)
        tx, ty = -ny / n, nx / n
        radial = (tx * x + ty * y) / rho
        if radial < -1.0e-12 or (radial <= 1.0e-12 and ty * math.cos(ang) - tx * math.sin(ang) < 0.0):
            tx, ty = -tx, -ty
        return (tx, ty)

    # Every point carries its exact tangent: end tangents alone let the spline overshoot. The first point is exact,
    # not searched, so neighbouring teeth's fillets meet there to the last bit.
    root_gap = (cutter_u + fillet_u) / pitch_r
    fillet = [(root_r, root_gap, (-math.sin(root_gap), math.cos(root_gap)))]
    for k in range(1, fillet_points):
        rho = root_r + (form_r - root_r) * (k / fillet_points) ** 2
        ang, roll = cut(rho)
        fillet.append((rho, ang, fillet_tangent(rho, ang, roll)))
    join_angle = involute_angle(form_r)
    join_t = involute_tangent(form_r)
    if run_off <= 0.0:
        join_t = fillet_tangent(form_r, join_angle, cut(form_r * (1.0 - 1.0e-9))[1])
    fillet.append((form_r, join_angle, join_t))
    roll_join = math.sqrt(max(0.0, (form_r / base_r) ** 2 - 1.0))
    roll_tip = math.sqrt((tip_r / base_r) ** 2 - 1.0)
    flank = []
    for k in range(involute_points + 1):
        t = roll_join + (roll_tip - roll_join) * k / involute_points
        rho = form_r if k == 0 else tip_r if k == involute_points else base_r * math.sqrt(1.0 + t * t)
        flank.append((rho, involute_angle(rho), involute_tangent(rho)))
    return {
        "fillet": fillet, "flank": flank, "land": root_gap if fillet_u > 0.0 else None,
        "pitch_r": pitch_r, "base_r": base_r, "tip_r": tip_r, "root_r": root_r, "form_r": form_r,
        "tip_angle": involute_angle(tip_r), "undercut": run_off <= 0.0,
    }


def spur_gear(module, teeth, width, *, bore=0.0, pressure_angle=20.0, backlash=0.1, label=None):
    """Involute SPUR GEAR that meshes when printed. Returns ``(gear, spec)``.
    Two gears of the same ``module`` and ``pressure_angle`` mesh at centre distance
    ``module * (teeth_a + teeth_b) / 2``; ``gear_mesh(spec_a, spec_b)`` gives the second one's place, turned so
    its spaces meet the first one's teeth. Do not draw teeth by hand: trapezoid or straight-flank teeth jam.
    Frame: axis on Z, bottom face on z=0, ``width`` mm tall, a tooth centred on +X.
    The tooth is the one a standard rack (ISO 53 profile A) cuts: exact involute flanks, a root fillet, and
    under about 17 teeth at 20 degrees the undercut a small pinion needs to clear its mate's tips.
    ``backlash`` = mm taken off each tooth's thickness at the pitch circle, so a pair of defaults has 0.2 mm of
    play between its flanks; raise it to 0.2 for a printer that prints fat. Do not also open the centre distance.
    ``bore`` = the round hole through the axis as cut (0 = none): add the shaft's clearance yourself. A D-shaft,
    a hex, a keyway, a hub or lightening holes are plain cuts and unions on ``gear``, inside ``spec.root_d``.
    ``spec``: module, teeth, pressure_angle, width, backlash, bore, pitch_d, tip_d (the outside diameter), root_d,
    base_d, form_d (the involute starts here), undercut, tip_land (mm across a tooth's tip: under one nozzle width
    it does not print, so raise ``module``), rim (material between the bore and the roots).
    Limits: 8 teeth and up, ``pressure_angle`` 14.5..25. Helical gears, racks and worm drives are in
    ``bd_warehouse.gear`` (HelicalGear, RackGear, WormGear), which leaves no backlash: open those pairs' distance.
    """
    from build123d import BuildLine, BuildSketch, Circle, Mode, Plane, Spline, ThreePointArc, extrude, make_face
    where = f"spur_gear():{_label_context(label)}"
    if module <= 0 or width <= 0:
        raise SelectionError(f"{where} module and width must be > 0.")
    if teeth != int(teeth) or teeth < 8:
        raise SelectionError(
            f"{where} teeth {teeth:g} must be a whole number >= 8. For the same size with more teeth, lower module: "
            "pitch diameter = module * teeth.")
    teeth = int(teeth)
    if not 14.5 <= pressure_angle <= 25:
        raise SelectionError(f"{where} pressure_angle {pressure_angle:g} must be 14.5..25 (20 is the standard one).")
    if not 0 <= backlash <= 0.3 * module:
        raise SelectionError(
            f"{where} backlash {backlash:g} must be 0..{0.3 * module:g} (0.3 * module): more leaves a thin, loose tooth.")
    tooth = _gear_tooth(float(module), teeth, float(pressure_angle), float(backlash))
    tip_land = -2.0 * tooth["tip_angle"] * tooth["tip_r"]
    if tip_land <= 0:
        raise SelectionError(f"{where} the teeth come to a point below the tip circle: lower pressure_angle or raise teeth.")
    root_r = tooth["root_r"]
    rim = root_r - bore / 2.0
    if bore < 0 or (bore and rim < _GEAR_MIN_RIM):
        raise SelectionError(
            f"{where} bore {bore:g} must be 0..{2.0 * (root_r - _GEAR_MIN_RIM):g}: the tooth roots are at diameter "
            f"{2.0 * root_r:g} and need {_GEAR_MIN_RIM:g} mm of rim. Raise module or teeth for a bigger shaft.")

    def at(rho, ang):
        return (rho * math.cos(ang), rho * math.sin(ang))

    def placed(curve, c, mirrored):
        # a flank carried onto the tooth at angle c; mirrored = its other side, which the outline runs tip to root
        pts, tans = [], []
        cs, sn = math.cos(c), math.sin(c)
        for rho, ang, (tx, ty) in (reversed(curve) if mirrored else curve):
            pts.append(at(rho, c - ang if mirrored else c + ang))
            tx = -tx if mirrored else tx
            tans.append((tx * cs - ty * sn, tx * sn + ty * cs))
        return pts, tans

    pitch_angle = 2.0 * math.pi / teeth
    tip_r, tip_angle, land = tooth["tip_r"], tooth["tip_angle"], tooth["land"]
    with BuildSketch(Plane.XY) as profile:
        with BuildLine():
            for k in range(teeth):
                c = k * pitch_angle
                if land is not None:
                    ThreePointArc(at(root_r, c - pitch_angle - land), at(root_r, c - pitch_angle / 2.0), at(root_r, c + land))
                for curve in (tooth["fillet"], tooth["flank"]):
                    pts, tans = placed(curve, c, False)
                    Spline(pts, tangents=tans)
                ThreePointArc(at(tip_r, c + tip_angle), at(tip_r, c), at(tip_r, c - tip_angle))
                for curve in (tooth["flank"], tooth["fillet"]):
                    pts, tans = placed(curve, c, True)
                    Spline(pts, tangents=tans)
        make_face()
        if bore:
            Circle(bore / 2.0, mode=Mode.SUBTRACT)
    gear = extrude(profile.sketch, amount=width)
    spec = Spec("spur_gear", {
        "module": module, "teeth": teeth, "pressure_angle": pressure_angle, "width": width, "backlash": backlash,
        "bore": bore, "pitch_d": 2.0 * tooth["pitch_r"], "tip_d": 2.0 * tip_r, "root_d": 2.0 * root_r,
        "base_d": 2.0 * tooth["base_r"], "form_d": 2.0 * tooth["form_r"], "undercut": tooth["undercut"],
        "tip_land": tip_land, "rim": rim,
    })
    return gear, spec


def gear_mesh(a, b, *, angle=0.0, turn=0.0, label=None):
    """WHERE gear ``b`` goes to mesh with gear ``a`` (their ``spur_gear`` specs). Returns ``(place, spec)``:
    ``wheel.moved(place)`` stands beside ``a`` at the right distance with its spaces on ``a``'s teeth.
    Frame: ``a`` on the origin as ``spur_gear`` made it, turned ``turn`` degrees about Z (move it by
    ``Rot(0, 0, turn)`` yourself). ``angle`` = the direction from ``a``'s axis to ``b``'s, degrees from +X.
    For a train, go on from b: its own turn is ``spec.turn`` and its axis ``spec.center``, so the next gear is
    ``Pos(*spec.center) * gear_mesh(b, c, angle=..., turn=spec.turn)[0]``.
    ``spec``: distance (between the axes: put the shafts here), center (b's axis as (x, y, 0)), turn (b's angle
    about Z), ratio (teeth_b / teeth_a: b turns this many times slower, the other way), contact_ratio (teeth in
    contact on average: 1.2 and up runs smoothly).
    Refused: gears that cannot mesh (another module or pressure angle), and a pair whose contact_ratio is under 1,
    where one tooth lets go before the next takes over (two small undercut pinions).
    """
    from build123d import Pos, Rot
    where = f"gear_mesh():{_label_context(label)}"
    for key in ("module", "pressure_angle"):
        if abs(a.get(key) - b.get(key)) > 1e-9:
            raise SelectionError(f"{where} {key} {a.get(key):g} and {b.get(key):g} do not mesh: both gears need the same {key}.")
    alpha = math.radians(a.pressure_angle)
    distance = (a.pitch_d + b.pitch_d) / 2.0

    def path(tip, root):
        # Contact along the line of action from the pitch point to where `tip`'s tip meets `root`'s flank — or to
        # where that flank's involute ends, when an undercut has eaten it sooner.
        to_tip = math.sqrt(tip.tip_d ** 2 - tip.base_d ** 2) / 2.0 - tip.pitch_d / 2.0 * math.sin(alpha)
        to_form = root.pitch_d / 2.0 * math.sin(alpha) - math.sqrt(max(0.0, root.form_d ** 2 - root.base_d ** 2)) / 2.0
        return min(to_tip, to_form)

    contact_ratio = (path(a, b) + path(b, a)) / (math.pi * a.module * math.cos(alpha))
    if contact_ratio < 1.0:
        raise SelectionError(
            f"{where} {a.teeth} and {b.teeth} teeth have a contact ratio of {contact_ratio:.2f}: one tooth lets go before "
            "the next takes over, so the pair skips. Give the smaller gear more teeth (12 or more), with a smaller "
            "module if the size is fixed" + (", or cut both gears at pressure_angle=25, where small pinions keep "
            "more of their flank." if a.pressure_angle < 25 else "."))
    beta = math.radians(angle)
    center = (distance * math.cos(beta), distance * math.sin(beta), 0.0)
    ratio = b.teeth / a.teeth
    # a's tooth on the line of centres meets b's space; from there b turns back by the tooth ratio
    b_turn = (angle + 180.0 + 180.0 / b.teeth - (turn - angle) / ratio) % 360.0
    spec = Spec("gear_mesh", {
        "distance": distance, "center": center, "turn": b_turn, "ratio": ratio, "contact_ratio": contact_ratio,
    })
    return Pos(*center) * Rot(0, 0, b_turn), spec


# ---- components/hinges/circular-hinge.py ----
# Reference (geometry only, no code or files taken): Slant 3D's living-hinge video
# https://www.youtube.com/watch?v=TiEyFle6lTM, as pictured in Hackaday "Hinges Live Inside 3D Prints"
# (2023-05-01, https://hackaday.com/2023/05/01/hinges-live-inside-3d-prints/, lead photo
# living-hinge-main.png, right-hand part): the "longer circular-shaped living hinge" — a thin-walled
# ring, open only where it joins the two arms, the arms leaving it along its outside; printed with
# the ring in the layer plane. The photo shows it printed CLOSED (a clip: both arms on one side);
# here it is the same ring opened flat into the shared hinge frame, and folding it back closes it.


import math


def _circ_half_plane(cy, cz, my, mz, xl):
    """{p : (p - c) . m >= 0} in the YZ plane, as a big box (m a unit normal)."""
    from build123d import Box, Pos, Rotation
    big = 1000.0
    psi = math.degrees(math.atan2(-my, mz))
    return Pos(0, cy + my * big / 2.0, cz + mz * big / 2.0) * Rotation(psi, 0, 0) * Box(xl, 2.0 * big, big)


def _circ_ring(R, t, T, beta, rf):
    """Section of the C ring: centre height, outer/inner radii, root fillet centre y, free arc (rad)."""
    ro, ri = R + t / 2.0, R - t / 2.0
    zc = T + ri * math.cos(beta)
    yc = math.sqrt(max(0.0, (ro + rf) ** 2 - (T + rf - zc) ** 2))
    alpha = math.acos(max(-1.0, min(1.0, (zc - T - rf) / (ro + rf))))
    return zc, ro, ri, yc, 2.0 * math.pi - 2.0 * max(alpha, beta)


def circular_hinge(length, *, thickness=3.0, strip=0.8, radius=None, fold=90.0, material="PLA", max_strain=None,
                   land=4.0, reach=None, label=None):
    """CIRCULAR living hinge, Slant 3D's ring hinge: the thin crease opened out into
    a thin-walled RING standing over the fold, open only at the bottom where its two ends join the
    lands — the fold is spread over the ring's whole free arc instead of a few mm of web, so it
    lives in PLA, and it springs back to the shape it was printed in. Returns ``(hinge, spec)`` —
    ONE solid, in the frame every hinge under catalog/components/hinges shares:

      - fold line along +X (``length`` long, centred on x=0) at y=0; part A's side is -Y, part
        B's +Y; the LANDS lie on z=0, ``thickness`` thick (z = 0..thickness);
      - the RING: centreline radius ``spec.radius``, wall ``strip``, centred over the fold at
        (y=0, ``spec.axis_z``), top at ``spec.top_z``; it is a C whose OPENING (``fold`` degrees,
        at the bottom) sits between the land tips — its ends are radial cuts resting on the
        lands' inner top corners — with a quarter-round fillet where each land's top meets it;
        the gap between the land tips under the opening is open to the bed;
      - a LAND each side from |y| = ``spec.min_panel_offset`` out to ``spec.reach`` (=
        min_panel_offset + ``land``, or ``reach=``); the lands touch only through the ring.
        ``safe_union`` panel A onto the -Y land and panel B onto the +Y one (overlap >= 2 mm,
        never inside min_panel_offset); one part, ONE Body.
    Folding UNDERSIDES TOGETHER (the ring outside the bend) curls the ring tighter: its opening
    closes, and at ``fold`` its two ends meet — a hard stop, the clip the reference is printed as
    (the ring at the end of two parallel arms). Folding the other way opens the ring flatter, up to
    about ``fold`` before the lands' tops reach its sides. Either way the strain is
    ``strip * angle / (2 * spec.flex_len)``, flex_len the free arc (``spec.arc`` degrees, the ring
    outside the opening and the fillets) times the radius. ``radius=None`` picks the smallest
    radius (0.5 mm steps) that keeps ``fold`` inside ``flex_strain(material)``; a given radius
    over budget is refused with the radius that fits. Released, it springs back to the printed
    pose — the open one; a clip that must grip needs its jaws to meet before the stop.
    Printing: ON ITS SIDE — an end face (x = ±length/2) on the bed, so the ring lies in the layer
    plane and bends ALONG the layer lines (as the reference does; laid flat its crown is a ceiling).
    ``spec``: kind="living", material, max_strain, strain (at ``fold``), fold, stop, radius,
    strip, arc, flex_len, top_z, thickness, length, reach, min_panel_offset, axis_y, axis_z (the
    ring's centre), print="on_side".
    """
    from build123d import Box, Cylinder, Pos, Rotation
    ctx = _label_context(label)
    L, T, t = float(length), float(thickness), float(strip)
    if L <= 0 or T <= 0 or t <= 0 or float(land) <= 0:
        raise SelectionError(f"circular_hinge():{ctx} length, thickness, strip and land must be > 0.")
    th_deg = float(fold)
    if not 10 <= th_deg <= 180:
        raise SelectionError(f"circular_hinge():{ctx} fold must be in [10, 180] degrees, got {th_deg:g}.")
    th = math.radians(th_deg)
    beta = th / 2.0
    eps = flex_strain(material, max_strain)
    rf = min(1.0, t)
    floor_r = max(t / 2.0 + 1.0, (PRINT_GAP / (2.0 * math.sin(beta))) + t / 2.0)

    def strain_at(r):
        return t * th / (2.0 * _circ_ring(r, t, T, beta, rf)[4] * r)

    need = math.ceil(floor_r * 2.0 - 1e-9) / 2.0
    while strain_at(need) > eps + 1e-12:
        need += 0.5
    if radius is None:
        R = need
    else:
        R = float(radius)
        if R < floor_r - 1e-9:
            raise SelectionError(f"circular_hinge():{ctx} radius {R:g} leaves no opening inside a {t:g} mm strip "
                                 f"(need >= {floor_r:g}).")
        if strain_at(R) > eps + 1e-9:
            raise SelectionError(
                f"circular_hinge():{ctx} a radius-{R:g} ring folded {th_deg:g} deg strains "
                f"{100 * strain_at(R):.1f}% (limit {100 * eps:g}% for {material}): it cracks. "
                f"Use radius >= {need:.1f}, a thinner strip, or fold less.")
    zc, ro, ri, yc, arc = _circ_ring(R, t, T, beta, rf)
    strain = t * th / (2.0 * arc * R)
    off = yc
    rr = off + float(land) if reach is None else float(reach)
    if rr < off + 2.0 - 1e-9:
        raise SelectionError(f"circular_hinge():{ctx} reach {rr:g} leaves under 2 mm of land past {off:.2f} mm.")

    X = L + 2.0

    def block(y0, y1, z0, z1, xl=L):
        return Pos(0, (y0 + y1) / 2.0, (z0 + z1) / 2.0) * Box(xl, y1 - y0, z1 - z0)

    def rod(y, z, r, xl=L):
        return Pos(0, y, z) * Rotation(0, 90, 0) * Cylinder(r, xl)

    sb, cb = math.sin(beta), math.cos(beta)
    opening = (_circ_half_plane(0.0, zc, -cb, -sb, X + 2.0) & _circ_half_plane(0.0, zc, cb, -sb, X + 2.0))
    hinge = rod(0.0, zc, ro) - opening
    tip = ri * sb
    for s in (-1.0, 1.0):
        y0, y1 = (tip, rr) if s > 0 else (-rr, -tip)
        hinge = hinge + block(y0, y1, 0.0, T)
        f0, f1 = (yc * ro / (ro + rf) - 0.01, yc) if s > 0 else (-yc, -yc * ro / (ro + rf) + 0.01)
        hinge = hinge + (block(f0, f1, T - 0.01, T + rf) - rod(s * yc, T + rf, rf, X))
    hinge = hinge - rod(0.0, zc, ri, X)
    spec = Spec("circular_hinge", {
        "kind": "living", "material": str(material).upper(), "max_strain": eps, "strain": strain,
        "fold": th_deg, "stop": th_deg, "radius": R, "strip": t, "arc": math.degrees(arc), "flex_len": arc * R,
        "top_z": zc + ro, "thickness": T, "length": L, "reach": rr, "min_panel_offset": off, "axis_y": 0.0,
        "axis_z": zc, "print": "on_side",
    })
    return hinge, spec
# ---- components/hinges/flap-hinge.py ----
# Reference (geometry and dimensions only, no code taken): Protolabs Network (Hubs) knowledge base,
# "How to design living hinges for 3D printing" —
# https://www.hubs.com/knowledge-base/how-design-living-hinges-3d-printing/ — figure "Geometry FDM":
# the section of an FDM-printed (PLA) living hinge that lasted 25 cycles: a strap flush with the
# rigid parts' face, thinned to 0.60 by a dip of R1.80 blended into that face with R3.50, spanning a
# 7.00 gap whose corners are R1.50; printed so the hinge WIDTH builds up layer by layer (vertical).


import math

_FLAP_SPAN = 7.0          # gap between the lands (reference)
_FLAP_DIP = 1.8           # dip radius at the thinnest point (reference)
_FLAP_BLEND = 3.5 / 1.8   # blend radius / dip radius (reference R3.50 / R1.80)
_FLAP_ROOT = 1.5          # gap corner radius (reference)
_FLAP_MARGIN = 0.4        # flat strap left each side of the dip inside the gap (reference: 7.0 - 2 * 3.1)


def _flap_dip(strap, web, dip):
    """The dip's section: (blend radius, depth, footprint half-width, tangent y, tangent z)."""
    rb, d = dip * _FLAP_BLEND, strap - web
    yb = math.sqrt((dip + rb) ** 2 - (rb + dip - d) ** 2)
    k = dip / (dip + rb)
    return rb, d, yb, k * yb, (d - dip) + k * (rb - (d - dip))


def _flap_flex(strap, web, dip, span):
    """Effective bending length of the dipped strap over the gap: integral of (web / h(y))**3 —
    bent by a moment, curvature goes as 1/h**3, so the web strains web * angle / (2 * this)."""
    rb, d, yb, yt, zt = _flap_dip(strap, web, dip)
    n, half, tot = 240, span / 2.0, 0.0
    for i in range(n):
        y = abs(-half + (i + 0.5) * span / n)
        if y <= yt:
            g = (d - dip) + math.sqrt(max(0.0, dip * dip - y * y))
        elif y <= yb:
            g = rb - math.sqrt(max(0.0, rb * rb - (y - yb) ** 2))
        else:
            g = 0.0
        tot += (web / (strap - g)) ** 3
    return tot * span / n


def _flap_span(strap, web, dip):
    yb = _flap_dip(strap, web, dip)[2]
    return max(_FLAP_SPAN, math.ceil((2.0 * yb + 2.0 * _FLAP_MARGIN) * 10.0 - 1e-9) / 10.0)


def flap_hinge(length, *, thickness=4.0, strap=1.4, web=0.6, dip=None, fold=180.0, material="PP",
               max_strain=None, land=4.0, reach=None, label=None):
    """THIN-FLAP living hinge, the FDM flat hinge of the Hubs design guide: a STRAP
    flush with the panels' face, thinned to ``web`` at the fold by a round DIP, spanning a gap
    between two thick lands whose corners are rounded. Smallest and cheapest of the hinges — and
    the whole fold lands on a few mm round the dip, so it lives only in a material that yields
    instead of cracking (PP, TPU). For PLA spread the fold out: ``circular_hinge``,
    ``toothed_hinge``, ``slatted_hinge``. Returns ``(hinge, spec)`` — ONE solid, in the frame every
    hinge under catalog/components/hinges shares:

      - fold line along +X (``length`` long, centred on x=0) at y=0; part A's side is -Y, part
        B's +Y; the LANDS lie on z=0, ``thickness`` thick (z = 0..thickness);
      - the STRAP is the bottom skin, z = 0..``strap``, flush with the lands' undersides; the DIP is
        cut up into it from z=0 at y=0: radius ``spec.dip`` at the top (leaving ``web``), blended
        into the underside with radius ``spec.blend`` (the reference's R1.8 / R3.5 ratio);
      - the GAP between the lands is ``spec.span`` wide (|y| < span/2, above the strap), its two
        floor corners rounded R1.5;
      - a LAND each side, full ``thickness``, from |y| = ``spec.min_panel_offset`` (= span/2) out
        to ``spec.reach`` (= min_panel_offset + ``land``; or pass ``reach=`` like ``pip_hinge``).
        ``safe_union`` panel A onto the -Y land and panel B onto the +Y one (overlap >= 2 mm,
        panels at the same thickness, never inside min_panel_offset) — a living hinge is one
        part: put the whole thing in ONE Body.
    Folding. Bent by a moment the strap curves as 1/h**3, so the web strains
    ``web * angle / (2 * spec.flex_len)``, ``flex_len`` the strap's effective length (integral of
    (web/h)**3 over the gap). The reference's dip (R1.8 at web 0.6) is ``dip=None``'s floor; it
    grows the dip (the blend with it, and the gap past 7 mm when the dip outgrows it) until
    ``fold`` degrees fit ``flex_strain(material)`` (``max_strain`` overrides) — the reference itself
    is good for about 90 deg in PP by this budget. A given ``dip`` over budget is refused with the
    radius that fits, and so is a budget that needs a gap over 21 mm (3x the reference: no longer
    a flap). Fold it DIP-INSIDE (the panels' undersides close onto each other): nothing collides,
    any angle to 180. The other way the lands' gap faces meet at ``spec.fold_up_max`` degrees.
    A LID ON A BOX (the reference's own use): the underside here is the rims' face — box and lid
    printed rims down on z=0 (a box upside down), the lands their back walls; closing folds the
    rims onto each other, dip inside.
    Printing: ON ITS SIDE — an end face (x = ±length/2) on the bed, as the reference says: the
    hinge's width builds up layer by layer, each layer one strand across the fold; flat on the bed
    the dip would be a ceiling over the plate.
    ``spec``: kind="living", material, max_strain, strain (at ``fold``), fold, fold_up_max, dip,
    blend, span, flex_len, web, strap, thickness, length, reach, min_panel_offset, axis_y, axis_z
    (mid-web), print="on_side".
    """
    from build123d import Box, Cylinder, Pos, Rotation
    ctx = _label_context(label)
    L, T, s, w = float(length), float(thickness), float(strap), float(web)
    if L <= 0 or T <= 0 or s <= 0 or w <= 0 or float(land) <= 0:
        raise SelectionError(f"flap_hinge():{ctx} length, thickness, strap, web and land must be > 0.")
    if not w < s - 0.2:
        raise SelectionError(f"flap_hinge():{ctx} web {w:g} leaves no dip in a {s:g} mm strap (need web <= {s - 0.2:g}).")
    if T < s + 0.5 - 1e-9:
        raise SelectionError(f"flap_hinge():{ctx} thickness {T:g} leaves under 0.5 mm of land above a {s:g} mm strap.")
    th_deg = float(fold)
    if not 0 < th_deg <= 180:
        raise SelectionError(f"flap_hinge():{ctx} fold must be in (0, 180] degrees, got {th_deg:g}.")
    th = math.radians(th_deg)
    eps = flex_strain(material, max_strain)

    def strain_at(r):
        return w * th / (2.0 * _flap_flex(s, w, r, _flap_span(s, w, r)))

    def fitting_dip():
        lo, hi = _FLAP_DIP, _FLAP_DIP
        while strain_at(hi) > eps:
            lo, hi = hi, hi * 2.0
            if _flap_span(s, w, hi) > 3.0 * _FLAP_SPAN and strain_at(hi) > eps:
                return None
        for _ in range(30):
            mid = (lo + hi) / 2.0
            if strain_at(mid) > eps:
                lo = mid
            else:
                hi = mid
        return max(_FLAP_DIP, math.ceil(hi * 10.0 - 1e-9) / 10.0)

    need = fitting_dip()
    if dip is None:
        if need is None or _flap_span(s, w, need) > 3.0 * _FLAP_SPAN:
            raise SelectionError(
                f"flap_hinge():{ctx} folding {th_deg:g} deg in {material} ({100 * eps:g}% strain) needs a dip "
                f"wider than a 21 mm gap — that is no longer a flap. Print it in PP/TPU, fold less, or spread "
                "the fold: circular_hinge / toothed_hinge / slatted_hinge.")
        rd = need
    else:
        rd = float(dip)
        if rd < (s - w) / 2.0:
            raise SelectionError(f"flap_hinge():{ctx} dip {rd:g} is too tight for a {s - w:g} mm deep dip.")
        if strain_at(rd) > eps + 1e-9:
            fit = f"Use dip >= {need:.1f}, a thinner web, or fold less." if need is not None else "Fold less or use PP/TPU."
            raise SelectionError(
                f"flap_hinge():{ctx} a radius-{rd:g} dip folded {th_deg:g} deg strains the web "
                f"{100 * strain_at(rd):.1f}% (limit {100 * eps:g}% for {material}): it cracks. {fit}")
    span = _flap_span(s, w, rd)
    flex = _flap_flex(s, w, rd, span)
    strain = w * th / (2.0 * flex)
    rb, d, yb, yt, zt = _flap_dip(s, w, rd)
    rf = min(_FLAP_ROOT, T - s)
    off = span / 2.0
    rr = off + float(land) if reach is None else float(reach)
    if rr < off + 2.0 - 1e-9:
        raise SelectionError(f"flap_hinge():{ctx} reach {rr:g} leaves under 2 mm of land past {off:.2f} mm.")

    X = L + 2.0

    def block(y0, y1, z0, z1, xl=L):
        return Pos(0, (y0 + y1) / 2.0, (z0 + z1) / 2.0) * Box(xl, y1 - y0, z1 - z0)

    def rod(y, z, r):
        return Pos(0, y, z) * Rotation(0, 90, 0) * Cylinder(r, X)

    def span_y(a, b):
        return (a, b) if a < b else (b, a)

    hinge = block(-rr, rr, 0.0, s)
    for sg in (-1.0, 1.0):
        y0, y1 = span_y(sg * off, sg * rr)
        hinge = hinge + block(y0, y1, 0.0, T)
        c = sg * (off - rf)
        y0, y1 = span_y(c, sg * off)
        hinge = hinge + (block(y0, y1, s - 0.01, s + rf) - rod(c, s + rf, rf))
    cavity = block(-yt, yt, -1.0, s, X) & rod(0.0, d - rd, rd)
    if d - rd > -0.99:
        cavity = cavity + block(-yt, yt, -1.0, d - rd, X)
    for sg in (-1.0, 1.0):
        y0, y1 = span_y(sg * yt, sg * yb)
        cavity = cavity + (block(y0, y1, -1.0, zt, X) - rod(sg * yb, rb, rb))
    hinge = hinge - cavity
    up = math.degrees(2.0 * math.atan(off / max(1e-6, T - (s - w / 2.0))))
    spec = Spec("flap_hinge", {
        "kind": "living", "material": str(material).upper(), "max_strain": eps,
        "strain": strain, "fold": th_deg, "fold_up_max": min(180.0, up), "dip": rd, "blend": rb,
        "span": span, "flex_len": flex, "web": w, "strap": s, "thickness": T, "length": L, "reach": rr,
        "min_panel_offset": off, "axis_y": 0.0, "axis_z": s - w / 2.0, "print": "on_side",
    })
    return hinge, spec
# ---- components/hinges/living-hinge-strip.py ----
# The bending model is flap_hinge's: under a moment a strip of thickness h(y) curves as 1/h**3, so the fold
# shares itself among the thin webs and the thinnest one strains web * angle / (2 * flex_len), flex_len the
# integral of (web / h(y))**3 across the whole bending zone. Grooves give that integral N times over.


import math


def _groove_flex(web, slot, corner, n=160):
    """Effective bending length of one groove: integral of (web / h(y))**3 over its width — the flat floor
    counts in full, the two round corners a little."""
    flat = slot / 2.0 - corner
    tot = 0.0
    for i in range(n):
        y = (i + 0.5) * (slot / 2.0) / n
        if y <= flat:
            h = web
        else:
            s = y - flat
            h = web + corner - math.sqrt(max(0.0, corner * corner - s * s))
        tot += (web / h) ** 3
    return 2.0 * tot * (slot / 2.0) / n


def grooved_hinge(length, *, thickness=3.0, web=0.5, slot=2.0, rib=1.2, corner=None, fold=180.0, material="PETG",
                  grooves=None, max_strain=None, land=4.0, reach=None, label=None):
    """GROOVED-STRIP living hinge: a strip printed in one piece with its two panels, thinned to a
    ``web`` by ``grooves`` parallel BEND GROOVES across it, so the fold is shared by every web
    instead of landing on one. The groove count comes from the material's strain budget — PP folds on two
    or three grooves, PETG on a dozen or more, PLA on more again — which is what lets one design serve
    PLA, PETG and PP (and TPU). One solid, in the frame every hinge under catalog/components/hinges shares:

      - fold line along +X (``length`` long, centred on x=0) at y=0; part A's side -Y, part B's +Y; the
        LANDS lie on z=0, ``thickness`` thick (z = 0..thickness);
      - the WEB is the bottom skin, z = 0..``web`` (0.3-1.0 mm), flush with the panels'
        undersides, continuous across the whole bending zone;
      - the GROOVES are cut down from the top to the web: each ``slot`` wide (along Y), its floor's corners
        rounded ``corner`` (default min(0.5, slot/4) — a sharp floor corner is where a web cracks); between
        them RIBS ``rib`` wide stand to full thickness; the pitch is slot + rib and the zone
        (``spec.zone`` = grooves*slot + (grooves-1)*rib) is centred on y=0;
      - a LAND each side, full thickness, from |y| = ``spec.min_panel_offset`` (= zone/2) out to
        ``spec.reach`` (= min_panel_offset + ``land``; or pass ``reach=``). ``safe_union`` panel A onto the
        -Y land and panel B onto the +Y one (overlap >= 2 mm, panels as thick, never inside
        min_panel_offset) — a living hinge is ONE part: put the whole thing in one Body.
    Sizing. ``grooves=None`` (default) takes the fewest grooves whose webs fold ``fold`` degrees inside
    ``flex_strain(material)`` (``max_strain`` overrides): strain = web * angle / (2 * spec.flex_len), flex_len
    the integral of (web / h)**3 across the zone (the flap_hinge model, N grooves deep). A given ``grooves``
    over budget is refused with the count that fits; so is a budget needing more than 60 grooves (fold less,
    thin the web, widen the slots, change material, or use ``slatted_hinge``).
    Folding: UNDERSIDES TOGETHER (the web inside, the grooves opening outward) folds freely to 180°, the
    zone rolling into a loop. The other way the groove walls close onto each other at ``spec.fold_up_max``.
    Printing: FLAT, underside on the bed — the web is the first layers and the grooves open upward, so
    nothing hangs; lay the bottom layers' lines ACROSS the fold (along Y), each strand bending along its
    length (the slicer's bottom-layer angle). PLA tolerates few folds even inside budget; PETG and PP many.
    ``spec``: kind="living", material, max_strain, strain (at ``fold``), fold, fold_up_max, grooves, web,
    slot, rib, corner, pitch, zone, groove_y (the groove centres), flex_len, thickness, length, reach,
    min_panel_offset, axis_y, axis_z (mid-web), print="flat".
    """
    from build123d import Box, Cylinder, Pos, Rotation
    ctx = _label_context(label)
    L, T, w, sl, rb = float(length), float(thickness), float(web), float(slot), float(rib)
    if L <= 0 or T <= 0 or w <= 0 or sl <= 0 or rb <= 0 or float(land) <= 0:
        raise SelectionError(f"grooved_hinge():{ctx} length, thickness, web, slot, rib and land must be > 0.")
    if not 0.2 <= w <= 1.5:
        raise SelectionError(f"grooved_hinge():{ctx} web {w:g} must be 0.2..1.5 mm (a printed skin of one to a few layers).")
    if T < w + 1.0 - 1e-9:
        raise SelectionError(f"grooved_hinge():{ctx} thickness {T:g} leaves the ribs under 1 mm above a {w:g} mm web.")
    if rb < 0.8 - 1e-9:
        raise SelectionError(f"grooved_hinge():{ctx} rib {rb:g} is under two perimeters (0.8 mm): it prints as a sliver.")
    cr = min(0.5, sl / 4.0, (T - w) / 2.0) if corner is None else float(corner)
    if not 0.0 <= cr <= sl / 2.0:
        raise SelectionError(f"grooved_hinge():{ctx} corner {cr:g} must be 0..slot/2 ({sl / 2.0:g}).")
    th_deg = float(fold)
    if not 0 < th_deg <= 180:
        raise SelectionError(f"grooved_hinge():{ctx} fold must be in (0, 180] degrees, got {th_deg:g}.")
    th = math.radians(th_deg)
    eps = flex_strain(material, max_strain)
    lg = _groove_flex(w, sl, cr) if cr > 0 else sl
    lr = rb * (w / T) ** 3                         # a rib bends too, a little

    def strain_of(n):
        return w * th / (2.0 * (n * lg + (n - 1) * lr))

    need = None
    for n in range(1, 61):
        if strain_of(n) <= eps + 1e-12:
            need = n
            break
    if grooves is None:
        if need is None:
            raise SelectionError(
                f"grooved_hinge():{ctx} folding {th_deg:g} deg in {material} ({100 * eps:g}% strain) takes more than 60 "
                f"grooves of this size: fold less, thin the web (now {w:g}), widen the slots (now {sl:g}), print it in "
                "PETG / PP, or use slatted_hinge.")
        n = need
    else:
        n = int(grooves)
        if n < 1:
            raise SelectionError(f"grooved_hinge():{ctx} grooves must be >= 1 (got {grooves!r}).")
        if strain_of(n) > eps + 1e-12:
            fit = f"Use grooves >= {need}" if need is not None else "Fold less or change material"
            raise SelectionError(
                f"grooved_hinge():{ctx} {n} groove(s) folded {th_deg:g} deg strain each web {100 * strain_of(n):.1f}% "
                f"(limit {100 * eps:g}% for {material}): it cracks. {fit}, a thinner web or wider slots.")
    strain = strain_of(n)
    pitch = sl + rb
    zone = n * sl + (n - 1) * rb
    off = zone / 2.0
    rr = off + float(land) if reach is None else float(reach)
    if rr < off + 2.0 - 1e-9:
        raise SelectionError(f"grooved_hinge():{ctx} reach {rr:g} leaves under 2 mm of land past {off:.2f} mm.")
    X = L + 2.0
    ys = [(k - (n - 1) / 2.0) * pitch for k in range(n)]
    hinge = Pos(0, 0, T / 2.0) * Box(L, 2.0 * rr, T)
    for yc in ys:
        if cr > 0:
            top = T + 1.0 - (w + cr)
            cut = Pos(0, yc, w + cr + top / 2.0) * Box(X, sl, top)
            inner = sl - 2.0 * cr
            if inner > 1e-6:
                cut = cut + Pos(0, yc, w + cr / 2.0 + 0.005) * Box(X, inner, cr + 0.01)
            for s in (-1.0, 1.0):
                cut = cut + Pos(0, yc + s * (sl / 2.0 - cr), w + cr) * Rotation(0, 90, 0) * Cylinder(cr, X)
        else:
            cut = Pos(0, yc, w + (T + 1.0 - w) / 2.0) * Box(X, sl, T + 1.0 - w)
        hinge = hinge - cut
    if label:
        hinge.label = label
    up_one = 2.0 * math.degrees(math.atan(sl / (2.0 * (T - w))))
    spec = Spec("grooved_hinge", {
        "kind": "living", "material": str(material).upper(), "max_strain": eps, "strain": strain, "fold": th_deg,
        "fold_up_max": min(180.0, n * up_one), "grooves": n, "web": w, "slot": sl, "rib": rb, "corner": cr,
        "pitch": pitch, "zone": zone, "groove_y": ys, "flex_len": n * lg + (n - 1) * lr, "thickness": T, "length": L,
        "reach": rr, "min_panel_offset": off, "axis_y": 0.0, "axis_z": w / 2.0, "print": "flat",
    })
    return hinge, spec
# ---- components/hinges/pin-hinge.py ----


import math


def _pin_hinge_barrel(cx, radius, width, z_axis):
    """A knuckle barrel: a cylinder of `radius` about an X-parallel axis at z=`z_axis`."""
    from build123d import Cylinder, Pos, Rotation
    return Pos(cx, 0, z_axis) * Rotation(0, 90, 0) * Cylinder(radius, width)


def pin_hinge(length, *, leaf_w=12.0, leaf_t=3.0, pin_d=3.0, fit="running", knuckles=3,
              barrel_d=None, gap=None, head_d=None, snap_tail=True, label=None):
    """Barrel hinge assembled AFTER printing: two flat leaves with alternating knuckles,
    all bored for one loose pin you push through.

    Returns ``(leaf_a, leaf_b, pin, spec)`` in ONE shared frame (``spec``: axis_z, pin_r,
    bore_r, barrel_r, knuckle_centers, knuckle_w, head_d, folded_plate_z, tail_x, tail_strain):
      - hinge axis along local +X at y=0, z=``barrel_d/2``; both plates lie flat on z=0
        (z = 0..``leaf_t``), ``leaf_a`` reaching ``leaf_w`` toward -Y and carrying the
        first knuckle (then every other), ``leaf_b`` reaching toward +Y with the rest;
      - every knuckle is bored ``pin_d + fit_clearance(fit)`` ("running" = turns freely,
        "snug" = stiff friction hinge) straight through;
      - ``pin`` = a printable pin: shank Ø ``pin_d`` the full hinge length plus a head at
        the -X end (Ø ``head_d``, default 2*pin_d) that stops it walking through, and — with
        ``snap_tail`` (default) — a split barbed TAIL past the +X end knuckle: its two legs
        bend in through the bore and spring out past the end face, so the pin cannot walk
        back out either (a plain pin slid out 45 mm against nothing). The slot is sized so
        the legs bend under 1% (the pin prints standing on its head, legs across the layer
        lines); ``spec.tail_x`` is where the tail ends, ``spec.tail_strain`` its root strain.
        Or drop the pin and use a steel pin / M3 screw of the same Ø (pin_d=3.0 is M3, 1.75
        is a length of filament) — then keep the bore "running", the head is the screw's and
        the nut or glue is what holds it.
    Put each leaf in its own ``Body`` and ``safe_union`` it to the panel it swings; the
    pin is a third body. Panels overlap their plate by >= 2 mm and stay further than
    ``barrel_d/2 + gap`` from the axis. The two leaves clear each other by ``gap``
    (default PRINT_GAP) between every barrel and the opposite plate and axially between
    knuckles. Any ``knuckles`` >= 2. Same frame as ``pip_hinge`` so the two swap freely.
    """
    from build123d import Axis, Box, Cylinder, GeomType, Pos, Rotation, chamfer
    if length <= 0 or leaf_w <= 0 or leaf_t <= 0 or pin_d <= 0:
        raise SelectionError(f"pin_hinge():{_label_context(label)} length, leaf_w, leaf_t and pin_d must be > 0.")
    n = int(knuckles)
    if n < 2:
        raise SelectionError(f"pin_hinge():{_label_context(label)} knuckles must be >= 2 (got {n}).")
    g = PRINT_GAP if gap is None else float(gap)
    bd = 2.0 * float(leaf_t) if barrel_d is None else float(barrel_d)
    r = bd / 2.0
    clr = fit_clearance(fit)
    rb = (float(pin_d) + clr) / 2.0
    if r - rb < 0.8:
        raise SelectionError(
            f"pin_hinge():{_label_context(label)} a Ø{pin_d:g} pin leaves a {max(r - rb, 0.0):.2f} mm barrel "
            "wall (need >= 0.8): lower pin_d or raise barrel_d / leaf_t.")
    if r < float(leaf_t) / 2.0:
        raise SelectionError(f"pin_hinge():{_label_context(label)} barrel_d {bd:g} is thinner than the plate — raise it.")
    pitch = float(length) / n
    kw = pitch - g
    if kw < 2.0:
        raise SelectionError(
            f"pin_hinge():{_label_context(label)} {n} knuckles on {length:g} mm leave {kw:.2f} mm each "
            "(need >= 2): use fewer knuckles or a longer hinge.")
    hd = 2.0 * float(pin_d) if head_d is None else float(head_d)

    centers = [-float(length) / 2.0 + (i + 0.5) * pitch for i in range(n)]
    a_idx = [i for i in range(n) if i % 2 == 0]
    b_idx = [i for i in range(n) if i % 2 == 1]
    lt = float(leaf_t)
    lw = float(leaf_w)
    bore = _pin_hinge_barrel(0.0, rb, float(length) + 2.0, r)

    def _leaf(sign, own_idx, other_idx):
        plate = Pos(0, sign * (g / 2.0 + lw / 2.0), lt / 2.0) * Box(float(length), lw, lt)
        for i in other_idx:
            plate = plate - _pin_hinge_barrel(centers[i], r + g, kw + 2.0 * g, r)
        for i in own_idx:
            plate = plate + _pin_hinge_barrel(centers[i], r, kw, r)
        return plate - bore

    leaf_a = _leaf(-1.0, a_idx, b_idx)
    leaf_b = _leaf(+1.0, b_idx, a_idx)
    # Shank the full hinge length, reaching `g` past the -X end knuckle into the head, so the
    # head sits `g` clear of that knuckle (never fused to it) and overlaps the shank by 0.1 mm.
    head_t = max(1.2, 0.5 * float(pin_d))
    shank_len = float(length) + g + 0.1
    shank = Pos(-(g + 0.1) / 2.0, 0, r) * Rotation(0, 90, 0) * Cylinder(float(pin_d) / 2.0, shank_len)
    head = Pos(-float(length) / 2.0 - g - head_t / 2.0, 0, r) * Rotation(0, 90, 0) * Cylinder(hd / 2.0, head_t)
    pin = shank + head
    tail_x = float(length) / 2.0 + g + 0.1
    tail_strain = 0.0
    if snap_tail:
        # A barb `bite` proud of the bore, on legs split by a slot along the pin's last stretch.
        pd = float(pin_d)
        slot_w = 0.4 * pd
        leg_t = (pd - slot_w) / 2.0
        bite = 0.25 if pd >= 2.5 else 0.15
        barb = bite + (rb - pd / 2.0)                      # oversize per side past the shank
        barb_h = max(1.6 * barb, 0.5 * pd)
        leg_len = math.sqrt(1.5 * bite * leg_t / 0.01)
        if leg_len > float(length) - 2.0:
            raise SelectionError(
                f"pin_hinge():{_label_context(label)} a Ø{pd:g} pin needs {leg_len:.1f} mm of split leg to snap its "
                f"tail at 1% strain; the hinge is only {float(length):g} long — pass snap_tail=False and use a screw.")
        x0 = float(length) / 2.0 + g                      # barb ledge: `g` clear of the end knuckle's face
        tail_x = x0 + barb_h
        tail = Pos(x0 + barb_h / 2.0, 0, r) * Rotation(0, 90, 0) * Cylinder(pd / 2.0 + barb, barb_h)
        # shank continuation from the hinge end into the barb (ends inside it, so the tip edge is the barb's)
        stub = Pos((float(length) / 2.0 + x0 + 0.2) / 2.0, 0, r) * Rotation(0, 90, 0) * Cylinder(pd / 2.0, x0 + 0.2 - float(length) / 2.0 + 0.1)
        tail = tail + stub
        try:   # lead-in cone on the tail tip
            tip = tail.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.X)[-1]
            tail = chamfer(tip, min(barb + 0.15 * pd, barb_h - 1e-3))
        except Exception:
            _note("lead-in-skipped", f"pin_hinge{_label_context(label)}: the pin tail's lead-in cone did not apply; "
                  "it pushes through harder.", label)
        pin = pin + tail
        slot_len = leg_len + barb_h
        pin = pin - Pos(tail_x - slot_len / 2.0 + 0.5, 0, r) * Box(slot_len + 1.0, pd + 2.0 * barb + 2.0, slot_w)
        tail_strain = 1.5 * bite * leg_t / (leg_len * leg_len)
    spec = Spec("pin_hinge", {
        "length": float(length), "axis_y": 0.0, "axis_z": r, "barrel_r": r, "barrel_d": bd, "pin_r": float(pin_d) / 2.0,
        "bore_r": rb, "clearance": clr, "gap": g, "leaf_t": lt, "leaf_w": lw, "knuckles": n, "knuckle_w": kw,
        "pitch": pitch, "knuckle_centers": tuple(centers), "head_d": hd, "head_t": head_t,
        "folded_plate_z": bd - lt, "min_panel_offset": r + g, "fold": Pos(0, 0, bd) * Rotation(180, 0, 0),
        "tail_x": tail_x, "tail_strain": tail_strain,
    })
    return leaf_a, leaf_b, pin, spec
# ---- components/hinges/print-in-place-hinge.py ----


import math


def _pip_barrel(cx, radius, width, z_axis):
    """A knuckle barrel: a cylinder of `radius` about an X-parallel axis at z=`z_axis`,
    `width` long, centred at x=`cx`."""
    from build123d import Cylinder, Pos, Rotation
    return Pos(cx, 0, z_axis) * Rotation(0, 90, 0) * Cylinder(radius, width)


def _pip_teardrop_bore(radius, length, z_axis):
    """Pin bore cutter along X at z=`z_axis`: a cylinder plus a 45-degree roof (the
    teardrop) so the bore ceiling prints without a flat bridge."""
    from build123d import Cylinder, Plane, Polygon, Pos, Rotation, extrude
    cyl = Pos(0, 0, z_axis) * Rotation(0, 90, 0) * Cylinder(radius, length)
    c = radius / math.sqrt(2.0)
    roof = Plane.YZ * Polygon((-c, z_axis + c), (c, z_axis + c), (0.0, z_axis + radius * math.sqrt(2.0)), align=None)
    return cyl + extrude(roof, amount=length / 2.0, both=True)


def pip_hinge(length, *, leaf_w=12.0, leaf_t=3.0, pin_d=None, gap=0.3, knuckles=3,
              barrel_d=None, reach=None, label=None):
    """PRINT-IN-PLACE hinge: two flat leaves whose interleaved knuckles print already
    assembled around a captured pin — it folds straight off the bed, no hardware.

    Returns ``(leaf_a, leaf_b, spec)``, two SEPARATE solids in ONE shared frame plus the
    numbers: axis_y, axis_z, barrel_r, barrel_d, pin_r, bore_r, gap, leaf_t, leaf_w, knuckles,
    knuckle_w, pitch, knuckle_centers, leaf_a_knuckles, leaf_b_knuckles, min_panel_offset
    (= barrel_d/2 + gap, how far from the axis a panel must stay), folded_plate_z, and ``fold``
    — the Location that turns plate B closed onto plate A in this frame
    (``closed_leaf_b = spec.fold * leaf_b``). Plate A spans y = -(gap/2) .. -(gap/2 + leaf_w),
    plate B the mirror. ``reach=`` sizes the plates by that distance instead of ``leaf_w``: the
    plate's far edge lands ``reach`` from the axis (so a panel face at D from the axis gets
    ``reach = D + 2`` for the 2 mm overlap).
      - hinge axis along local +X at y=0, z=``barrel_d/2`` (the barrels rest on the bed);
      - ``leaf_a`` = the plate reaching ``leaf_w`` toward -Y, carrying the END knuckles
        (and every odd one) AND the pin that runs the full length through the other leaf;
      - ``leaf_b`` = the plate reaching ``leaf_w`` toward +Y, carrying the in-between
        knuckles, each bored ``pin_d + 2*gap`` (teardrop roof) around leaf_a's pin;
      - both plates lie FLAT on z=0 (z = 0..``leaf_t``), so the whole hinge prints flat
        with nothing to support.
    Put each leaf in its own ``Body`` and ``safe_union`` it to the panel it swings (the
    panel should overlap the plate by >= 2 mm and stay ON its side of the axis, further
    than ``barrel_d/2 + gap`` from it, or it fills the clearance and the hinge prints
    as one block). FOLDING: plate B turned 180 deg about the axis lands with its underside at
    z = ``spec.folded_plate_z`` = barrel_d - leaf_t (ON plate A at the default barrel_d =
    2*leaf_t, ABOVE it when the barrel is fatter). So the hinge sits where the moving
    panel's underside must be when closed: a flat lid on a box 30 mm tall needs the hinge
    axis at the rim, not on the bed — then the open lid floats at rim height and needs
    support, or the box becomes a clamshell (two trays of equal depth) that prints flat.
    SUPPORT under an elevated hinge: whatever the fixed side puts under z=0 on plate B's side
    (a gusset, a shelf) must stay ``gap`` below the bed and be carved around leaf_b's barrels —
    a cylinder (barrel_r + gap) x (knuckle_w + 2*gap) at each ``spec.leaf_b_knuckles`` — the
    same relief the helper cuts into plate A. The derived ``Hinge`` axis is the bore direction
    (+X here); which sign OPENS depends on which side the lid is on, so probe one ±2° turn
    and declare ``Hinge(axis=...)`` with the sign that opens.
    The leaves clear each other by ``gap`` everywhere — radially between
    the pin and the bores, between every barrel and the opposite plate, and axially
    between knuckles — so nothing fuses; 0.25–0.3 mm is the FDM sweet spot (default
    0.3; 0.2 only on a well-tuned printer). ``knuckles`` must be ODD (>= 3) so leaf_a
    owns both ends and supports the pin at both ends. Defaults: ``barrel_d`` =
    ``2*leaf_t`` (plate top at axis height, folds to 180 deg), ``pin_d`` = 0.4*barrel_d.
    Never scale the result: the gap scales with it.
    """
    from build123d import Box, Pos, Rot
    if length <= 0 or leaf_w <= 0 or leaf_t <= 0:
        raise SelectionError(f"pip_hinge():{_label_context(label)} length, leaf_w and leaf_t must be > 0.")
    g = float(gap)
    if not 0.15 <= g <= 0.6:
        raise SelectionError(
            f"pip_hinge():{_label_context(label)} gap {g:g} is outside 0.15..0.6 mm: below that the "
            "pin fuses to its bore, above it the hinge rattles.")
    n = int(knuckles)
    if n < 3 or n % 2 == 0:
        raise SelectionError(
            f"pip_hinge():{_label_context(label)} knuckles must be an ODD number >= 3 (got {n}) so "
            "leaf_a holds both ends of the pin.")
    if reach is not None:
        leaf_w = float(reach) - g / 2.0
        if leaf_w <= 0:
            raise SelectionError(f"pip_hinge():{_label_context(label)} reach {float(reach):g} must exceed gap/2.")
    bd = 2.0 * float(leaf_t) if barrel_d is None else float(barrel_d)
    r = bd / 2.0
    pd = 0.4 * bd if pin_d is None else float(pin_d)
    rb = pd / 2.0 + g                      # bore radius around the pin
    wall = r - rb * math.sqrt(2.0)         # thinnest barrel wall, above the teardrop apex
    if pd <= 0 or wall < 0.6:
        raise SelectionError(
            f"pip_hinge():{_label_context(label)} pin_d {pd:g} + gap leaves a {max(wall, 0.0):.2f} mm "
            f"barrel wall (need >= 0.6): lower pin_d or raise barrel_d / leaf_t.")
    if r < float(leaf_t) / 2.0:
        raise SelectionError(
            f"pip_hinge():{_label_context(label)} barrel_d {bd:g} is thinner than the plate — raise it.")
    pitch = float(length) / n
    kw = pitch - g                         # knuckle width, axial gap `g` between neighbours
    if kw < 2.0:
        raise SelectionError(
            f"pip_hinge():{_label_context(label)} {n} knuckles on {length:g} mm leave {kw:.2f} mm each "
            "(need >= 2): use fewer knuckles or a longer hinge.")

    centers = [-float(length) / 2.0 + (i + 0.5) * pitch for i in range(n)]
    a_idx = [i for i in range(n) if i % 2 == 0]
    b_idx = [i for i in range(n) if i % 2 == 1]
    lt = float(leaf_t)
    lw = float(leaf_w)

    def _plate(sign, other_idx):
        # Flat plate flush to the seam (clears y=0 by gap/2), then carved where the OTHER
        # leaf's knuckles pass: their barrel grown by `gap` radially and axially.
        plate = Pos(0, sign * (g / 2.0 + lw / 2.0), lt / 2.0) * Box(float(length), lw, lt)
        for i in other_idx:
            plate = plate - _pip_barrel(centers[i], r + g, kw + 2.0 * g, r)
        return plate

    leaf_a = _plate(-1.0, b_idx)
    for i in a_idx:
        leaf_a = leaf_a + _pip_barrel(centers[i], r, kw, r)
    leaf_a = leaf_a + _pip_barrel(0.0, pd / 2.0, float(length) - g, r)   # the captured pin

    leaf_b = _plate(+1.0, a_idx)
    for i in b_idx:
        leaf_b = leaf_b + _pip_barrel(centers[i], r, kw, r)
    leaf_b = leaf_b - _pip_teardrop_bore(rb, float(length) + 2.0, r)
    spec = Spec("pip_hinge", {
        "length": float(length), "axis_y": 0.0, "axis_z": r, "barrel_r": r, "barrel_d": bd, "pin_r": pd / 2.0,
        "bore_r": rb, "gap": g, "leaf_t": lt, "leaf_w": lw, "knuckles": n, "knuckle_w": kw, "pitch": pitch,
        "knuckle_centers": tuple(centers), "leaf_a_knuckles": tuple(centers[i] for i in a_idx),
        "leaf_b_knuckles": tuple(centers[i] for i in b_idx), "folded_plate_z": bd - lt,
        "min_panel_offset": r + g, "fold": Pos(0, 0, bd) * Rot(X=180),
    })
    return leaf_a, leaf_b, spec
# ---- components/hinges/slatted-hinge.py ----
# Reference (geometry only, no code or files taken): Slant 3D's living-hinge video
# https://www.youtube.com/watch?v=TiEyFle6lTM (the kerf-bend hinge), as pictured in Hackaday "Hinges
# Live Inside 3D Prints" (2023-05-01, https://hackaday.com/2023/05/01/hinges-live-inside-3d-prints/,
# photo 3dphinge_detail.jpg): two flat plates joined by a band of long round-ended slots along the
# fold, rows staggered half a slot, leaving thin slats (about as wide as the slots) tied to their
# neighbours by short bridges; printed flat.


import math


def slatted_hinge(length, *, thickness=2.0, slat=0.8, slot=0.8, bridge=1.6, slot_len=16.0, rows=None, fold=180.0,
                  material="PLA", max_strain=None, land=4.0, reach=None, label=None):
    """SLATTED / twisting living hinge (the "kerf bend" of Slant 3D's video): a band
    of a flat plate cut through by rows of long round-ended slots along the fold, each row offset
    half a slot from the next. The strips between rows (slats) are tied to the slat on one side at one row's
    bridges and to the other side half a period away, so a fold does not bend anything hard:
    every slat TWISTS a little along its length. Big, smooth bends — a box lid that rolls over,
    a sleeve wrapped round a cylinder — and it lives in PLA. Returns ``(hinge, spec)`` — ONE
    solid, in the frame every hinge under catalog/components/hinges shares:

      - fold line along +X (``length`` long, centred on x=0) at y=0; part A's side is -Y, part
        B's +Y; the plate lies FLAT on z=0, ``thickness`` thick (z = 0..thickness);
      - ``spec.rows`` slot rows ``slot`` wide (along Y), ``slat`` apart, centred on y=0, the
        band |y| <= ``spec.band`` / 2; every slot's ends are half-round. Even rows (from -Y):
        ``spec.slots_per_row`` slots ``spec.slot_len`` long (tip to tip) between ``bridge``-long
        ties, with a ``bridge`` margin at each end; odd rows: the same slots shifted half a
        period, cut short at the ends. ``slot_len`` is a target: the period is fitted to ``length``;
      - a LAND each side from |y| = ``spec.min_panel_offset`` out to ``spec.reach`` (=
        min_panel_offset + ``land``, or ``reach=``). ``safe_union`` panel A onto the -Y land and
        panel B onto the +Y one (overlap >= 2 mm, never inside min_panel_offset); ONE Body.
    The fold is shared by the ``rows - 1`` slats; each twists ``fold/(rows-1)`` over
    ``spec.twist_len`` (half a period less a bridge), a shear strain of
    ``min(slat, thickness) * twist / twist_len`` whose principal strain (half of it) is
    ``spec.strain``. ``rows=None`` picks the fewest rows that keep it inside
    ``flex_strain(material)``; given rows over budget are refused with the count that fits.
    Either fold direction, up to ``fold``; an estimate (the bridges flex too) — on the safe side.
    Printing: flat; the slots are vertical through-cuts, so nothing overhangs; ``slot`` must
    stay a gap the slicer keeps open (>= PRINT_GAP).
    ``spec``: kind="living", material, max_strain, strain (at ``fold``), fold, rows, slats,
    slots_per_row, slot_len, period, twist_len, band, slot, slat, bridge, flex_len (= band),
    thickness, length, reach, min_panel_offset, axis_y, axis_z (mid-plate), print="flat".
    """
    from build123d import Box, Cylinder, Pos
    ctx = _label_context(label)
    L, T, sw, gs, b = float(length), float(thickness), float(slat), float(slot), float(bridge)
    if L <= 0 or T <= 0 or sw <= 0 or b <= 0 or float(slot_len) <= 0 or float(land) <= 0:
        raise SelectionError(f"slatted_hinge():{ctx} length, thickness, slat, bridge, slot_len and land must be > 0.")
    if gs < PRINT_GAP - 1e-9:
        raise SelectionError(f"slatted_hinge():{ctx} slot {gs:g} is under the {PRINT_GAP:g} mm print gap: it "
                             "prints shut.")
    th_deg = float(fold)
    if not 0 < th_deg <= 180:
        raise SelectionError(f"slatted_hinge():{ctx} fold must be in (0, 180] degrees, got {th_deg:g}.")
    m = max(1, int(round((L - b) / (float(slot_len) + b))))
    P = (L - b) / m
    ls = P - b
    seg = P / 2.0 - b
    if ls < 3.0 * b or (ls - b) / 2.0 < 1.0:
        raise SelectionError(
            f"slatted_hinge():{ctx} {L:g} mm leaves {ls:.1f} mm slots between {b:g} mm bridges (need >= "
            f"{max(3.0 * b, b + 2.0):g}): lengthen the hinge or shorten the bridges.")
    eps = flex_strain(material, max_strain)
    th = math.radians(th_deg)
    thin = min(sw, T)
    need = int(math.ceil(thin * th / (2.0 * eps * seg) - 1e-9)) + 1
    if rows is None:
        R = max(2, need)
    else:
        R = int(rows)
        if R < 2:
            raise SelectionError(f"slatted_hinge():{ctx} rows must be >= 2 (got {R}).")
        if R < need:
            raise SelectionError(
                f"slatted_hinge():{ctx} {R} rows twist each slat {th_deg / (R - 1):.1f} deg over {seg:.1f} mm — "
                f"{100 * thin * th / (2 * (R - 1) * seg):.1f}% strain (limit {100 * eps:g}% for {material}): use "
                f"rows >= {need}, a thinner slat, or longer slots.")
    strain = thin * th / (2.0 * (R - 1) * seg)
    band = R * gs + (R - 1) * sw
    off = band / 2.0 + 0.5
    rr = off + float(land) if reach is None else float(reach)
    if rr < off + 2.0 - 1e-9:
        raise SelectionError(f"slatted_hinge():{ctx} reach {rr:g} leaves under 2 mm of land past {off:.2f} mm.")

    def slot_cut(x0, x1, yc):
        r = min(gs, x1 - x0) / 2.0
        c = Pos((x0 + x1) / 2.0, yc, T / 2.0) * Box(x1 - x0 - 2.0 * r, gs, T + 2.0) if x1 - x0 > 2.0 * r + 1e-6 else None
        for xe in (x0 + r, x1 - r):
            e = Pos(xe, yc, T / 2.0) * Cylinder(r, T + 2.0)
            c = e if c is None else c + e
        return c

    hinge = Pos(0, 0, T / 2.0) * Box(L, 2.0 * rr, T)
    x_lo, x_hi = -L / 2.0 + b, L / 2.0 - b
    cuts = None
    for r in range(R):
        yc = -band / 2.0 + gs / 2.0 + r * (gs + sw)
        if r % 2 == 0:
            spans = [(-L / 2.0 + b + k * P, -L / 2.0 + (k + 1) * P) for k in range(m)]
        else:
            spans = []
            for k in range(m + 1):
                xc = -L / 2.0 + b / 2.0 + k * P
                spans.append((max(x_lo, xc - ls / 2.0), min(x_hi, xc + ls / 2.0)))
        for x0, x1 in spans:
            c = slot_cut(x0, x1, yc)
            cuts = c if cuts is None else cuts + c
    hinge = hinge - cuts
    spec = Spec("slatted_hinge", {
        "kind": "living", "material": str(material).upper(), "max_strain": eps, "strain": strain,
        "fold": th_deg, "rows": R, "slats": R - 1, "slots_per_row": m, "slot_len": ls, "period": P,
        "twist_len": seg, "band": band, "slot": gs, "slat": sw, "bridge": b, "flex_len": band, "thickness": T,
        "length": L, "reach": rr, "min_panel_offset": off, "axis_y": 0.0, "axis_z": T / 2.0, "print": "flat",
    })
    return hinge, spec
# ---- components/hinges/toothed-hinge.py ----
# Reference (geometry only, no code or files taken): Slant 3D's living-hinge video
# https://www.youtube.com/watch?v=TiEyFle6lTM (the toothed hinge at ~01:57), as pictured in Hackaday
# "Hinges Live Inside 3D Prints" (2023-05-01, https://hackaday.com/2023/05/01/hinges-live-inside-3d-prints/,
# lead photo living-hinge-main.png, left-hand part; its comments discuss "the toothed look"): the
# ring hinge with its INSIDE scalloped into round notches — thin webs at the notches between thick
# teeth — open only where it joins the two arms; printed with the ring in the layer plane. The photo
# shows it printed CLOSED (a clip); here it is the same ring opened flat into the shared hinge frame.


import math


def _tooth_half_plane(cy, cz, my, mz, xl):
    """{p : (p - c) . m >= 0} in the YZ plane, as a big box (m a unit normal)."""
    from build123d import Box, Pos, Rotation
    big = 1000.0
    psi = math.degrees(math.atan2(-my, mz))
    return Pos(0, cy + my * big / 2.0, cz + mz * big / 2.0) * Rotation(psi, 0, 0) * Box(xl, 2.0 * big, big)


def _tooth_ring(R, t, rn, T, beta, rf):
    """The toothed C ring's section: centre height, radii, fillet centre y, free arc (rad), notch
    count, notch angles (from the bottom), effective bending length."""
    ro, ri = R + t / 2.0, R - t / 2.0
    zc = T + ri * math.cos(beta)
    yc = math.sqrt(max(0.0, (ro + rf) ** 2 - (T + rf - zc) ** 2))
    alpha = max(beta, math.acos(max(-1.0, min(1.0, (zc - T - rf) / (ro + rf)))))
    arc = 2.0 * math.pi - 2.0 * alpha
    pitch = 4.0 * rn / ri                       # a notch 2*rn wide, then a tooth as wide
    n = max(1, int(math.floor((arc - 2.0 * rn / ri) / pitch)) + 1)
    angles = [math.pi + (k - (n - 1) / 2.0) * pitch for k in range(n)]
    w = t - rn
    m, notch = 160, 0.0
    for i in range(m):
        u = -rn + (i + 0.5) * 2.0 * rn / m
        notch += (w / (t - math.sqrt(max(0.0, rn * rn - u * u)))) ** 3
    notch *= 2.0 * rn / m
    flex = n * notch + max(0.0, arc * R - n * 2.0 * rn) * (w / t) ** 3
    return zc, ro, ri, yc, arc, n, angles, flex


def toothed_hinge(length, *, thickness=3.0, strip=1.2, notch=0.6, radius=None, fold=90.0, material="PLA",
                  max_strain=None, land=4.0, reach=None, label=None):
    """TOOTHED living hinge, Slant 3D's toothed ring: the ``circular_hinge`` ring with
    its INSIDE cut into a row of round notches — a thin WEB at every notch between thick TEETH, so
    the ring bends in many short flex points while the teeth keep it stiff and give each layer
    more to bond to. A thin-walled C standing over the fold, open only at the bottom where its
    ends join the lands; it springs back to the printed (flat) pose. Returns ``(hinge, spec)`` —
    ONE solid, in the frame every hinge under catalog/components/hinges shares:

      - fold line along +X (``length`` long, centred on x=0) at y=0; part A's side is -Y, part
        B's +Y; the LANDS lie on z=0, ``thickness`` thick (z = 0..thickness);
      - the RING: centreline radius ``spec.radius``, wall ``strip``, centred over the fold at
        (y=0, ``spec.axis_z``), top at ``spec.top_z``; a C whose OPENING (``fold`` degrees, at the
        bottom) sits between the land tips, quarter-round fillets where the lands' tops meet it;
      - ``spec.notches`` round notches of radius ``notch`` centred on the ring's inner surface,
        evenly over its free arc, centred on the top, ``spec.pitch`` degrees apart (notch and
        tooth equally wide); each leaves a ``spec.web`` (= strip - notch) web;
      - a LAND each side from |y| = ``spec.min_panel_offset`` out to ``spec.reach`` (=
        min_panel_offset + ``land``, or ``reach=``); the lands touch only through the ring.
        ``safe_union`` panel A onto the -Y land and panel B onto the +Y one (overlap >= 2 mm,
        never inside min_panel_offset); ONE Body.
    Folding UNDERSIDES TOGETHER (the ring outside the bend) curls the ring tighter until, at
    ``fold``, its opening closes — the hard stop, the clip the reference is printed as. The other
    way opens it flatter, up to about ``fold``. The webs take the bend: by a uniform moment the
    ring curves as 1/h**3, so a web strains ``web * angle / (2 * spec.flex_len)`` (flex_len = the
    free arc weighted by (web/h)**3 — the teeth hardly bend). ``radius=None`` picks the smallest
    radius (0.5 mm steps) that keeps ``fold`` inside ``flex_strain(material)``; a given radius
    over budget is refused with the radius that fits. Notched, a ring needs a bigger radius than a
    plain ``circular_hinge`` of the web's wall would — the teeth are what it buys.
    Printing: ON ITS SIDE — an end face (x = ±length/2) on the bed, the ring in the layer plane (as
    the reference); the notches need no support that way.
    ``spec``: kind="living", material, max_strain, strain (at ``fold``), fold, stop, radius, strip,
    notch, web, notches, pitch, arc, flex_len, top_z, thickness, length, reach, min_panel_offset,
    axis_y, axis_z (the ring's centre), print="on_side", notch_angles (degrees from the bottom).
    """
    from build123d import Box, Cylinder, Pos, Rotation
    ctx = _label_context(label)
    L, T, t, rn = float(length), float(thickness), float(strip), float(notch)
    if L <= 0 or T <= 0 or t <= 0 or rn <= 0 or float(land) <= 0:
        raise SelectionError(f"toothed_hinge():{ctx} length, thickness, strip, notch and land must be > 0.")
    w = t - rn
    if w < 0.4 - 1e-9:
        raise SelectionError(f"toothed_hinge():{ctx} a {rn:g} notch leaves a {w:g} mm web in a {t:g} mm strip: "
                             "under one 0.4 mm line it does not print. Thicken the strip or shrink the notch.")
    if rn < PRINT_GAP / 2.0 - 1e-9:
        raise SelectionError(f"toothed_hinge():{ctx} notch {rn:g} is under half the {PRINT_GAP:g} mm print gap: "
                             "it prints shut.")
    th_deg = float(fold)
    if not 10 <= th_deg <= 180:
        raise SelectionError(f"toothed_hinge():{ctx} fold must be in [10, 180] degrees, got {th_deg:g}.")
    th = math.radians(th_deg)
    beta = th / 2.0
    eps = flex_strain(material, max_strain)
    rf = min(1.0, t)
    floor_r = max(t / 2.0 + 4.0 * rn, (PRINT_GAP / (2.0 * math.sin(beta))) + t / 2.0)

    def strain_at(r):
        return w * th / (2.0 * _tooth_ring(r, t, rn, T, beta, rf)[7])

    need = math.ceil(floor_r * 2.0 - 1e-9) / 2.0
    while strain_at(need) > eps + 1e-12:
        need += 0.5
    if radius is None:
        R = need
    else:
        R = float(radius)
        if R < floor_r - 1e-9:
            raise SelectionError(f"toothed_hinge():{ctx} radius {R:g} is too tight for {rn:g} notches in a {t:g} mm "
                                 f"strip (need >= {floor_r:g}).")
        if strain_at(R) > eps + 1e-9:
            raise SelectionError(
                f"toothed_hinge():{ctx} a radius-{R:g} toothed ring folded {th_deg:g} deg strains its webs "
                f"{100 * strain_at(R):.1f}% (limit {100 * eps:g}% for {material}): it cracks. "
                f"Use radius >= {need:.1f}, a thinner web, or fold less.")
    zc, ro, ri, yc, arc, n, angles, flex = _tooth_ring(R, t, rn, T, beta, rf)
    strain = w * th / (2.0 * flex)
    off = yc
    rr = off + float(land) if reach is None else float(reach)
    if rr < off + 2.0 - 1e-9:
        raise SelectionError(f"toothed_hinge():{ctx} reach {rr:g} leaves under 2 mm of land past {off:.2f} mm.")

    X = L + 2.0

    def block(y0, y1, z0, z1, xl=L):
        return Pos(0, (y0 + y1) / 2.0, (z0 + z1) / 2.0) * Box(xl, y1 - y0, z1 - z0)

    def rod(y, z, r, xl=L):
        return Pos(0, y, z) * Rotation(0, 90, 0) * Cylinder(r, xl)

    sb, cb = math.sin(beta), math.cos(beta)
    opening = (_tooth_half_plane(0.0, zc, -cb, -sb, X + 2.0) & _tooth_half_plane(0.0, zc, cb, -sb, X + 2.0))
    hinge = rod(0.0, zc, ro) - opening
    tip = ri * sb
    for s in (-1.0, 1.0):
        y0, y1 = (tip, rr) if s > 0 else (-rr, -tip)
        hinge = hinge + block(y0, y1, 0.0, T)
        f0, f1 = (yc * ro / (ro + rf) - 0.01, yc) if s > 0 else (-yc, -yc * ro / (ro + rf) + 0.01)
        hinge = hinge + (block(f0, f1, T - 0.01, T + rf) - rod(s * yc, T + rf, rf, X))
    cut = rod(0.0, zc, ri, X)
    for a in angles:
        cut = cut + rod(ri * math.sin(a), zc - ri * math.cos(a), rn, X)
    hinge = hinge - cut
    spec = Spec("toothed_hinge", {
        "kind": "living", "material": str(material).upper(), "max_strain": eps, "strain": strain,
        "fold": th_deg, "stop": th_deg, "radius": R, "strip": t, "notch": rn, "web": w, "notches": n,
        "pitch": math.degrees(4.0 * rn / ri), "arc": math.degrees(arc), "flex_len": flex, "top_z": zc + ro,
        "thickness": T, "length": L, "reach": rr, "min_panel_offset": off, "axis_y": 0.0, "axis_z": zc,
        "print": "on_side", "notch_angles": tuple(math.degrees(a) for a in angles),
    })
    return hinge, spec
# ---- components/joints/ball-and-socket.py ----


import math


def ball_and_socket(diameter, *, neck_diameter=None, neck_length=None, gap=None,
                    capture_deg=235.0, swing_deg=None, slits=4, finger_t=1.6, slit_w=1.0,
                    max_strain=0.02, root=1.0, through=1.0, label=None):
    """FDM posable BALL JOINT for figure limbs / lamp arms. Returns
    ``(stud, socket, spec)`` in ONE shared frame along local +Z (z=0 = part A's surface,
    +Z from A toward B; ``spec``: center_z, ball_r, socket_r, neck_d, neck_l, mouth_half_deg):
      - ``stud``   = a neck rising from z=0 topped by a ball Ø ``diameter`` —
        ``safe_add`` it to part A at the joint location.
      - ``socket`` = a cutter: the ball grown by ``gap``, a mouth cone opening toward -Z,
        and the cuts that let the lip open — ``safe_cut`` it from part B. The lip below the
        ball's equator is narrower than the ball by ``spec.interference``; as one closed
        ring it would have to STRETCH that much (9% on a Ø16 ball — PLA cracks near 2%),
        so the cutter splits it into ``slits`` FINGERS: ``slit_w`` radial slots plus a
        relief shell ``finger_t`` outside the socket sphere, both rising from the mouth to
        ``spec.finger_root_z``. Each finger is then a cantilever that BENDS out by the
        interference, and its length is sized so the root strain stays under
        ``max_strain`` (``spec.strain``; the helper refuses when no finger length fits —
        lower capture_deg, thin finger_t, or grow the gap). B must reach at least
        ``spec.outer_r`` + 1.2 around the socket and stand above ``spec.finger_root_z``
        (the cap that ties the fingers together). ``slits=0`` keeps the closed ring and
        checks its hoop strain instead — only for a lip that barely captures.
    Friction (posability) tightens as ``gap`` shrinks: ~0.25 = stiff pose-holding,
    PRINT_GAP (0.4) = free-turning. ``capture_deg`` = arc of ball the socket keeps
    (mouth half-angle = 180 - capture_deg/2; more capture = stronger retention,
    less swing). Pass ``swing_deg`` to instead guarantee the neck tilts +-swing_deg
    before hitting the mouth (widens the mouth if needed, weakening retention).
    The neck extends ``root`` mm BELOW z=0 so ``safe_add`` sees real overlap and
    never auto-shifts the joint. Defaults: neck Ø 0.45*d, neck length 0.35*d.
    Motion is declared in the managed assembly block, not here: a ``point`` mate between the
    two bodies plus ``Hinge(range=(-a, a), axis=..., pos=<ball centre>, drive="sweep")``
    swings it in the preview (there is no ball joint to declare; the demo swings ±30°).
    ``spec`` adds interference, rim_z, slits, finger_t, finger_len, finger_root_z, relief,
    outer_r, strain, max_strain.
    """
    from build123d import Box, Cone, Cylinder, Pos, Rotation, Sphere
    if diameter <= 0:
        raise SelectionError(f"ball_and_socket():{_label_context(label)} diameter must be > 0.")
    g = PRINT_GAP if gap is None else float(gap)
    neck_d = diameter * 0.45 if neck_diameter is None else float(neck_diameter)
    neck_l = diameter * 0.35 if neck_length is None else float(neck_length)
    if not 0.0 < neck_d < diameter:
        raise SelectionError(
            f"ball_and_socket():{_label_context(label)} neck_diameter must be in (0, diameter).")
    rb = (diameter + 2.0 * g) / 2.0   # socket sphere radius
    zc = neck_l + diameter / 2.0      # ball center height (ball base sits on the neck top)
    mouth_half = 180.0 - float(capture_deg) / 2.0
    if swing_deg is not None:
        # widen the mouth so the tilted neck (incl. clearance) clears the cone wall
        mouth_half = max(mouth_half, float(swing_deg) + math.degrees(
            math.asin(min(1.0, (neck_d / 2.0 + g) / rb))))
    if not 15.0 <= mouth_half <= 80.0:
        raise SelectionError(
            f"ball_and_socket():{_label_context(label)} socket mouth half-angle {mouth_half:.0f}deg "
            "is outside 15..80 (no retaining lip would remain); adjust capture_deg / swing_deg / neck_diameter.")
    # stud: neck sunk 0.2*d INTO the ball (solid overlap, not a tangency) and `root` mm
    # below z=0 into part A (real bbox overlap for safe_add's min_overlap guard)
    neck_h = float(root) + neck_l + diameter * 0.2
    stud = Pos(0, 0, neck_h / 2.0 - float(root)) * Cylinder(neck_d / 2.0, neck_h)
    stud = stud + Pos(0, 0, zc) * Sphere(diameter / 2.0)
    # socket cutter: clearance sphere + mouth cone (apex at the ball center, opening -Z,
    # overshooting z=0 by `through` so it exits B's underside cleanly)
    cone_h = zc + float(through)
    mouth = Pos(0, 0, (zc - float(through)) / 2.0) * Cone(
        bottom_radius=math.tan(math.radians(mouth_half)) * cone_h, top_radius=0.0, height=cone_h)
    socket = Pos(0, 0, zc) * Sphere(rb) + mouth
    # The lip: where the mouth cone meets the socket sphere. It is narrower than the ball by
    # `interference`, which is what retains the ball — and what assembly must force open.
    m = math.radians(mouth_half)
    rim_r = rb * math.sin(m)
    rim_z = zc - rb * math.cos(m)
    ball_r = diameter / 2.0
    interference = ball_r - rim_r
    if interference <= 0.0:
        raise SelectionError(
            f"ball_and_socket():{_label_context(label)} the lip (r {rim_r:.2f}) is no narrower than the ball "
            f"(r {ball_r:g}): nothing retains it — raise capture_deg or tighten the gap.")
    eps = float(max_strain)
    n = int(slits)
    ft = float(finger_t)
    relief = max(1.0, interference + PRINT_GAP)
    ro = rb + ft
    if n <= 0:
        strain = interference / rim_r          # a closed ring stretches
        if strain > eps:
            raise SelectionError(
                f"ball_and_socket():{_label_context(label)} a closed lip must stretch {100 * strain:.1f}% to pass the "
                f"ball (limit {100 * eps:g}%): it cracks. Keep slits (the default 4) so the lip bends instead.")
        finger_len = 0.0
        root_z = rim_z
        outer_r = rb
    else:
        if n < 3:
            raise SelectionError(f"ball_and_socket():{_label_context(label)} slits must be 0 or >= 3.")
        if ft <= 0.0 or float(slit_w) <= 0.0:
            raise SelectionError(f"ball_and_socket():{_label_context(label)} finger_t and slit_w must be > 0.")
        # A finger is a cantilever from its root down to the lip, bent out by `interference`:
        # root strain 1.5*y*t/l^2. Measure l along the shell's mid-surface.
        rm = rb + ft / 2.0
        finger_len = math.sqrt(1.5 * interference * ft / eps)
        phi_rim = -(math.pi / 2.0 - m)                     # lip elevation, below the equator
        phi_root = max(phi_rim + finger_len / rm, math.radians(10.0))
        if phi_root > math.radians(50.0):
            raise SelectionError(
                f"ball_and_socket():{_label_context(label)} fingers long enough to pass the ball under "
                f"{100 * eps:g}% strain ({finger_len:.1f} mm) would reach past 50 deg above the equator and leave "
                f"no cap to hold them: lower capture_deg, thin finger_t ({ft:g}) or grow the gap.")
        finger_len = rm * (phi_root - phi_rim)
        strain = 1.5 * interference * ft / (finger_len * finger_len)
        root_z = zc + rm * math.sin(phi_root)
        outer_r = ro + relief
        # Relief shell outside the fingers (they bend out into it), below the finger root.
        low = -float(through)
        span = root_z - low
        big = 2.0 * (outer_r + 1.0)
        shell = (Pos(0, 0, zc) * Sphere(outer_r)) - (Pos(0, 0, zc) * Sphere(ro))
        shell = shell & (Pos(0, 0, low + span / 2.0) * Box(big, big, span))
        socket = socket + shell
        reach = ro + relief / 2.0
        for k in range(n):
            slot = Pos(reach / 2.0, 0, low + span / 2.0) * Box(reach, float(slit_w), span)
            socket = socket + Rotation(0, 0, 360.0 * k / n) * slot
    spec = Spec("ball_and_socket", {"center_z": zc, "ball_r": ball_r, "socket_r": rb, "gap": g,
                                    "neck_d": neck_d, "neck_l": neck_l, "mouth_half_deg": mouth_half, "root": float(root),
                                    "interference": interference, "rim_z": rim_z, "slits": n, "finger_t": ft,
                                    "finger_len": finger_len, "finger_root_z": root_z, "relief": relief,
                                    "outer_r": outer_r, "strain": strain, "max_strain": eps})
    return stud, socket, spec


# ---- components/joints/dovetail-slide.py ----


def dovetail_pair(length, width, height, *, flare=None, gap=None, travel=0.0, label=None):
    """Self-capturing DOVETAIL slide along +X. Returns ``(tail, socket, spec)``:
      - ``tail``   = male trapezoidal rail, wider at the top (``+flare`` each side) so
        it cannot lift out of the socket — add to part A.
      - ``socket`` = female cutter grown by ``gap`` and lengthened by ``travel`` mm —
        ``safe_cut`` from part B; the tail then slides ``travel`` mm and stays captured.
      - ``spec``   = the numbers (print it): length, travel, socket_len, gap, flare, tail_base_w,
        tail_top_w, tail_h, socket_mouth_w, socket_top_w (wider than tail_top_w + 2*gap: the
        socket's flare is scaled so its flanks stay parallel to the tail's — read it, do not
        compute it), socket_h, undercut, play.
    The socket is a STRAIGHT-THROUGH cutter the full ``socket_len``: a lid's sockets open at
    both ends unless the lid is longer than the cutter. Which end the lid enters from, and a
    stop at the other (a blind socket end, or a raised wall the lid's end meets), are yours
    to place; the catalog demo's carriage has no stop and runs the rail's length. Part B sits
    ON the tail's base plane (sliding contact) with the socket cut from that plane.
    Frame: the rail's base lies on z=0, centred on Y, and runs from x = -length/2 to
    +length/2 (CENTRED on X, not from 0); the socket is centred the same way, so ``travel``
    adds travel/2 at EACH end. The socket is ``gap`` taller than the tail (height + gap) and
    its mouth ``width + 2*gap`` wide; part B sits on the tail's base plane with the socket
    cut from that plane.
    ``width`` = base width, ``flare`` = top overhang per side (default 0.25*width),
    ``height`` = rail height, ``gap`` = sliding clearance (default PRINT_GAP).
    Capture: the undercut is ``flare - gap`` per flank and must be > 0 — at the default
    flare (0.25*width) and gap (0.4) any width under 1.6 captures nothing, so the helper
    refuses it. Vertical play (how far part B can lift before the flanks touch) is
    ``gap * height / flare`` — a detent riding on the slide must stand taller than that.
    """
    from build123d import Polygon, Plane, extrude
    flare = flare if flare is not None else width * 0.25
    gap = PRINT_GAP if gap is None else gap
    if length <= 0 or width <= 0 or height <= 0:
        raise SelectionError(f"dovetail_pair():{_label_context(label)} length/width/height must be > 0.")
    if flare <= gap:
        raise SelectionError(
            f"dovetail_pair():{_label_context(label)} flare {flare:g} <= gap {gap:g}: the socket mouth is as wide as "
            "the tail's top, so nothing captures and the part lifts straight out. Raise flare (default 0.25*width "
            f"— needs width > {4.0 * gap:g} at this gap) or lower gap.")

    def _rail(w, fl, h, L):
        prof = Plane.YZ * Polygon((-w / 2.0, 0), (w / 2.0, 0), (w / 2.0 + fl, h), (-w / 2.0 - fl, h), align=None)
        return extrude(prof, amount=L / 2.0, both=True)

    tail = _rail(width, flare, height, length)
    # The socket is `gap` taller, so its flare grows in proportion: its flanks stay parallel to the
    # tail's and the side clearance is `gap` at every height. With the tail's own flare the socket
    # flanks were steeper, the clearance closed toward the top, and past ~22 mm wide the tail's top
    # corners poked through the socket (found by the catalog demo's knob sweep).
    socket_flare = flare * (height + gap) / height
    socket = _rail(width + 2.0 * gap, socket_flare, height + gap, length + travel)
    spec = Spec("dovetail_pair", {
        "length": length, "travel": travel, "socket_len": length + travel, "gap": gap, "flare": flare,
        "tail_base_w": width, "tail_top_w": width + 2.0 * flare, "tail_h": height,
        "socket_mouth_w": width + 2.0 * gap, "socket_top_w": width + 2.0 * gap + 2.0 * socket_flare,
        "socket_h": height + gap, "undercut": flare - gap, "play": gap * height / flare,
    })
    return tail, socket, spec


# ---- components/joints/dovetail-slide-joint.py ----
# one dovetail section for every slide).
#
# A captured dovetail slide built whole — rail and carriage — with both travel limits in the print:
# a fixed end stop on the rail, and a sprung barb on a finger slit out of the carriage roof that
# clicks into a groove along the tail on assembly (the stop principle of telescoping_slide).


def dovetail_slide_joint(length, width=12.0, height=5.0, *, carriage_len=40.0, travel=None, flare=None, gap=None,
                         base_t=4.0, base_w=None, wall=4.0, roof=1.6, stop_len=4.0, finger_len=18.0, finger_w=None,
                         barb=None, slit=0.8, stop_margin=0.3, material="PLA", max_strain=None, label=None):
    """DOVETAIL SLIDE JOINT with its clearance and BOTH travel stops printed in: a rail with a
    dovetail tail and a carriage captured on it that slides along X, cannot lift off, and stops at each
    end of its ``travel``. Built on ``dovetail_pair`` (same section, same ``gap`` / ``flare`` rules; use
    that one for a bare tail + socket cutter in your own parts). Returns ``(rail, carriage, spec)``:

      - ``rail`` = a base plate ``base_t`` thick UNDER z=0 (x = -length/2 .. +length/2, ``base_w`` wide,
        default the carriage's width), the tail on z=0 (``width`` at its foot, ``flare`` wider each side at
        its top, ``height`` tall, the full length), a fixed END STOP block at the -X end (``stop_len`` long,
        as tall as the tail), and the STOP GROOVE along the middle of the tail's top face.
      - ``carriage`` = a block sitting ON the rail's base plane (sliding contact on z=0), ``carriage_len``
        long, the socket cut through it with ``gap`` of clearance on every flank and over the tail top,
        ``wall`` mm of side wall and a ``roof`` over the socket. A FINGER is slit out of that roof
        (``finger_len`` along X, ``finger_w`` wide, ``slit`` gaps, its root toward +X) and carries a BARB
        under its free end that rides in the groove. Built at REST: against the end stop, ``stop_margin``
        clear of it.
      - ``spec`` (print it): every number below plus the inputs — travel, travel_max, play (how far the
        carriage can lift before its flanks touch: gap * height / flare), rest_x (the carriage's -X face
        at rest), stop_x (the end stop's face), groove_x (x0, x1), groove_depth, groove_w, barb (how far
        the barb reaches below the tail top), engagement (barb - play: what still catches with the
        carriage lifted), finger_t (= roof), strain (the finger's, riding over the tail on assembly),
        max_strain, carriage_w, carriage_h, socket_top_w, socket_h, tail_top_w, base_w.

    Travel: from REST the carriage slides +X ``travel`` mm (default ``spec.travel_max``: until its +X face
    is flush with the rail's end, the whole carriage still on the tail) — there the barb's square face is
    ``stop_margin`` short of the groove's +X end; past rest toward -X it meets the end stop after
    ``stop_margin``. Assembly: slide the carriage on from the rail's
    +X end; the barb's ramp rides up onto the tail (the finger bends ``spec.barb``), then drops into the
    groove with a click. To take it off: lift the finger's free end (a small screwdriver in the slit across
    its tip) and slide the carriage out +X. Declare the motion with ``Slider(travel=(0, spec.travel),
    axis=(1, 0, 0))`` on the carriage.

    Clearance: ``gap`` (default PRINT_GAP 0.4) is the running clearance on the flanks and over the tail;
    0.2-0.3 slides tighter on a well-tuned printer, the default runs free on most. The barb reaches
    ``barb`` mm below the tail top (default: the play + 0.6, at least 1.0), so it still catches with the
    carriage lifted. The finger's strain (1.5 * roof * barb / (finger_len - barb length)^2) must stay
    inside ``flex_strain(material)`` (``max_strain`` overrides) or it is refused with the length that
    fits. Print the rail on its base plate and the carriage upright (base plane down): the socket's
    flanks lean ``atan(flare / height)`` off vertical and its ceiling bridges; the finger prints flat in
    the roof, its layers along its length.
    """
    import math
    from build123d import Box, Plane, Polygon, Pos, extrude
    ctx = _label_context(label)
    L, C = float(length), float(carriage_len)
    w, hgt = float(width), float(height)
    g = PRINT_GAP if gap is None else float(gap)
    fl_ = w * 0.25 if flare is None else float(flare)
    bt, wl, rf, S, fl, s, m = float(base_t), float(wall), float(roof), float(stop_len), float(finger_len), float(slit), float(stop_margin)
    for name, v in (("length", L), ("carriage_len", C), ("width", w), ("height", hgt), ("base_t", bt), ("wall", wl),
                    ("roof", rf), ("stop_len", S), ("finger_len", fl), ("slit", s)):
        if v <= 0:
            raise SelectionError(f"dovetail_slide_joint():{ctx} {name} must be > 0 (got {v:g}).")
    if m < 0 or g < 0:
        raise SelectionError(f"dovetail_slide_joint():{ctx} gap and stop_margin must be >= 0.")
    tail, _, dt = dovetail_pair(L, w, hgt, flare=fl_, gap=g, label=label)
    _, socket, _ = dovetail_pair(C + 2.0, w, hgt, flare=fl_, gap=g, label=label)
    play = dt.play
    sh = dt.socket_h
    cw = dt.socket_top_w + 2.0 * wl
    ch = sh + rf
    bw = cw if base_w is None else float(base_w)
    fw = min(6.0, 0.5 * dt.tail_top_w) if finger_w is None else float(finger_w)
    if fw + 2.0 * g > dt.tail_top_w - 1.0:
        raise SelectionError(f"dovetail_slide_joint():{ctx} finger_w {fw:g} leaves no tail top beside its groove "
                             f"(tail top {dt.tail_top_w:g} wide): keep finger_w <= {dt.tail_top_w - 1.0 - 2.0 * g:.2f}.")
    p = max(1.0, math.ceil((play + 0.6) * 10.0 - 1e-9) / 10.0) if barb is None else float(barb)
    if p - play < 0.3:
        raise SelectionError(f"dovetail_slide_joint():{ctx} a {p:g} mm barb keeps {p - play:.2f} mm of catch once the "
                             f"carriage lifts its {play:.2f} mm of play (need >= 0.3): use barb >= {play + 0.3:.2f}, "
                             "a smaller gap or a wider flare.")
    depth = p + 0.3
    if depth > hgt - 1.0:
        raise SelectionError(f"dovetail_slide_joint():{ctx} a {depth:.2f} mm groove leaves under 1 mm of a {hgt:g} mm "
                             "tail under it: make the tail taller or the play smaller.")
    bl = max(2.0, round(p + g + 1.0, 2))    # barb length along X: a 45° ramp as long as the barb is tall + 1 mm flat
    if bl >= fl - 4.0:
        raise SelectionError(f"dovetail_slide_joint():{ctx} finger_len {fl:g} is too short for its {bl:g} mm barb.")
    eps = flex_strain(material, max_strain)
    strain = 1.5 * rf * p / ((fl - bl) ** 2)
    if strain > eps + 1e-12:
        need = math.sqrt(1.5 * rf * p / eps) + bl
        raise SelectionError(
            f"dovetail_slide_joint():{ctx} riding the tail lifts the barb {p:g} mm and strains the {fl:g} mm finger "
            f"{100 * strain:.1f}% (limit {100 * eps:g}% for {material}): it cracks on assembly. Use finger_len >= "
            f"{need:.1f}, a thinner roof or a smaller barb.")
    e_root, e_front = 3.0, 2.0
    if C < fl + e_root + s + e_front - 1e-9:
        raise SelectionError(f"dovetail_slide_joint():{ctx} carriage_len {C:g} cannot hold a {fl:g} mm finger: need >= "
                             f"{fl + e_root + s + e_front:g}.")
    c0 = -L / 2.0 + S + m                     # carriage -X face at rest
    x_root = c0 + C - e_root
    x_tip = x_root - fl
    wall_end = 4.0                            # tail left beyond the groove's +X end: what the barb stops on
    # Full travel keeps the whole carriage on the tail (flush with the rail's +X end), and the groove
    # stops short of that end by wall_end.
    t_max = min(L / 2.0 - c0 - C, L / 2.0 - wall_end - m - bl - x_tip)
    if t_max <= 0:
        raise SelectionError(f"dovetail_slide_joint():{ctx} a {L:g} mm rail gives a {C:g} mm carriage no travel: "
                             f"lengthen the rail past {L - t_max + 5.0:.0f} mm.")
    T = t_max if travel is None else float(travel)
    if not 0 < T <= t_max + 1e-9:
        raise SelectionError(f"dovetail_slide_joint():{ctx} travel {T:g} must be in (0, {t_max:.2f}] for a {L:g} mm rail "
                             f"and a {C:g} mm carriage (or lengthen the rail).")
    xg0, xg1 = x_tip - m - 1.0, x_tip + bl + T + m
    gw = fw + 2.0 * g

    def box(x0, x1, y0, y1, z0, z1):
        return Pos((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0) * Box(x1 - x0, y1 - y0, z1 - z0)

    rail = box(-L / 2.0, L / 2.0, -bw / 2.0, bw / 2.0, -bt, 0.0) + tail
    rail = rail + box(-L / 2.0, -L / 2.0 + S, -bw / 2.0, bw / 2.0, 0.0, hgt)
    rail = rail - box(xg0, xg1, -gw / 2.0, gw / 2.0, hgt - depth, hgt + 1.0)

    carriage = box(c0, c0 + C, -cw / 2.0, cw / 2.0, 0.0, ch)
    carriage = carriage - Pos(c0 + C / 2.0, 0, 0) * socket
    z_s0, z_s1 = sh - 0.5, ch + 1.0
    for y0, y1 in ((fw / 2.0, fw / 2.0 + s), (-fw / 2.0 - s, -fw / 2.0)):
        carriage = carriage - box(x_tip - s, x_root, y0, y1, z_s0, z_s1)
    carriage = carriage - box(x_tip - s, x_tip, -fw / 2.0 - s, fw / 2.0 + s, z_s0, z_s1)
    zb = hgt - p
    ramp = p + g                              # the ramp drops the barb's full height at 45°
    barb_prof = Plane.XZ * Polygon([(x_tip, sh + 0.5), (x_tip, sh), (x_tip + ramp, zb), (x_tip + bl, zb),
                                    (x_tip + bl, sh + 0.5)], align=None)
    carriage = carriage + extrude(barb_prof, amount=fw / 2.0, both=True)
    if label:
        rail.label = f"{label}_rail"
        carriage.label = f"{label}_carriage"
    spec = Spec("dovetail_slide_joint", {
        "length": L, "width": w, "height": hgt, "flare": fl_, "gap": g, "play": play, "travel": T, "travel_max": t_max,
        "carriage_len": C, "carriage_w": cw, "carriage_h": ch, "base_t": bt, "base_w": bw, "stop_len": S,
        "stop_x": -L / 2.0 + S, "rest_x": c0, "stop_margin": m, "groove_x": (xg0, xg1), "groove_depth": depth,
        "groove_w": gw, "finger_len": fl, "finger_w": fw, "finger_t": rf, "slit": s, "barb": p, "barb_len": bl,
        "engagement": p - play, "strain": strain, "max_strain": eps, "material": str(material).upper(),
        "socket_top_w": dt.socket_top_w, "socket_h": sh, "tail_top_w": dt.tail_top_w,
    })
    return rail, carriage, spec
# ---- components/joints/telescoping-slide.py ----
# A printed full-extension drawer runner: an I-section slider between two C-channels, each stage
# stopped at half the travel by a barb in a groove (a sprung one that snaps in on assembly toward
# the fixed side, a fixed one toward the moving side, whose groove the drawer front closes).

import math


def _tsl_box(x0, x1, y0, y1, z0, z1):
    from build123d import Box, Pos
    xa, xb = min(x0, x1), max(x0, x1)
    ya, yb = min(y0, y1), max(y0, y1)
    za, zb = min(z0, z1), max(z0, z1)
    return Box(xb - xa, yb - ya, zb - za).moved(Pos((xa + xb) / 2.0, (ya + yb) / 2.0, (za + zb) / 2.0))


def telescoping_slide(length, *, travel=None, moving_length=None, side=1, flange=8.0, web=3.0, flange_t=2.0,
                      lip=2.2, back=1.2, gap=0.3, run_gap=0.4, finger_length=14.0, finger_t=1.0, barb=0.7,
                      stop_margin=0.3, material="PLA", max_strain=None, label=None):
    """TELESCOPING SLIDE (a printed full-extension drawer runner): an I-section
    SLIDER rides between a FIXED C-channel (on the cabinet wall) and a MOVING C-channel (on the
    drawer side). The drawer runs out ``travel`` mm — half on the slider, half with it — so it
    clears the cabinet almost completely, and both stages stop at half the travel. Built CLOSED,
    in one frame: the slide runs along Y, the drawer pulls out toward -Y; the rail centre is at
    z=0; x=0 is the mid-plane of the ``run_gap`` between the two channels, the fixed side toward
    +X (``side=-1`` mirrors everything: fixed toward -X). Y runs from 0 (front) to ``length``.
    Returns ``(fixed_rail, moving_rail, slider, spec)``:

      - ``fixed_rail`` = ``safe_union`` it onto the fixed wall: a C-channel from x = run_gap/2 out
        to ``spec.band`` + 0.5 (the wall's inner face belongs at x = ``spec.band``; the extra 0.5
        is the overlap), y 0..``length``, ``spec.half_height`` above and below z=0, already cut
        with the flange pocket, the web slot and the STOP GROOVE in the pocket's back face from
        y = ``spec.fixed_stop_y`` to the back. Its front end is open: the slider goes in there.
      - ``moving_rail`` = the mirror channel for the drawer side (x from -run_gap/2 to
        -(``spec.band`` + 0.5)), y 0..``moving_length`` (default length - run_gap), with its
        stop groove from the FRONT to y = ``spec.moving_stop_y``. The drawer's front must close
        this channel's front end (y=0), or the slider can slide out of it forward.
      - ``slider`` = a separate body: web across the gap, a flange in each pocket, y 1..length-1.
        Its fixed-side flange carries a SPRUNG BARB on a slit finger (``finger_length`` along Y,
        ``finger_t`` thick): pushed in from the front it rides the pocket's back face, then snaps
        into the stop groove; its moving-side flange carries a FIXED BARB running in the moving
        rail's groove.
      - ``spec`` (print it): every field below plus the inputs. ``spec.slider_out`` and
        ``spec.moving_out`` are the Locations of the slider and the drawer fully out.

    Stops: the sprung barb's square face meets the end of the fixed rail's groove when the slider
    has run ``spec.stage`` (= travel / 2) out; the fixed barb meets the end of the moving rail's
    groove when the drawer has run ``spec.stage`` out on the slider — ``stop_margin`` past each,
    so a part posed at exactly full extension is clear. Assembly: slider into the moving rail
    from its front, the drawer front on, then the drawer + sliders into the cabinet from the
    front (the barb clicks in). To take it out again, press the finger in through the groove.

    Fits: ``gap`` = clearance round each flange in its pocket and round the web in its slot,
    ``run_gap`` between the two channels. The finger bends by about ``barb`` - ``gap`` on
    assembly; its strain (1.5 * finger_t * that / finger_length^2) must stay inside
    ``flex_strain(material)`` or ``max_strain``. Printing: the channels run along Y with their
    openings facing each other — print the cabinet wall and the drawer side standing (Y up or Y
    along the bed both work; the pocket roofs are short bridges); print the slider lying on a
    flange.
    """
    from build123d import BuildSketch, Plane, Polygon, Pos, extrude
    ctx = _label_context(label)
    Lf = float(length)
    if side not in (1, -1):
        raise SelectionError(f"telescoping_slide():{ctx} side must be 1 or -1 (got {side!r}).")
    sd = float(side)
    fh, wh, ft = float(flange), float(web), float(flange_t)
    lp, bk, g, rg = float(lip), float(back), float(gap), float(run_gap)
    Lm = Lf - rg if moving_length is None else float(moving_length)
    fl, fft, bb, mg = float(finger_length), float(finger_t), float(barb), float(stop_margin)
    for name, v in (("length", Lf), ("flange", fh), ("web", wh), ("flange_t", ft), ("lip", lp), ("back", bk),
                    ("gap", g), ("run_gap", rg), ("finger_length", fl), ("finger_t", fft), ("barb", bb)):
        if v <= 0:
            raise SelectionError(f"telescoping_slide():{ctx} {name} must be > 0 (got {v:g}).")
    if wh + 2.0 * g >= fh:
        raise SelectionError(f"telescoping_slide():{ctx} web {wh:g} must be < flange {fh:g} - 2 * gap "
                             f"({fh - 2.0 * g:g}): the lips need something to hold.")
    if fft >= ft:
        raise SelectionError(f"telescoping_slide():{ctx} finger_t {fft:g} must be < flange_t {ft:g}.")
    if bb <= g:
        raise SelectionError(f"telescoping_slide():{ctx} barb {bb:g} must reach past the pocket clearance "
                             f"gap {g:g}, or it never catches.")
    if Lm > Lf:
        raise SelectionError(f"telescoping_slide():{ctx} moving_length {Lm:g} must be <= length {Lf:g}.")
    finger_tip = Lf - 3.0
    barb_face = finger_tip - 3.0
    inner_barb = 5.0
    t_max = min(2.0 * (barb_face - 3.0 - mg), 2.0 * (Lm - 3.0 - inner_barb - mg), 2.0 * (finger_tip - fl - 4.0))
    tr = (Lm - 8.0) if travel is None else float(travel)
    tr = min(tr, t_max) if travel is None else tr
    if not (0 < tr <= t_max):
        raise SelectionError(f"telescoping_slide():{ctx} travel {tr:g} must be > 0 and <= {t_max:.1f} for "
                             f"length {Lf:g}: each stage runs travel/2 and must stay engaged.")
    budget = flex_strain(material, max_strain)
    bend = bb - g
    strain = 1.5 * fft * bend / (fl * fl)
    if strain > budget:
        need = math.sqrt(1.5 * fft * bend / budget)
        raise SelectionError(f"telescoping_slide():{ctx} the finger bends {strain * 100:.2f}% on assembly, over the "
                             f"{budget * 100:g}% budget for {material}; use finger_length >= {need:.1f} mm, a thinner "
                             f"finger_t or a smaller barb.")
    stage = tr / 2.0
    u0 = rg / 2.0
    cav_in = u0 + lp
    cav_out = cav_in + ft + 2.0 * g
    band = cav_out + bk
    hh = fh / 2.0 + g + bk
    f0, f1 = cav_in + g, cav_out - g
    bz0, bz1 = fh / 2.0 * 0.55, fh / 2.0 * 0.92          # barb band, in the upper part of the flange
    fixed_stop = barb_face - stage - mg
    moving_stop = inner_barb + stage + mg

    def x(u):
        return sd * u

    def channel(y0, y1, s):
        """C-channel solid on the s (+1 fixed / -1 moving) side, pocket and slot cut."""
        r = _tsl_box(x(s * u0), x(s * (band + 0.5)), y0, y1, -hh, hh)
        r = safe_cut(r, _tsl_box(x(s * cav_in), x(s * cav_out), y0 - 1.0, y1 + 1.0, -fh / 2.0 - g, fh / 2.0 + g),
                     label="flange pocket")
        return safe_cut(r, _tsl_box(0.0, x(s * (cav_in + 0.1)), y0 - 1.0, y1 + 1.0, -wh / 2.0 - g, wh / 2.0 + g),
                        label="web slot")

    fixed = channel(0.0, Lf, 1.0)
    fixed = safe_cut(fixed, _tsl_box(x(cav_out - 0.01), x(cav_out + bb + 0.1), fixed_stop, Lf + 1.0,
                                     bz0 - g, bz1 + g), label="stop groove")
    moving = channel(0.0, Lm, -1.0)
    moving = safe_cut(moving, _tsl_box(x(-(cav_out - 0.01)), x(-(cav_out + 0.6)), -1.0, moving_stop,
                                       bz0 - g, bz1 + g), label="stop groove")

    ys0, ys1 = 1.0, Lf - 1.0
    sl = _tsl_box(x(-f0 - 0.01), x(f0 + 0.01), ys0, ys1, -wh / 2.0, wh / 2.0)
    sl = safe_union(sl, _tsl_box(x(f0), x(f1), ys0, ys1, -fh / 2.0, fh / 2.0),
                    _tsl_box(x(-f0), x(-f1), ys0, ys1, -fh / 2.0, fh / 2.0), label="slider")
    fy0 = finger_tip - fl
    xin, xout = x(f0 - 0.1), x(f1 + 0.1)
    ztop = fh / 2.0 + 0.1
    sl = safe_cut(sl, _tsl_box(xin, xout, fy0, finger_tip + 0.4, wh / 2.0, wh / 2.0 + 0.4), label="finger slit")
    sl = safe_cut(sl, _tsl_box(xin, xout, finger_tip, finger_tip + 0.4, wh / 2.0, ztop), label="finger tip slit")
    sl = safe_cut(sl, _tsl_box(xin, x(f1 - fft), fy0, finger_tip + 0.4, wh / 2.0, ztop), label="finger relief")
    with BuildSketch(Plane.XY.offset(bz0)) as barb_profile:
        Polygon((x(f1 - 0.01), barb_face), (x(f1 + bb), barb_face), (x(f1 + bb), barb_face + 1.5),
                (x(f1 - 0.01), finger_tip), align=None)
    sl = safe_union(sl, extrude(barb_profile.sketch, amount=bz1 - bz0), label="sprung barb")
    sl = safe_union(sl, _tsl_box(x(-(f1 - 0.01)), x(-(f1 + 0.6)), inner_barb - 3.0, inner_barb, bz0, bz1),
                    label="fixed barb")

    spec = Spec("telescoping_slide", {
        "length": Lf, "moving_length": Lm, "travel": tr, "stage": stage, "side": side, "band": band,
        "half_height": hh, "run_gap": rg, "gap": g, "flange": fh, "web": wh, "flange_t": ft, "lip": lp,
        "back": bk, "finger_length": fl, "finger_t": fft, "barb": bb, "stop_margin": mg, "material": material,
        "slider_y": (ys0, ys1), "fixed_stop_y": fixed_stop, "moving_stop_y": moving_stop,
        "finger_strain": strain, "finger_strain_max": budget, "travel_max": t_max,
        "slider_out": Pos(0.0, -stage, 0.0), "moving_out": Pos(0.0, -tr, 0.0),
    })
    return fixed, moving, sl, spec


from build123d import Pos


# Hole diameters (mm) per screw and per way of seating it, for FDM-printed plastic:
#   self-tap  = pilot the screw forms its own thread in (CNC Kitchen / common FDM practice:
#               ~0.85 x nominal; PETG a touch smaller, PLA a touch larger).
#   heat-set  = install hole for a brass heat-set insert: heat_set_boss's HEAT_SET_HOLE (CNC Kitchen
#               standard inserts: straight hole, no taper, ~1 mm deeper than the insert).
#   through   = clearance hole, ISO 273 "medium".
# "heat-set" holes are heat_set_boss's HEAT_SET_HOLE (standard inserts), read at call time — one table.
STANDOFF_HOLE = {
    "self-tap": {"M2": 1.7, "M2.5": 2.1, "M3": 2.6, "M4": 3.5},
    "through":  {"M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5},
}

# Default post outer diameter (mm) per screw for self-tap and through posts (two perimeters and
# more around the hole). A heat-set post takes heat_set_boss's HEAT_SET_BOSS_MIN_OD instead —
# 1.2 mm of plastic outside the insert's knurl, which these left at 0.75-0.95 for M2-M3.
STANDOFF_OD = {"M2": 5.0, "M2.5": 5.5, "M3": 6.5, "M4": 8.5, "M5": 10.0}

# Mounting patterns. ``points`` are hole centres (mm) in the pattern's own frame:
#   origin "corner" = the BOARD's lower-left corner is at (0, 0), +X along the board's long
#                     edge, +Y along its short edge (``size`` = board width x depth);
#   origin "center" = the pattern is centred on (0, 0) (motors, fans, VESA).
# ``screw`` = the usual screw; ``bore`` = centre pilot/opening Ø the mating part wants cut
# (motor pilot boss, fan blade opening) or None. One ``source`` comment per entry.
# Connectors on a board's EDGES, for the wall openings around a mounted board: per board, a list of
# ``{"edge", "kind", "at", "z", "w", "h"}`` — the edge they exit ("-y" = the long edge at y=0 in the
# pattern's corner frame, "+x" = the short edge at x=size[0] …), the PORT_OPENINGS kind (or a custom
# (w, h, r) tuple), the connector CENTRE along that edge (mm from the frame origin along it) and the
# centre height ``z`` above the PCB TOP surface (negative = below the board), with the connector
# body's own width/height for keep-outs. Read with ``board_ports("rpi4")``; the frame is the one
# ``standoffs(pattern)`` uses, so ``x = origin_x + at`` lands the opening over the connector.
BOARD_PORTS = {
    # Raspberry Pi 4 Model B — mechanical drawing (Raspberry Pi Trading, 2019). USB-C / micro-HDMI /
    # AV jack along the y=0 long edge (x from the left edge); USB stacks and RJ45 on the x=85 short
    # edge (y from the bottom edge); microSD under the board on the x=0 edge. Centre heights are
    # body centres above the PCB top. Verify against your board revision before cutting.
    "rpi4": [
        {"edge": "-y", "kind": "usb-c",      "at": 11.2,  "z": 1.6,  "w": 9.0,  "h": 3.2},
        {"edge": "-y", "kind": "micro-hdmi", "at": 26.0,  "z": 1.5,  "w": 7.5,  "h": 3.0},
        {"edge": "-y", "kind": "micro-hdmi", "at": 39.5,  "z": 1.5,  "w": 7.5,  "h": 3.0},
        {"edge": "-y", "kind": "audio-3.5",  "at": 54.0,  "z": 3.0,  "w": 6.0,  "h": 6.0},
        {"edge": "+x", "kind": "usb-a-dual", "at": 9.0,   "z": 7.8,  "w": 13.1, "h": 15.6},
        {"edge": "+x", "kind": "usb-a-dual", "at": 27.0,  "z": 7.8,  "w": 13.1, "h": 15.6},
        {"edge": "+x", "kind": "rj45",       "at": 45.75, "z": 6.75, "w": 16.0, "h": 13.5},
        {"edge": "-x", "kind": "micro-sd",   "at": 28.0,  "z": -1.6, "w": 12.0, "h": 1.5},
    ],
}


def board_ports(board="rpi4"):
    """The edge connectors of a known board (BOARD_PORTS), as a list of dicts in the
    ``standoffs(pattern)`` corner frame — one ``port_cutout(p["kind"], WALL)`` per entry, placed
    on the wall that faces ``p["edge"]`` at ``p["at"]`` along it and ``PCB_TOP + p["z"]`` up."""
    if board not in BOARD_PORTS:
        raise SelectionError(f"board_ports(): unknown board '{board}'; known: {list(BOARD_PORTS)}.")
    return [dict(p) for p in BOARD_PORTS[board]]


MOUNT_PATTERNS = {
    # Raspberry Pi 3B / 3B+ / 4B / 5 mechanical drawings: 85 x 56 board, holes Ø2.7 on a
    # 58 x 49 grid, 3.5 mm in from the left edge and from each long edge.
    "rpi": {"origin": "corner", "size": (85.0, 56.0), "screw": "M2.5", "bore": None,
            "points": [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]},
    # Raspberry Pi Zero / Zero 2 W drawing: 65 x 30 board, holes Ø2.75 on a 58 x 23 grid, 3.5 mm in.
    "rpi-zero": {"origin": "corner", "size": (65.0, 30.0), "screw": "M2.5", "bore": None,
                 "points": [(3.5, 3.5), (61.5, 3.5), (3.5, 26.5), (61.5, 26.5)]},
    # Arduino Uno R3 Eagle board drawing (68.6 x 53.3): holes Ø3.2 at (14.0, 2.5), (15.3, 50.7),
    # (66.1, 7.6), (66.1, 35.5) from the lower-left corner (USB/jack on the LEFT edge).
    "arduino-uno": {"origin": "corner", "size": (68.6, 53.3), "screw": "M3", "bore": None,
                    "points": [(14.0, 2.5), (15.3, 50.7), (66.1, 7.6), (66.1, 35.5)]},
    # NEMA 17 (ICS 16-2001): 42.3 mm face, M3 holes on a 31.0 mm square, Ø22 pilot boss -> Ø22.5 opening.
    "nema17": {"origin": "center", "size": (42.3, 42.3), "screw": "M3", "bore": 22.5,
               "points": [(-15.5, -15.5), (15.5, -15.5), (-15.5, 15.5), (15.5, 15.5)]},
    # NEMA 23 (ICS 16-2001): 56.4 mm face, holes Ø5.0 on a 47.14 mm square, Ø38.1 pilot boss -> Ø38.5.
    "nema23": {"origin": "center", "size": (56.4, 56.4), "screw": "M4", "bore": 38.5,
               "points": [(-23.57, -23.57), (23.57, -23.57), (-23.57, 23.57), (23.57, 23.57)]},
    # VESA MIS-D 75 / 100 (FDMI): M4 on a 75 / 100 mm square.
    "vesa75": {"origin": "center", "size": (75.0, 75.0), "screw": "M4", "bore": None,
               "points": [(-37.5, -37.5), (37.5, -37.5), (-37.5, 37.5), (37.5, 37.5)]},
    "vesa100": {"origin": "center", "size": (100.0, 100.0), "screw": "M4", "bore": None,
                "points": [(-50.0, -50.0), (50.0, -50.0), (-50.0, 50.0), (50.0, 50.0)]},
    # Axial fans (common datasheets, e.g. Noctua / Sunon): frame, hole square, blade opening.
    "fan40": {"origin": "center", "size": (40.0, 40.0), "screw": "M3", "bore": 38.5,
              "points": [(-16.0, -16.0), (16.0, -16.0), (-16.0, 16.0), (16.0, 16.0)]},
    "fan60": {"origin": "center", "size": (60.0, 60.0), "screw": "M4", "bore": 57.0,
              "points": [(-25.0, -25.0), (25.0, -25.0), (-25.0, 25.0), (25.0, 25.0)]},
    "fan80": {"origin": "center", "size": (80.0, 80.0), "screw": "M4", "bore": 77.0,
              "points": [(-35.75, -35.75), (35.75, -35.75), (-35.75, 35.75), (35.75, 35.75)]},
    "fan120": {"origin": "center", "size": (120.0, 120.0), "screw": "M4", "bore": 117.0,
               "points": [(-52.5, -52.5), (52.5, -52.5), (-52.5, 52.5), (52.5, 52.5)]},
}


def _mount_pattern(pattern, fn, label):
    """Resolve ``pattern`` (a MOUNT_PATTERNS key or a list of (x, y)) to (points, default_screw, bore)."""
    if isinstance(pattern, str):
        if pattern not in MOUNT_PATTERNS:
            raise SelectionError(f"{fn}():{_label_context(label)} unknown pattern '{pattern}'; use one of {list(MOUNT_PATTERNS)} or pass [(x, y), ...].")
        entry = MOUNT_PATTERNS[pattern]
        return list(entry["points"]), entry["screw"], entry["bore"]
    try:
        points = [(float(p[0]), float(p[1])) for p in pattern]
    except Exception:
        raise SelectionError(f"{fn}():{_label_context(label)} pattern must be a MOUNT_PATTERNS key or a list of (x, y) points.")
    if not points:
        raise SelectionError(f"{fn}():{_label_context(label)} pattern has no points.")
    return points, "M3", None


def _mount_hole_d(kind, screw, fn, label):
    kinds = ["self-tap", "heat-set", "through"]
    if kind not in kinds:
        raise SelectionError(f"{fn}():{_label_context(label)} unknown kind '{kind}'; use one of {kinds}.")
    table = HEAT_SET_HOLE if kind == "heat-set" else STANDOFF_HOLE[kind]
    if screw not in table:
        raise SelectionError(f"{fn}():{_label_context(label)} no {kind} hole size for '{screw}'; use one of {list(table)}.")
    return table[screw]


def _mount_holes(points, diameter, z0, z1):
    """One cutter: a cylinder Ø ``diameter`` from z0 to z1 at every point (fused)."""
    from build123d import Cylinder
    h = z1 - z0
    tool = None
    for x, y in points:
        c = Pos(x, y, z0 + h / 2.0) * Cylinder(diameter / 2.0, h)
        tool = c if tool is None else tool + c
    return tool


def standoffs(pattern="rpi", *, height=5.0, screw=None, kind="self-tap", od=None, below=None, through=2.0, label=None):
    """Bored STANDOFF POSTS for a board on a plate + the matching HOLE cutter, along local +Z.

    Returns ``(posts, cutter)``:
      - ``posts``  = one post per hole of ``pattern``: a cylinder Ø ``od`` standing on z=0 up to
        z=``height``, bored full height with the hole for ``kind`` — ``safe_union`` it onto the
        plate (the plate's top face at the posts' z=0). Posts are disjoint solids; the union
        with the plate joins them.
      - ``cutter`` = the same holes, from z=``height + through`` down to z=``-below`` —
        ``safe_cut`` it from the plate when the screw must reach INTO/THROUGH the plate.
        ``below`` defaults to 10 mm for kind "through" (a bolt passes the plate; overshoot under
        a plate is harmless, pass the plate thickness to be exact) and 0 otherwise.

    ``kind``: "self-tap" (default; the screw cuts its own thread in the post), "heat-set"
    (brass insert install hole, insert pressed in with a soldering iron, M2–M5) or "through"
    (clearance hole: the post is a spacer, a bolt passes through into a nut). Hole sizes in
    STANDOFF_HOLE, default post Ø in STANDOFF_OD (heat-set: heat_set_boss's HEAT_SET_BOSS_MIN_OD, 1.2 mm
    outside the insert's knurl; thinner warns ``heat-set-thin-boss``).
    ``screw`` defaults to the pattern's usual screw (Pi "M2.5", Uno "M3", NEMA 17 "M3"…).

    ``pattern`` = a MOUNT_PATTERNS key or your own ``[(x, y), ...]`` (mm). Board patterns
    ("rpi", "rpi-zero", "arduino-uno") are in BOARD coordinates: the board's lower-left corner
    at (0, 0), so ``MOUNT_PATTERNS[k]["size"]`` is the board and the posts land under its
    holes — move posts + cutter together to put the board where you want it. Motor / fan /
    VESA patterns are centred on (0, 0).

    Print the plate flat with posts up (no support). A post is only as strong as its wall:
    keep ``od - hole`` >= 3 mm (two perimeters a side); a heat-set insert also wants the hole
    ~1 mm deeper than the insert, which a full-height bore gives.
    """
    from build123d import Cylinder
    if height <= 0:
        raise SelectionError(f"standoffs():{_label_context(label)} height must be > 0.")
    points, default_screw, _bore = _mount_pattern(pattern, "standoffs", label)
    screw = default_screw if screw is None else screw
    hole_d = _mount_hole_d(kind, screw, "standoffs", label)
    if kind == "heat-set":
        # heat_set_boss's tables (resolved at call time): the wall that matters is outside the insert.
        boss_min = HEAT_SET_BOSS_MIN_OD.get(screw, hole_d + 3.2)
        post_d = float(od) if od is not None else boss_min
        knurl = HEAT_SET_INSERT_OD.get(screw)
        if knurl is not None and post_d < knurl + 2.4 - 1e-9:
            _note("heat-set-thin-boss", f"standoffs{_label_context(label)}: post od {post_d:g} leaves "
                  f"{(post_d - knurl) / 2.0:.2f} mm outside the {screw} insert's knurl (want >= 1.2): it bulges or "
                  f"splits as the insert melts in — use od >= {boss_min}.", label)
    else:
        post_d = float(od) if od is not None else STANDOFF_OD.get(screw, hole_d + 3.2)
    if post_d <= hole_d + 1.6:
        raise SelectionError(f"standoffs():{_label_context(label)} post od {post_d} leaves under 0.8 mm of wall around a Ø{hole_d} hole; use od >= {hole_d + 3.0:.1f}.")
    bore_below = float(below) if below is not None else (10.0 if kind == "through" else 0.0)
    if bore_below < 0:
        raise SelectionError(f"standoffs():{_label_context(label)} below must be >= 0.")
    posts = None
    for x, y in points:
        post = Pos(x, y, height / 2.0) * Cylinder(post_d / 2.0, height)
        post = post - (Pos(x, y, height / 2.0) * Cylinder(hole_d / 2.0, height + 2.0))
        posts = post if posts is None else posts + post
    cutter = _mount_holes(points, hole_d, -bore_below, height + through)
    return posts, cutter


def hole_pattern(pattern, *, screw=None, kind="through", depth=10.0, through=2.0, bore=True, label=None):
    """HOLE cutter for a standard mounting pattern, opening at local z=0 and going DOWN (-Z).

    Returns one cutter: a hole per point of ``pattern`` (Ø per ``kind``/``screw``, see
    STANDOFF_HOLE), from z=``through`` (so it cuts the surface clean) down to z=``-depth``,
    plus — when ``bore`` is True and the pattern has one — the centre opening the mating part
    needs (NEMA pilot boss, fan blade opening). ``safe_cut`` it from the face the motor / fan /
    arm / board bolts to. ``kind`` "through" (default) = clearance holes for bolts; "self-tap"
    = pilots for the part's own screws cutting into the plastic (how a 40 mm fan is usually
    fixed); "heat-set" = insert holes.

    ``pattern`` = a MOUNT_PATTERNS key ("nema17", "fan40", "vesa100", "rpi", …) or your own
    ``[(x, y), ...]`` (mm). Motor / fan / VESA patterns are centred on (0, 0); board patterns
    put the board's lower-left corner at (0, 0) (see MOUNT_PATTERNS). A hole through a wall
    thinner than ``depth`` is simply through; set ``depth`` for a blind pilot.
    """
    if depth <= 0:
        raise SelectionError(f"hole_pattern():{_label_context(label)} depth must be > 0.")
    points, default_screw, centre_d = _mount_pattern(pattern, "hole_pattern", label)
    screw = default_screw if screw is None else screw
    hole_d = _mount_hole_d(kind, screw, "hole_pattern", label)
    tool = _mount_holes(points, hole_d, -depth, through)
    if bore and centre_d:
        tool = tool + _mount_holes([(0.0, 0.0)], centre_d, -depth, through)
    return tool
# ---- components/quick-release/bayonet.py ----
# Reference (geometry and default dimensions modelled from it; no code copied):
#   CameronBrooks11/bayonet-lock-scad v0.11.1, https://github.com/CameronBrooks11/bayonet-lock-scad
#   (bayonet_lock.scad, MIT License) — itself a rewrite of xavierasx's "bayonet Lock Connector
#   library V2.1", https://www.thingiverse.com/thing:6536797 (CC BY).
#   Taken from it: spherical pins on the plug tube at the interface radius, a channel per pin of a
#   round entry shaft from the mouth + a toroidal sweep, the detent post left standing in the
#   channel just short of the locked pin, the sweep-entry / notch angle formulas (outer pins), the
#   shell = 2 * pin_r default, allowance 0.2, depth = height / 2, and the reference's input checks.

import math


def _bay_torus(radius, tube_r, z, start, arc):
    """A circle of `tube_r` at (radius, z) revolved about Z over `arc` degrees from `start` (CCW)."""
    from build123d import Axis, Circle, Plane, Pos, Rot, revolve
    return Rot(Z=start) * revolve(Plane.XZ * Pos(radius, z) * Circle(tube_r), axis=Axis.Z, revolution_arc=arc)


def _bay_at(angle, radius, z):
    """The Location of a point at polar (angle deg, radius) and height z."""
    from build123d import Pos
    a = math.radians(angle)
    return Pos(radius * math.cos(a), radius * math.sin(a), z)


def bayonet(diameter, *, pins=None, pin_angles=None, pin_r=1.0, sweep=30.0, height=10.0, depth=None, shell=None,
            gap=0.2, turn="CW", label=None):
    """BAYONET (push-and-twist lock with a click): a round PLUG carrying SPHERICAL pins
    drops into a SOCKET, each pin down an axial entry shaft, then turns ``sweep`` degrees along a
    round toroidal channel and clicks over a small DETENT post into its locked spot at the
    channel's end. Locked, a pull is held by the channel's ceiling and turning back must push the
    pin over the post again. Modelled on the parametric OpenSCAD bayonet-lock library
    (CameronBrooks11/bayonet-lock-scad, outer pins). Built LOCKED, in one frame: axis Z, the
    socket's MOUTH face is z=0 with the socket material below (z<0), the plug comes in from +Z.
    Returns ``(plug, socket_cut, spec)``:

      - ``plug`` = the coupling tube, outer radius ``spec.plug_r`` (= diameter/2 - gap/2), bore
        ``spec.plug_bore_r`` (= diameter/2 - shell), from its tip at z=-``height`` up to z=+1,
        with one sphere of ``pin_r`` per pin centred on its outer surface at z=``spec.pin_z``
        (= -depth). ``safe_union`` it onto the part that carries it (a cap, a lid): that part's
        face — the SHOULDER — sits on the socket's mouth at z=0.
      - ``socket_cut`` = ``safe_cut`` it from the socket part: the bore (radius ``spec.bore_r`` =
        diameter/2 + gap/2) down to z=-``height`` (cut deeper or through yourself), and per pin a
        channel of radius ``spec.channel_r`` (= pin_r + gap/2): the entry shaft from above the mouth
        down to z=-depth with a round end, the torus from the shaft round past the locked pin, and
        the detent post (radius ``gap``, ``2*channel_r`` tall) left standing in it. The socket part
        must be solid from z=0 down to -``height`` out to Ø ``spec.socket_od_min`` (= diameter +
        2*shell); the channel reaches ``spec.channel_outer_r``.
      - ``spec`` (print it): every field below plus the inputs.

    Pins: ``pins`` evenly spaced (default 3, the first on +X), or ``pin_angles`` (deg) outright — an
    unequal pattern keys the coupling to one locked orientation (``spec.keyed``). ``sweep`` must be
    under the smallest gap between pins. ``turn``: "CW" locks clockwise seen from +Z (the plug's
    side), "CCW" the other way. Pin ``k`` is locked at ``spec.lock_angles[k]`` and enters at
    ``spec.entry_angles[k]`` (lock + sweep for CW, - for CCW); ``spec.entry`` is the Location that
    poses the built (locked) plug at the entry angle, where it pulls straight out.

    How it holds: locked, each pin sits in the torus with ``gap``/2 of clearance all round; a pull
    is taken by the channel's round ceiling, and turning back runs the pin into the detent post,
    which stands ``spec.detent_bite`` (= gap) into its path — the click. The post sits at
    ``spec.notch_angle`` from the locked pin toward the entry (``spec.detent_angles``). The
    reference's empirical angle factors are validated for gap 0.1..0.4 and pin_r 0.5..3.

    Printing (the reference's shape, kept): the socket prints mouth-up — the channel's round
    ceiling is a small arch, usually fine unsupported; the plug prints tip-up with each pin's
    lower half an overhang (a sphere's underside reaches horizontal) — print slowly or orient the
    pins on the bed side. The detent post is only ``2*gap`` wide: it prints as a slight ridge on
    the channel's outer wall, and the click it gives is gentle.
    """
    from build123d import Cylinder, Pos, Rot, Sphere
    ctx = _label_context(label)
    D = float(diameter)
    R = D / 2.0
    p, sw, H, a = float(pin_r), float(sweep), float(height), float(gap)
    E = H / 2.0 if depth is None else float(depth)
    sh = 2.0 * p if shell is None else float(shell)
    if turn not in ("CW", "CCW"):
        raise SelectionError(f"bayonet():{ctx} turn must be \"CW\" or \"CCW\" (got {turn!r}).")
    if pins is not None and pin_angles is not None:
        raise SelectionError(f"bayonet():{ctx} give pins or pin_angles, not both.")
    if pin_angles is not None:
        angles = [float(x) for x in pin_angles]
        if not angles:
            raise SelectionError(f"bayonet():{ctx} pin_angles must list at least one angle.")
    else:
        n = 3 if pins is None else int(pins)
        if pins is not None and (n != pins or n < 1):
            raise SelectionError(f"bayonet():{ctx} pins must be a whole number >= 1 (got {pins!r}).")
        angles = [360.0 / n * k for k in range(n)]
    if D <= 0 or p <= 0 or H <= 0:
        raise SelectionError(f"bayonet():{ctx} diameter, pin_r and height must be > 0.")
    if a < 0:
        raise SelectionError(f"bayonet():{ctx} gap must be >= 0.")
    if not 0 < E < H:
        raise SelectionError(f"bayonet():{ctx} depth {E:g} must be > 0 and < height {H:g}.")
    if sh < p + a / 2.0 - 1e-9:
        raise SelectionError(f"bayonet():{ctx} shell {sh:g} must be >= pin_r + gap/2 ({p + a / 2.0:g}): the channel "
                             "would break through the socket's outside.")
    if sh >= R:
        raise SelectionError(f"bayonet():{ctx} shell {sh:g} leaves no bore in a Ø{D:g} plug: use shell < {R:g}.")

    def sep(x, y):
        d = abs((x - y) % 360.0)
        return min(d, 360.0 - d)
    if len(angles) < 2:
        min_gap = 360.0
    else:
        min_gap = min(min((y - x) % 360.0 for y in angles if sep(x, y) > 1e-6) for x in angles)
    if not 0 < sw < min_gap:
        raise SelectionError(f"bayonet():{ctx} sweep {sw:g} must be > 0 and < the smallest gap between pins "
                             f"({min_gap:g}) or neighbouring channels run into each other: use sweep < {min_gap:g}.")
    order = 0
    for x in angles:
        r_ = x - angles[0]
        if all(any(sep(y + r_, q) < 1e-6 for q in angles) for y in angles):
            order += 1

    s = 1.0 if turn == "CW" else -1.0             # entry = lock + s * sweep
    c = p + a / 2.0                               # channel radius
    rp = R - a / 2.0                              # pin centre / plug outer radius
    rb = R + a / 2.0                              # socket bore
    ro = R + sh                                   # socket outer (minimum)
    entry_ang = math.degrees(math.atan2(c - a / 4.0, R))       # the torus runs this far past the locked pin
    notch_ang = math.degrees(math.atan2(c - 1.5 * a, R))       # the post sits this far short of it
    r_post = R + p - a / 2.0
    zp = -E

    # ---- plug: tube + spherical pins ----
    z_top = 1.0
    plug = Pos(0, 0, (z_top - H) / 2.0) * (Cylinder(rp, H + z_top) - Cylinder(R - sh, H + z_top + 2.0))
    for t in angles:
        plug = plug + _bay_at(t, rp, zp) * Sphere(p)

    # ---- socket cutter: bore + per pin shaft, torus, detent post ----
    cut = Pos(0, 0, (1.0 - H) / 2.0) * Cylinder(rb, H + 1.0)
    lock_angles, entry_angles, detent_angles = [], [], []
    for t in angles:
        te = t + s * sw
        lo = t - entry_ang if s > 0 else te
        ch = _bay_torus(rp, c, zp, lo, sw + entry_ang)
        ch = ch + _bay_at(te, rp, zp) * Sphere(c)
        ch = ch + _bay_at(te, rp, (zp + c) / 2.0) * Cylinder(c, c - zp)
        td = t + s * notch_ang
        ch = ch - _bay_at(td, r_post, zp) * Cylinder(a, 2.0 * c)
        cut = cut + ch
        lock_angles.append(t)
        entry_angles.append(te)
        detent_angles.append(td)
    if label:
        plug.label = f"{label}_plug"
    spec = Spec("bayonet", {
        "diameter": D, "interface_r": R, "pins": len(angles), "pin_r": p, "sweep": sw, "height": H, "depth": E,
        "shell": sh, "gap": a, "turn": turn, "channel_r": c, "plug_r": rp, "plug_bore_r": R - sh, "bore_r": rb,
        "channel_outer_r": R + p, "socket_od_min": 2.0 * ro, "pin_z": zp, "tip_z": -H, "bore_z": -H,
        "shoulder_z": 0.0, "lock_angles": lock_angles, "entry_angles": entry_angles,
        "detent_angles": detent_angles, "entry_angle": entry_ang, "notch_angle": notch_ang, "detent_r": a,
        "detent_bite": a, "min_gap": min_gap, "keyed": order == 1, "symmetry": order,
        "entry": Rot(Z=s * sw),
    })
    return plug, cut, spec
# ---- components/quick-release/cam-lever.py ----
# Reference (dimensions and shape only, nothing copied): Ganter GN 927.2 "Clamping Levers with
# Eccentrical Cam", type B (steel contact plate, threaded stud) — manufacturer datasheet
#   https://live-katalog.ganternorm.com/pdf/ganter/en/927_2.pdf  (table l1, d2, l2, b, d3, d5, h, l3)
#   https://www.ganternorm.com/en/products/2.3-Tensioning-with-eccentric-cams-and-wedge-clamps/Clamping-levers-with-eccentrical-cam/GN-927.2-Clamping-Levers-with-Eccentrical-Cam-with-Threaded-Stud-Lever-Steel
#   (sketch SVG on that page: the lever outline and the type-B section are measured off it).
# The table rows are the datasheet's; the proportions the table does not give (pin, eye, slot,
# plate bore and step, handle outline) are read off the drawing at size 63 and scaled with d3 / l1.

import math

# l1: (threads d2, stud lengths l2 (min, max), b, d3, d5, h, l3) — GN 927.2 type B.
_CL_SIZES = {
    44: ((4.0, 5.0), (12.0, 40.0), 12.0, 12.0, 14.0, 0.5, 13.2),
    63: ((5.0, 6.0), (16.0, 50.0), 16.0, 16.0, 18.5, 0.75, 16.3),
    82: ((6.0, 8.0), (20.0, 60.0), 20.0, 20.0, 22.5, 1.0, 19.5),
    101: ((8.0, 10.0), (20.0, 60.0), 25.0, 26.0, 27.0, 1.5, 25.3),
}

# The handle's outline at size 63 (l1 63, d3 16), (y along the lever, z up) about the pivot,
# closed; y scales with l1 / 63 and z with d3 / 16 for the other sizes. Top edge from the cam's
# crown to the tip, the bent-down tip, the underside back to the cam below the pivot.
_CL_TOP = [(-2.84, 7.23), (5.45, 7.70), (11.97, 7.58), (25.0, 5.92), (36.85, 4.74), (48.7, 3.32), (55.8, 2.25),
           (58.8, 1.18)]
_CL_TIP = [(62.3, -3.26), (59.6, -5.57), (57.6, -4.03)]
_CL_UNDER = [(55.8, -2.37), (42.8, -0.89), (30.9, 0.47), (19.1, 1.48), (11.97, 1.90), (9.6, 1.18), (7.94, -0.89)]


def _cl_yz(face, width):
    """A face drawn in XY with x = world Y and y = world Z, laid on the YZ plane and extruded
    symmetrically along X by `width`."""
    from build123d import Plane, extrude
    return extrude(Plane.YZ * face, amount=width / 2.0, both=True)


def _cl_revolve(points):
    """An (r, z) profile revolved a full turn about Z."""
    from build123d import Axis, Plane, Polygon, revolve
    return revolve(Plane.XZ * Polygon(points, align=None), axis=Axis.Z)


def cam_lever(size=63, *, thread=None, stud_length=None, open_angle=90.0, gap=None, label=None):
    """CAM LEVER (the GN 927.2 clamping lever with eccentrical cam): a lever
    whose round, ECCENTRIC head is a FORK straddling the EYE of a threaded stud, turning on a
    pin through both; the head bears on a CONTACT PLATE round the stud. The stud goes through
    the part to be clamped and screws into what holds it; swing the lever down and the cam
    pushes the plate onto the part — torque-free clamping, no turning of the stud. Built
    CLOSED (clamping), in one frame: the plate's underside — the clamped part's top — is z=0,
    the stud's axis is Z, the pivot runs along X at (y=0, z=``spec.pivot_z`` = l3), the closed
    handle lies along +Y and opening swings it up (a positive turn about +X: ``spec.open``).
    Returns ``(lever, stud, plate, pin, spec)``:

      - ``size`` = l1, the lever length from pivot to tip: 44, 63, 82 or 101 (the datasheet
        rows; b, d3, d5, h, l3 come from the row). ``thread`` = d2, one of the row's two
        (default the larger: 63 -> M6), ``stud_length`` = l2 below the plate (default 25,
        within the row's range).
      - ``lever`` = handle and head, ``b`` wide along X: the head is a disc of Ø d3 whose centre
        sits ``h`` below the pivot when closed (the eccentric), slotted through for the eye; the
        slot ends in the handle's root, which meets the eye's flat side a few degrees past
        closed (``spec.stop_angle``): the stop that holds the cam at its dead centre, the most
        it can clamp (self-arresting). The pin is a snug fit in the head.
      - ``stud`` = the lag screw: a flat EYE (pin hole, a running fit; round top about the pivot)
        between the fork's cheeks, a neck down through the plate, a COLLAR seated on the plate's
        inner lip (the plate can rise neither off the collar nor into the eye) and a plain Ø d2 shank — the thread's
        stand-in — ``stud_length`` below z=0.
      - ``plate`` = the contact plate (Ø d5, stepped and chamfered), its bore counterbored for
        the collar; a ``gap`` round neck, collar and shank.
      - ``pin``   = the axis pin, Ø ``spec.pin_d``, ``b`` long, flush with the cheeks.
      - ``spec``  (print it): every field below plus the inputs.

    Clamping: the head's lowest point sits ``spec.cam_r + spec.ecc`` below the pivot closed and
    ``spec.cam_r + spec.ecc*cos(a)`` with the lever opened ``a`` degrees (``spec.contact_z(a)``):
    the plate is released by ``spec.stroke`` = h at 90°. Set the clamp by how far the stud is
    screwed in (type B has no setting nut): close the lever on the part and screw the stud
    until the lever is stiff over the last 30°.

    Printing (the reference is cast steel; the shapes are kept): the plate prints flat; the
    lever prints on its side, the fork's upper cheek over the slot needs support (or print a
    steel GN 927.2 head and keep the rest); the stud's eye and collar print upright with the
    collar's underside overhanging — better a metal stud, or an M``thread`` bolt through a
    printed eye. The pin: a steel dowel of ``spec.pin_d``.
    """
    from build123d import Box, Circle, Cylinder, Line, Polygon, Pos, Rot, Spline, make_face
    ctx = _label_context(label)
    if size not in _CL_SIZES:
        raise SelectionError(f"cam_lever():{ctx} size {size!r} is not a GN 927.2 lever length: use 44, 63, 82 or 101.")
    threads, (l2_lo, l2_hi), b, d3, d5, h, l3 = _CL_SIZES[size]
    l1 = float(size)
    d2 = threads[1] if thread is None else float(thread)
    if d2 not in threads:
        raise SelectionError(f"cam_lever():{ctx} thread {thread!r} does not come on the size-{size} lever: use "
                             f"{threads[0]:g} or {threads[1]:g}.")
    l2 = min(max(25.0, l2_lo), l2_hi) if stud_length is None else float(stud_length)
    if not l2_lo <= l2 <= l2_hi:
        raise SelectionError(f"cam_lever():{ctx} stud_length {l2:g} is outside {l2_lo:g}..{l2_hi:g} for the size-{size} "
                             "lever.")
    op = float(open_angle)
    if not 30.0 <= op <= 120.0:
        raise SelectionError(f"cam_lever():{ctx} open_angle {op:g} is outside 30..120.")
    g = PRINT_GAP if gap is None else float(gap)
    if g < 0:
        raise SelectionError(f"cam_lever():{ctx} gap must be >= 0.")

    R, e = d3 / 2.0, h                                  # cam radius, eccentricity (= stroke over 90°)
    sy, sz = l1 / 63.0, d3 / 16.0                      # the handle outline's scale from size 63
    pin_d = round(0.375 * d3, 1)
    slot = 0.4375 * b                                   # fork slot (7 on b 16)
    t_e = slot - 2.0 * g                                # eye thickness along X
    if t_e < 0.6 * pin_d:
        raise SelectionError(f"cam_lever():{ctx} gap {g:g} leaves a {t_e:.1f} mm eye in the {slot:.1f} mm fork slot: "
                             f"use gap <= {(slot - 0.6 * pin_d) / 2.0:.2f}.")
    w_e = 0.65 * d3                                     # eye width along Y (round top of radius w_e/2)
    y_s = w_e / 2.0 + g                                 # slot end: the stop face
    plate_t = l3 - R - e
    z_pt = plate_t                                      # plate top = cam's lowest point, closed
    lip_t = 0.105 * d3
    collar_t = 0.095 * d3
    collar_d = 0.625 * d3
    r_cb = collar_d / 2.0 + g                           # plate counterbore, round the collar
    r_lip = max(d2 / 2.0 + g, 0.245 * d3)               # plate lip bore, round the shank
    neck_d = max(t_e, d2)
    rb_l = (pin_d + fit_clearance("snug")) / 2.0        # lever bore: holds the pin
    rb_e = (pin_d + fit_clearance("running")) / 2.0     # eye bore: turns on it
    if w_e / 2.0 - rb_e < 1.2:
        raise SelectionError(f"cam_lever():{ctx} the eye leaves {w_e / 2.0 - rb_e:.1f} mm round the pin (need 1.2).")

    # ---- lever: head disc + handle, slotted for the eye, bored for the pin ----
    def s(p):
        return (p[0] * sy, p[1] * sz)
    top = [s(p) for p in _CL_TOP]
    tip = [s(p) for p in _CL_TIP]
    under = [s(p) for p in _CL_UNDER]
    # both ends ON the head circle (centre (0, -e), radius R)
    yu, zu = under[-1]
    under[-1] = (math.sqrt(max(R * R - (zu + e) ** 2, 0.0)), zu)
    yt = top[0][0]
    top[0] = (yt, -e + math.sqrt(R * R - yt * yt))
    handle = make_face([Spline(*top), Line(top[-1], tip[0]), Line(tip[0], tip[1]), Line(tip[1], tip[2]),
                        Line(tip[2], under[0]), Spline(*under), Line(under[-1], top[0])])
    lever = _cl_yz(handle, b) + _cl_yz(Pos(0, -e) * Circle(R), b)
    # tip rounded in plan (the datasheet's top view)
    r_end = 9.9 * sz
    y_c = tip[0][0] - r_end
    over = Pos(0, y_c + 50.0, 0) * Box(4.0 * b, 100.0, 8.0 * R)
    lever = lever - (over - Pos(0, y_c, 0) * Cylinder(r_end, 8.0 * R))
    lever = lever - Pos(0, (y_s - R - 2.0) / 2.0, 0) * Box(slot, y_s + R + 2.0, 2.0 * R + 4.0 * e + 4.0)
    lever = lever - Rot(Y=90) * Cylinder(rb_l, b + 2.0)
    lever = Pos(0, 0, l3) * lever

    # ---- stud: eye, neck, collar, shank ----
    z_c0 = lip_t                                        # collar resting on the plate's lip
    z_c1 = z_c0 + collar_t
    z_e0 = z_pt + g                                     # eye's foot, clear of the plate top
    ch = min(0.5, d2 / 8.0)
    stud = _cl_revolve([(0.0, -l2), (d2 / 2.0 - ch, -l2), (d2 / 2.0, -l2 + ch), (d2 / 2.0, z_c0),
                        (collar_d / 2.0, z_c0), (collar_d / 2.0, z_c1), (neck_d / 2.0, z_c1),
                        (neck_d / 2.0, z_e0 + 0.5), (0.0, z_e0 + 0.5)])
    eye = Polygon((-w_e / 2.0, z_e0), (w_e / 2.0, z_e0), (w_e / 2.0, l3), (-w_e / 2.0, l3), align=None)
    eye = _cl_yz(eye, t_e) + Pos(0, 0, l3) * _cl_yz(Circle(w_e / 2.0), t_e)
    eye = eye - Pos(0, 0, l3) * (Rot(Y=90) * Cylinder(rb_e, t_e + 2.0))
    stud = stud + eye

    # ---- contact plate: lower ring Ø d5, a 45° step in to the upper ring, chamfers ----
    R5 = d5 / 2.0
    R_up = 0.915 * R5
    c0, c1 = 0.04 * d3, 0.067 * d3
    z_s = 0.5 * plate_t
    plate = _cl_revolve([(r_lip, 0.0), (R5 - c0, 0.0), (R5, c0), (R5, z_s), (R_up, z_s + (R5 - R_up)),
                         (R_up, z_pt - c1), (R_up - c1, z_pt), (r_cb, z_pt), (r_cb, lip_t), (r_lip, lip_t)])

    pin = Pos(0, 0, l3) * (Rot(Y=90) * Cylinder(pin_d / 2.0, b))

    # The stop: the slot's end face (y = y_s) meets the eye's flat side (y = w_e/2) closing past
    # dead centre; its lowest point (on the head circle) gets there first.
    z_f = -e - math.sqrt(max(R * R - y_s * y_s, 0.0))
    r_f = math.hypot(y_s, z_f)
    stop = math.degrees(math.acos(min(1.0, (w_e / 2.0) / r_f)) - math.atan2(-z_f, y_s))

    if label:
        lever.label = f"{label}_lever"
        stud.label = f"{label}_stud"
        plate.label = f"{label}_plate"
    spec = Spec("cam_lever", {
        "size": l1, "thread": d2, "stud_length": l2, "b": b, "d3": d3, "d5": d5, "h": h, "l3": l3, "gap": g,
        "pivot_z": l3, "cam_r": R, "ecc": e, "stroke": e, "plate_t": plate_t, "plate_top_z": z_pt,
        "contact_z": lambda a: l3 - R - e * math.cos(math.radians(a)),
        "stroke_at": lambda a: e * (1.0 - math.cos(math.radians(a))),
        "open_angle": op, "open": Pos(0, 0, l3) * Rot(X=op) * Pos(0, 0, -l3), "stop_angle": stop,
        "pin_d": pin_d, "pin_r": pin_d / 2.0, "lever_bore_r": rb_l, "eye_bore_r": rb_e, "slot_w": slot,
        "eye_t": t_e, "eye_w": w_e, "stop_y": y_s, "collar_d": collar_d, "collar_z": (z_c0, z_c1),
        "lip_t": lip_t, "plate_bore_r": r_lip, "counterbore_r": r_cb, "stud_tip_z": -l2,
        "hole_d": d2 + 2.0 * g,
    })
    return lever, stud, plate, pin, spec
# ---- components/quick-release/drop-slide-lock.py ----
# The keyhole-hanger / L-slot principle (drop in, slide to lock) with 45-degree dovetail keys so
# both halves print without support, a one-datum stop rule so a long row of keys cannot jam on
# print shrinkage, and an optional printed click that keeps it from sliding back.

import math

# Flexural modulus (MPa) for the click's force estimate only; the strain budget is FLEX_STRAIN's.
_DSL_MODULUS = {"PLA": 3500.0, "PETG": 2100.0, "PP": 1300.0, "TPU": 50.0}
_DSL_FRICTION = 0.3


def _dsl_box(x0, x1, y0, y1, z0, z1):
    from build123d import Box, Pos
    xa, xb = min(x0, x1), max(x0, x1)
    ya, yb = min(y0, y1), max(y0, y1)
    za, zb = min(z0, z1), max(z0, z1)
    return Box(xb - xa, yb - ya, zb - za).moved(Pos((xa + xb) / 2.0, (ya + yb) / 2.0, (za + zb) / 2.0))


def _dsl_dovetail(x0, x1, y_c, w0, z0, z1):
    """Prism along X whose YZ section is w0 wide at z0 and widens at 45 degrees up to z1."""
    from build123d import BuildSketch, Plane, Polygon, extrude
    g = z1 - z0
    with BuildSketch(Plane.YZ.offset(x0)) as profile:
        Polygon((y_c - w0 / 2.0, z0), (y_c + w0 / 2.0, z0), (y_c + w0 / 2.0 + g, z1), (y_c - w0 / 2.0 - g, z1),
                align=None)
    return extrude(profile.sketch, amount=x1 - x0)


def _dsl_xz_prism(points, y0, y1):
    """Prism along Y from y0 to y1 of the (x, z) outline `points`."""
    from build123d import Axis, BuildSketch, Plane, Polygon, Pos, extrude
    with BuildSketch(Plane.XY) as profile:
        Polygon(*points, align=None)
    return extrude(profile.sketch, amount=y1 - y0).rotate(Axis.X, 90).moved(Pos(0, y1, 0))


def drop_slide_lock(stations, *, slide=8.0, key_length=7.0, key_width=6.0, key_height=2.4, gap=0.15,
                    float_gap=0.5, lift=0.3, stop=0.1, free_stop=1.0, datum=0, click=None,
                    click_length=15.0, click_width=8.0, click_beam=1.2, click_bump=0.6, click_hold=45.0,
                    click_land=2.5, material="PLA", max_strain=None, label=None):
    """DROP-AND-SLIDE LOCK (the keyhole-hanger / L-slot principle with dovetail
    keys): part A carries dovetail KEYS standing on its top face; part B's bottom face has one
    L-shaped TRACK per key — a drop-in MOUTH and a dovetail CHANNEL. Set B down ``slide`` mm to
    the -X side of its place (every key drops into its mouth), push it +X: each key slides under
    a 45-degree undercut and B is held down at EVERY station it covers — a lid, a shelf on a
    wall rail, a stackable module whose wide parts bridge several narrow ones. Pull it back -X
    and it lifts off. No flexing part holds the load; the optional CLICK only stops it sliding
    back. Built LOCKED, in one frame: the INTERFACE is z=0, A's top face (A below, z<0), B's
    bottom face (B above, z>0); B slides along X. Returns ``(keys, key_cut, track_cut,
    track_add, spec)``:

      - ``keys`` = ``safe_union`` it onto A: one dovetail per station, ``key_length`` along X,
        ``key_width`` at its root on z=0, flanks widening at 45 degrees to ``spec.key_top``
        (= key_width + 2 * key_height) at z=``key_height``.
      - ``track_cut`` = ``safe_cut`` it from B: per station, the dovetail channel from the key's
        locked spot back to ``slide`` mm +X of it, closed at the -X end by the STOP, and the
        rectangular drop-in mouth over where the key stands while B is still ``slide`` mm short
        (``spec.mouth_x`` = slide, relative to the station). With a click it also frees the click
        beam. B must stay solid ``spec.track_depth`` mm up from z=0 over every track (and
        ``spec.click_depth`` over the click).
      - ``key_cut`` / ``track_add`` = the click's groove in A's top face and its bump under B's
        beam — ``safe_cut`` / ``safe_union`` them. Both ``None`` when ``click`` is None.
      - ``spec`` (print it): every field below plus the inputs; ``spec.drop_in`` is the Location
        that poses the locked B at its drop-in spot (``spec.drop_in * b`` lifts straight off).

    ``stations``: the keys' (x, y) centres, locked. Only ONE station is a datum: ``datum`` (its
    index) gets the tight end ``stop`` (B's X position), every other one ``free_stop`` of end
    room; stations on the datum's row (same y) get the tight flank ``gap`` (B's Y position), the
    other rows ``float_gap`` more — so print shrinkage across a long row of keys, or between two
    parts printed in different orientations, cannot jam it. ``lift`` = clearance over the keys.
    Locked, B can rise ``spec.play_z`` (= gap * sqrt 2) before the flanks bear.

    ``click`` = (x, y) of the bump under B, locked (None = no click): a beam ``click_length``
    long along Y, ``click_beam`` thick, ``click_width`` wide, freed from B by a U slit and a
    relief above it, with a ``click_bump``-high bump under its free end at (x, y). A gets a
    RUNWAY for it: a shallow channel from the bump's drop-in spot to ``click_land`` mm short of
    home, a 45-degree ramp up onto a short land, and the home groove. So B sets down and slides
    with the beam relaxed; only in the last ``click_land`` mm does the bump ride up the ramp,
    over the land and drop into the groove — the click, ``spec.click_free`` (= slide -
    click_land) mm into the push. Its -X flank leans ``click_hold`` degrees from flat: steeper
    holds harder against sliding back. Keep the runway (``slide`` + 2 mm along -X from the
    click, ``spec.runway_w`` wide) clear of A's other features. The beam's bending strain
    (1.5 * beam * bump / length^2) must stay inside ``flex_strain(material)`` or ``max_strain``;
    ``spec.click_force_out`` / ``click_force_in`` (N) estimate the push to unlatch / the load the
    bump bears (cantilever stiffness, friction 0.3): estimates — print one and try it.

    Printing: the key flanks and the channel undercut lean 45 degrees, so A prints keys up and B
    prints with the interface face down OR vertical (a box on its back) with no support; the
    mouth roof bridges ``spec.key_top`` + 2 * gap. Assembly order: B comes in from -X, so in a
    row of B parts side by side place the +X-most first.
    """
    from build123d import Compound, Pos
    ctx = _label_context(label)
    L, w, h = float(key_length), float(key_width), float(key_height)
    s, g, fg, lz = float(slide), float(gap), float(float_gap), float(lift)
    st, fst = float(stop), float(free_stop)
    try:
        pts = [(float(p[0]), float(p[1])) for p in stations]
    except (TypeError, IndexError, ValueError):
        raise SelectionError(f"drop_slide_lock():{ctx} stations must be a list of (x, y) pairs (got {stations!r}).")
    if not pts:
        raise SelectionError(f"drop_slide_lock():{ctx} stations must list at least one (x, y).")
    if not (isinstance(datum, int) and 0 <= datum < len(pts)):
        raise SelectionError(f"drop_slide_lock():{ctx} datum {datum!r} must index stations (0..{len(pts) - 1}).")
    for name, v in (("key_length", L), ("key_width", w), ("key_height", h), ("gap", g), ("lift", lz)):
        if v <= 0:
            raise SelectionError(f"drop_slide_lock():{ctx} {name} must be > 0 (got {v:g}).")
    for name, v in (("float_gap", fg), ("stop", st), ("free_stop", fst)):
        if v < 0:
            raise SelectionError(f"drop_slide_lock():{ctx} {name} must be >= 0 (got {v:g}).")
    s_min = L + g + 0.5
    if s < s_min:
        raise SelectionError(f"drop_slide_lock():{ctx} slide {s:g} leaves the locked key partly under its "
                             f"drop-in mouth; use slide >= key_length + gap + 0.5 ({s_min:g}).")
    top = w + 2.0 * h
    half_mouth = top / 2.0 + g + fg / 2.0 + 0.2
    reach_x = s + L + 2.0 * g + max(st, fst) + 1.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dx, dy = abs(pts[i][0] - pts[j][0]), abs(pts[i][1] - pts[j][1])
            if dy < 2.0 * half_mouth + 1.0 and dx < reach_x:
                raise SelectionError(f"drop_slide_lock():{ctx} stations {i} and {j} are {dx:g} x {dy:g} mm apart: "
                                     f"their tracks overlap. Space keys on one row >= {reach_x:g} mm apart along X, "
                                     f"or rows >= {2.0 * half_mouth + 1.0:g} mm apart along Y.")
    z_top = h + lz
    y_datum = pts[datum][1]
    keys, cuts = [], []
    for k in range(len(pts)):
        x, y = pts[k]
        keys.append(_dsl_dovetail(x - L / 2.0, x + L / 2.0, y, w, -0.01, h))
        cy = g + (0.0 if abs(y - y_datum) < 0.01 else fg / 2.0)
        end = st if k == datum else fst
        x_out = x + s + L / 2.0 + g
        # channel: the key's section grown by cy each flank, cut from below the interface
        cuts.append(_dsl_dovetail(x - L / 2.0 - end, x_out, y, w + 2.0 * cy - 2.0, -1.0, z_top))
        cuts.append(_dsl_box(x + s - L / 2.0 - g, x_out, y - (top / 2.0 + cy + 0.2), y + (top / 2.0 + cy + 0.2),
                             -1.0, z_top))
    spec_click = {}
    key_cut = track_add = None
    if click is not None:
        try:
            cx, cyk = float(click[0]), float(click[1])
        except (TypeError, IndexError, ValueError):
            raise SelectionError(f"drop_slide_lock():{ctx} click must be an (x, y) pair or None (got {click!r}).")
        Lc, t, bw, b = float(click_length), float(click_beam), float(click_width), float(click_bump)
        hold = float(click_hold)
        if not (10.0 <= hold <= 70.0):
            raise SelectionError(f"drop_slide_lock():{ctx} click_hold {hold:g} must be 10..70 degrees.")
        budget = flex_strain(material, max_strain)
        strain = 1.5 * t * b / (Lc * Lc)
        if strain > budget:
            need = math.sqrt(1.5 * t * b / budget)
            raise SelectionError(f"drop_slide_lock():{ctx} the click beam bends {strain * 100:.2f}% for a "
                                 f"{b:g} mm bump, over the {budget * 100:g}% budget for {material}; use "
                                 f"click_length >= {need:.1f} mm, a thinner click_beam or a lower click_bump.")
        relief = b + 1.0
        tip = cyk + 3.0                                   # the beam's free end, 3 mm past the bump
        root = tip - Lc
        sl = 0.8
        zr = t + relief
        cuts.append(_dsl_box(cx - bw / 2.0 - sl, cx - bw / 2.0, root, tip + sl, -1.0, zr))
        cuts.append(_dsl_box(cx + bw / 2.0, cx + bw / 2.0 + sl, root, tip + sl, -1.0, zr))
        cuts.append(_dsl_box(cx - bw / 2.0 - sl, cx + bw / 2.0 + sl, tip, tip + sl, -1.0, zr))
        cuts.append(_dsl_box(cx - bw / 2.0 - sl, cx + bw / 2.0 + sl, root, tip + sl, t, zr))
        run_hold = b / math.tan(math.radians(hold))
        bump = _dsl_xz_prism([(cx - run_hold, 0.01), (cx, -b), (cx + b, 0.01)], cyk - 2.0, cyk + 2.0)
        track_add = bump
        gg = 0.15
        land = float(click_land)
        if not (b + run_hold + 0.8 <= land <= s - 1.0):
            raise SelectionError(f"drop_slide_lock():{ctx} click_land {land:g} must be {b + run_hold + 0.8:.1f}.."
                                 f"{s - 1.0:g} mm: room for the bump to ride up a 45-degree ramp and over a land, "
                                 f"inside the slide.")
        groove = _dsl_xz_prism([(cx - run_hold - gg * 2.0, 0.01), (cx, -b - gg), (cx + b + gg * 2.0, 0.01)],
                               cyk - 2.0 - gg, cyk + 2.0 + gg)
        d = b + gg
        x0 = cx - s - run_hold - 2.0 * gg                # the bump's -X foot at the drop-in spot, with room
        x_e = cx - land + b                              # its +X tip when the click starts to bear
        runway = _dsl_xz_prism([(x0, 0.01), (x0, -d), (x_e - d, -d), (x_e, 0.01)], cyk - 2.0 - gg, cyk + 2.0 + gg)
        key_cut = Compound(children=[groove, runway])
        modulus = _DSL_MODULUS.get(str(material).upper(), 3500.0)
        k_beam = 3.0 * modulus * (bw * t ** 3 / 12.0) / Lc ** 3
        f_n = k_beam * b
        th = math.tan(math.radians(hold))
        mu = _DSL_FRICTION
        f_out = f_n * (th + mu) / max(1e-6, 1.0 - mu * th)
        spec_click = {"click": (cx, cyk), "click_length": Lc, "click_width": bw, "click_beam": t, "click_bump": b,
                      "click_hold": hold, "click_land": land, "click_free": s - land, "runway_w": 4.0 + 2.0 * gg,
                      "material": material, "click_root_y": root, "click_tip_y": tip, "click_strain": strain,
                      "click_strain_max": budget, "click_force_in": f_n, "click_force_out": f_out,
                      "click_depth": zr + 1.0}
    fields = {
        "stations": pts, "datum": datum, "slide": s, "key_length": L, "key_width": w, "key_height": h,
        "key_top": top, "gap": g, "float_gap": fg, "lift": lz, "stop": st, "free_stop": fst,
        "play_z": g * math.sqrt(2.0), "mouth_x": s, "track_depth": z_top + 1.0, "click_depth": 0.0,
        "drop_in": Pos(-s, 0.0, 0.0),
    }
    fields.update(spec_click)
    spec = Spec("drop_slide_lock", fields)
    return (Compound(children=keys), key_cut, Compound(children=cuts), track_add, spec)
# ---- components/quick-release/side-release-buckle.py ----
# Reference: ITW Nexus "Classic SR" side-release buckle — sales print 101-0150, the 1-1/2" buckle
# (body 810-1005, latch 810-1006): http://na.itwnexus.com/sites/default/files/101-0150%20Sales%20Print.pdf
# and the size table (A/B/C/D for 3/4, 1, 1-1/2, 2") on http://na.itwnexus.com/content/classic-sr.
# Proprietary ITW drawing, used as a dimensional / shape reference only: the plan-view proportions
# below are read off it, nothing of it is copied.

import math

# Flat-printed PLA in the layer plane (MPa) and PLA-on-PLA friction: the force estimates in the
# spec scale linearly with E (PETG ~2000, ABS ~2100).
_SRB_E = 2300.0
_SRB_MU = 0.35

# The 1-1/2" print, in inches, scaled by the body's mouth width (1.700 there): side wall beside
# the arms ((1.700 - 1.512) / 2), buttons proud of the body ((1.751 - 1.700) / 2), waist width,
# waist ramp run per unit of width, strap-end width, arm beam, the head's inward step past the
# beam, tongue / tongue-wing width, wing run back from the tongue tip, tongue tip past the heads,
# latch strap bar / grip-rib band / webbing slot / frame, body webbing slot / end bar, and the
# plug-to-body thickness ratio (.294 / .590).
_SRB_REF_W = 1.700
_SRB_SIDE, _SRB_PROUD, _SRB_WAIST, _SRB_RAMP, _SRB_END = 0.094, 0.025, 1.14, 0.536, 1.512
_SRB_BEAM, _SRB_HEAD_IN = 0.113, 0.14
_SRB_TONGUE, _SRB_WING, _SRB_WING_RUN, _SRB_TONGUE_PAST = 0.26, 0.50, 0.46, 0.15
_SRB_BAR, _SRB_RIBS, _SRB_SLOT, _SRB_FRAME = 0.70, 0.22, 0.29, 0.08
_SRB_BODY_SLOT, _SRB_BODY_BAR = 0.18, 0.29
_SRB_PLUG = 0.294 / 0.590
# The size table's D (overall thickness, in) against the webbing width (in).
_SRB_D = ((0.75, 0.33), (1.0, 0.46), (1.5, 0.58), (2.0, 0.68))


def _srb_thickness(strap):
    """The size table's thickness for a ``strap`` mm webbing (linear between sizes, extended past the ends)."""
    s = strap / 25.4
    i = 0 if s < _SRB_D[1][0] else (2 if s >= _SRB_D[2][0] else 1)
    (x0, y0), (x1, y1) = _SRB_D[i], _SRB_D[i + 1]
    return round(25.4 * (y0 + (y1 - y0) * (s - x0) / (x1 - x0)), 1)


def _srb_slot(length, width, height):
    """A webbing slot cutter, centred: a box with its vertical edges rounded, as drawn."""
    from build123d import Axis, Box
    slot = Box(length, width, height)
    return safe_fillet(slot, slot.edges().filter_by(Axis.Z), min(1.0, 0.45 * length))


def side_release_buckle(strap=25.0, *, thickness=None, strap_t=2.0, prong=None, beam=None, barb=None, lead=30.0,
                        pad=5.0, gap=None, material="PLA", max_strain=None, label=None):
    """SIDE-RELEASE BUCKLE (the backpack-strap buckle, after ITW Nexus' Classic SR): a
    LATCH (male) whose two side arms carry button heads pushes into an hourglass BODY (female)
    until the heads spring out into the body's WAIST; squeezing both buttons in releases it. Both
    print FLAT and the arms bend IN THE LAYER PLANE, so they never split along a layer line.
    Returns ``(male, female, spec)`` in ONE frame, built LATCHED (no ``Pos`` needed to assemble):

      - Axis X, centred on y=0; the body's MOUTH face is x=0 with the body on +X, the latch comes
        in from -X. ``strap`` = the webbing width; each part ends in a webbing slot (``strap + 1``
        long), the body at its +X end, the latch at its -X end.
      - ``female`` = the body, bed z=0, ``spec.thickness`` tall (default: the ITW size table's
        thickness for that webbing, 11.5 for 25 mm, at least what leaves a 3 mm plug and 1.2 mm
        skins), plan per the drawing: ``spec.housing_w`` wide at the mouth, narrowing through
        steep (~60°) ramps to a WAIST ``spec.waist_w`` wide and opening again to the narrower strap
        end (``spec.end_w``). Inside, a CHANNEL ``spec.channel_w`` x
        ``spec.channel_h`` open at the mouth between two skins; the waist cuts the side walls away
        down to the skins, which is where the latch's buttons show. The mouth-side ramp's end is
        the wall the heads catch. Printed flat, the channel roof BRIDGES (across the mouth
        section, along X over the waist) — no support, no other overhang.
      - ``male`` = the latch: a strap bar with raised grip ribs, its webbing slot and a frame,
        ``spec.base_z`` (bottom flush with the plug, top flush with the body's), then the PLUG — a
        plate ``spec.channel_h - 2*gap`` thick riding in the channel with ``gap`` above and below
        (``spec.male_z``): a central TONGUE (pointed, with wings near its tip) and two ``beam``-wide
        ARMS along the channel walls, ``spec.prong`` long from the frame to the head. Each HEAD
        steps out ``barb`` past the arm into a SQUARE shoulder that catches the waist wall (pulling
        never opens it), runs on ``pad`` as the thumb button, standing ``spec.proud`` proud of the
        body's side, and ends in a ``lead``-degree ramp that cams the arm in at the mouth; inside,
        it steps in ``spec.head_in`` past the beam (the button's body). Every face of the latch is
        vertical or flat: print as returned (its bottom on the bed).
      - ``spec`` (print it): every field below plus the inputs.

    Fit: ``gap`` (default PRINT_GAP) all round the plug in the channel, so the latch can shift
    ``spec.play`` = +-gap in Y and in Z. Axially it has ``gap`` each way: the shoulders stand
    ``gap`` ahead of the waist walls (``spec.window_x`` = waist opening at the channel face) and
    the latch's frame ``gap`` off the mouth (the push stop). ``barb`` = how far the shoulder
    stands out of the arm (default: through the side wall to ``spec.proud`` past the body).
    ``spec.engagement`` = barb - 2*gap: how far each shoulder overlaps the wall with the latch
    shifted away from it (the least it holds by; < 0.6 is refused). ``spec.release`` = barb -
    gap: how far each button must be pressed in (both at once) to come out; the room inside each
    head (to the tongue) leaves space for the arm's tip to swing that far.

    Mechanics (cantilever from the frame, load at the shoulder ``a = prong`` from the root,
    bending about Z; I = h*beam^3/12, h = the plug's thickness):
      - root strain ``spec.strain`` = 3*barb*beam / (2*a^2) — at the WORST deflection, ``barb``
        (the latch crowded to one side going in). Budget ``flex_strain(material)`` (PLA 2%, PETG
        3%; ``max_strain`` to set it); ``prong=None`` picks the shortest length within it, an
        explicit ``prong`` over it is refused with the length that fits. Printed PLA needs arms
        about twice as long, relative to the buckle, as the moulded acetal ones in the drawing.
      - spring force at the shoulder P = E*h*beam^3*deflection / (4*a^3), E = ``spec.E`` (2300
        MPa, flat PLA). ``spec.squeeze_force`` = P per side at ``release``; ``spec.insert_force``
        = 2*P*(mu + tan lead)/(1 - mu*tan lead) at ``release`` deflection, mu = 0.35. Estimates
        (+-50%), for comparing designs.
    Prove it HOLDS in a check: ``measure.escape(male, female, pull=(-spec.pull_out, 0, 0),
    slack=spec.play, samples=3, step=0.5)`` must read HELD (and FREE with each head moved in by
    ``spec.release``; the pull runs the heads out through the whole channel, hence the coarse step).
    """
    from build123d import Axis, Box, Plane, Polygon, Pos, extrude
    ctx = _label_context(label)
    W = float(strap)
    st = float(strap_t)
    g = PRINT_GAP if gap is None else float(gap)
    a_in = float(lead)
    f = float(pad)
    if W <= 0 or st <= 0 or f <= 0 or g < 0:
        raise SelectionError(f"side_release_buckle():{ctx} strap, strap_t, beam and pad must be > 0 and gap >= 0.")
    if not 15.0 <= a_in <= 60.0:
        raise SelectionError(f"side_release_buckle():{ctx} lead {a_in:g} deg is outside 15..60: steeper will not cam "
                             "the arms in, shallower makes a head longer than it holds.")
    eps = flex_strain(material, max_strain)
    Wf = W + 6.0                                     # mouth width (the size table's B, ~ webbing + 6)
    k = Wf / _SRB_REF_W                              # mm per inch of the 1-1/2" print
    b = max(2.0, round(_SRB_BEAM * k, 1)) if beam is None else float(beam)
    if b <= 0:
        raise SelectionError(f"side_release_buckle():{ctx} strap, strap_t, beam and pad must be > 0 and gap >= 0.")
    need = math.ceil(10.0 * max(3.0 / _SRB_PLUG, (2.4 + 2.0 * g) / (1.0 - _SRB_PLUG))) / 10.0   # >= 3 plug, 1.2 skins
    H = max(_srb_thickness(W), need) if thickness is None else float(thickness)
    hm = round(_SRB_PLUG * H, 2)                     # the plug plate
    skin = (H - hm) / 2.0 - g
    hc = hm + 2.0 * g
    if hm < 3.0 - 1e-9 or skin < 1.2 - 1e-9:
        raise SelectionError(f"side_release_buckle():{ctx} thickness {H:g} leaves a {hm:.1f} mm plug between "
                             f"{skin:.1f} mm skins (need >= 3 and 1.2): use thickness >= {need:g}.")
    side = round(max(1.6, _SRB_SIDE * k), 2)         # body wall beside the arms
    Wc = Wf - 2.0 * side                             # channel width
    proud = round(_SRB_PROUD * k, 2)
    Ww = _SRB_WAIST * k                              # waist width
    Ws = max(_SRB_END * k, W + 1.0 + 3.2)            # strap-end width, both parts
    e = round(side + g + proud, 6) if barb is None else float(barb)
    engagement = e - 2.0 * g
    if engagement < 0.6 - 1e-9:
        raise SelectionError(
            f"side_release_buckle():{ctx} barb {e:g} leaves {engagement:.2f} mm of engagement once the male shifts its "
            f"{g:g} mm gap away (need >= 0.6): use barb >= {2.0 * g + 0.6:g}.")
    need_a = math.sqrt(3.0 * e * b / (2.0 * eps))
    if prong is None:
        a = max(12.0, math.ceil(2.0 * need_a) / 2.0)
    else:
        a = float(prong)
        if a <= 0:
            raise SelectionError(f"side_release_buckle():{ctx} prong must be > 0.")
    strain = 3.0 * e * b / (2.0 * a * a)
    if strain > eps + 1e-12:
        raise SelectionError(
            f"side_release_buckle():{ctx} a {e:g} mm barb {a:g} mm out on a {b:g} mm arm bends its root "
            f"{100 * strain:.1f}% going in (limit {100 * eps:g}% for {material}, printed flat): it cracks after a few "
            f"clicks. Use prong >= {math.ceil(10.0 * need_a) / 10.0:.1f}, a thinner beam or a smaller barb.")

    # ---- the plug, in X: frame face at -gap, arms from there to the heads ----
    x_root = -g
    x_bk = x_root + a                                # shoulder (square back face)
    ramp = e / math.tan(math.radians(a_in))
    x_rt = x_bk + f + ramp                           # end of the lead ramp
    x_pt = x_rt + 0.5                                # arm tip
    k_tip = 1.0 + 1.5 * (x_pt - x_bk) / a            # tip / shoulder deflection, load at the shoulder
    c_in = round(k_tip * e + 0.3, 2)                 # room inside each head (to the tongue)
    y_o = Wc / 2.0 - g                               # arm outer face
    y_i = y_o - b
    # The head's inward step past the beam: the drawing's, less on a narrow buckle where it would
    # crowd the tongue under 3 mm.
    hin = round(max(0.0, min(_SRB_HEAD_IN * k, y_i - c_in - 1.5)), 2)
    room = y_i - hin - c_in                          # tongue half-width that leaves the heads their swing
    wt = min(_SRB_TONGUE * k, 2.0 * room)
    ww = min(_SRB_WING * k, 2.0 * room)
    if wt < 3.0:
        raise SelectionError(
            f"side_release_buckle():{ctx} a {Wc:g} mm channel leaves a {2.0 * room:.1f} mm tongue between two {b:g} mm "
            f"arms whose heads swing {c_in:.1f} mm in: use strap >= {W + math.ceil((3.0 - 2.0 * room) / 0.7):g}, a "
            "thinner beam or a smaller barb.")
    x_tt = x_pt + _SRB_TONGUE_PAST * k               # tongue tip
    x_wg = x_tt - _SRB_WING_RUN * k                  # tongue wings start
    z0, z1 = skin + g, skin + g + hm

    def plate(pts, z_lo=z0, height=hm):
        # counter-clockwise, so the face's normal (the extrude direction) is +Z
        area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1]))
        return Pos(0, 0, z_lo) * extrude(Polygon(pts if area > 0 else pts[::-1], align=None), amount=height)

    # ---- latch base: strap bar (grip ribs on top next to the slot), webbing slot, frame ----
    fr = max(2.0, _SRB_FRAME * k)
    sl = max(st + 1.0, _SRB_SLOT * k)
    eb = _SRB_BAR * k
    x_m0 = x_root - fr - sl - eb
    base = Pos((x_m0 + x_root) / 2.0, 0, (z0 + H) / 2.0) * Box(x_root - x_m0, Ws, H - z0)
    base = safe_fillet(base, base.edges().filter_by(Axis.Z).sort_by(Axis.X)[:2], 2.0)
    slot_x = (x_m0 + eb, x_m0 + eb + sl)
    base = safe_cut(base, Pos(sum(slot_x) / 2.0, 0, H / 2.0) * _srb_slot(sl, W + 1.0, H + 2.0),
                    label="latch strap slot")
    rib_band = _SRB_RIBS * k
    pitch, rib_w, rib_h = max(1.6, 0.067 * k), 0.8, 0.6
    n_rib = int((W + 1.0 - rib_w) / pitch) + 1
    y_r0 = -(n_rib - 1) * pitch / 2.0
    comb = [(-(W + 1.0) / 2.0, H - 0.5)]
    for i in range(n_rib):
        yc = y_r0 + i * pitch
        comb += [(yc - rib_w / 2.0, H - 0.5), (yc - rib_w / 2.0, H + rib_h), (yc + rib_w / 2.0, H + rib_h),
                 (yc + rib_w / 2.0, H - 0.5)]
    comb += [((W + 1.0) / 2.0, H - 0.5), ((W + 1.0) / 2.0, H - 1.0), (-(W + 1.0) / 2.0, H - 1.0)]
    ribs = Pos(slot_x[0] - rib_band / 2.0, 0, 0) * extrude(Plane.YZ * Polygon(comb, align=None), amount=rib_band / 2.0,
                                                           both=True)
    male = safe_union(base, ribs, label="latch grip ribs")

    # ---- plug: tongue, arms, heads ----
    ch = min(1.0, wt / 4.0)
    up = [(x_root - 0.5, wt / 2.0), (x_wg, wt / 2.0)]
    if ww - wt > 0.2:
        up += [(x_wg + 0.5, ww / 2.0)]
    up += [(x_tt - ch, wt / 2.0), (x_tt, wt / 2.0 - ch)]
    tongue = up + [(x, -y) for x, y in up[::-1]]
    male = safe_union(male, plate(tongue), label="buckle tongue")
    for s in (1.0, -1.0):
        arm = [(x_root - 0.5, s * y_i), (x_pt, s * y_i), (x_pt, s * y_o), (x_root - 0.5, s * y_o)]
        male = safe_union(male, plate(arm), label="buckle arm")
    heads = []
    for s in (1.0, -1.0):
        out = [(x_bk, s * (y_o - 0.3)), (x_bk, s * (y_o + e)), (x_bk + f, s * (y_o + e)), (x_rt, s * y_o),
               (x_rt, s * (y_o - 0.3))]
        inner = [(x_bk - hin, s * (y_i + 0.3)), (x_bk - hin, s * y_i), (x_bk, s * (y_i - hin)),
                 (x_pt - hin / 2.0, s * (y_i - hin)), (x_pt, s * (y_i - hin / 2.0)), (x_pt, s * (y_i + 0.3))]
        heads += [plate(out), plate(inner)]
    for p in heads:
        male = safe_union(male, p, label="buckle head")
    # The C-shaped openings' rounded roots, as drawn: a large radius at the tongue, a small one at the arms.
    rr = min(_SRB_TONGUE * k / 2.0, (y_i - wt / 2.0) / 3.0)
    roots = [ed for ed in male.edges().filter_by(Axis.Z)
             if abs(ed.center().X - x_root) < 1e-3 and abs(abs(ed.center().Y) - wt / 2.0) < 1e-3]
    if roots:
        male = safe_fillet(male, roots, rr, optional=True, label="buckle tongue root")
    roots = [ed for ed in male.edges().filter_by(Axis.Z)
             if abs(ed.center().X - x_root) < 1e-3 and abs(abs(ed.center().Y) - y_i) < 1e-3]
    if roots:
        male = safe_fillet(male, roots, 0.8, optional=True, label="buckle arm root")

    # ---- body: hourglass plan, channel, tongue pocket, webbing slot ----
    s_r = _SRB_RAMP
    x_we = x_bk - g                                  # waist wall end at the channel face
    x_w0 = x_we - s_r * (Wf / 2.0 - Wc / 2.0)        # ... at the body's side
    x_w1 = x_pt + 2.0 * g                            # far ramp at the channel face: the arm tips clear it
    x_wa = x_w0 + s_r * (Wf / 2.0 - Ww / 2.0)        # waist flat
    x_wb = x_w1 - s_r * (Wc / 2.0 - Ww / 2.0)
    if x_wb > x_wa:
        waist = [(x_wa, Ww / 2.0), (x_wb, Ww / 2.0)]
    else:                                            # a short head: the two ramps meet in a V
        xm = (s_r * (Wf / 2.0 - Ww / 2.0) + x_w0 + x_wb) / 2.0
        waist = [(xm, Wf / 2.0 - (xm - x_w0) / s_r)]
    x_ws = x_wb + s_r * (Ws / 2.0 - Ww / 2.0)
    x_c = x_tt + 2.0 * g                             # tongue pocket end: the latch pushed home still clears it
    end_wall = 2.0
    fsl = max(st + 1.0, _SRB_BODY_SLOT * k)
    fslot_x = (x_c + end_wall, x_c + end_wall + fsl)
    x_f1 = fslot_x[1] + max(3.0, _SRB_BODY_BAR * k)
    up = [(0.0, Wf / 2.0), (x_w0, Wf / 2.0)] + waist + [(x_ws, Ws / 2.0), (x_f1, Ws / 2.0)]
    female = plate(up + [(x, -y) for x, y in up[::-1]], 0.0, H)
    female = safe_fillet(female, female.edges().filter_by(Axis.Z), 1.5, optional=True, label="buckle body corners")
    female = safe_cut(female, Pos((x_w1 - 1.0) / 2.0, 0, skin + hc / 2.0) * Box(x_w1 + 1.0, Wc, hc),
                      label="buckle channel")
    wp = max(wt, ww) + 2.0 * g
    female = safe_cut(female, Pos((x_w1 - 1.0 + x_c) / 2.0, 0, skin + hc / 2.0) * Box(x_c - x_w1 + 1.0, wp, hc),
                      label="buckle tongue pocket")
    female = safe_cut(female, Pos(sum(fslot_x) / 2.0, 0, H / 2.0) * _srb_slot(fsl, W + 1.0, H + 2.0),
                      label="female strap slot")

    # ---- forces (estimates) ----
    rel = e - g
    P = _SRB_E * hm * b ** 3 * rel / (4.0 * a ** 3)
    tn = math.tan(math.radians(a_in))
    insert = 2.0 * P * (_SRB_MU + tn) / (1.0 - _SRB_MU * tn)
    if label:
        male.label = f"{label}_male"
        female.label = f"{label}_female"
    spec = Spec("side_release_buckle", {
        "strap": W, "strap_t": st, "thickness": H, "skin": skin, "gap": g, "beam": b, "prong": a, "barb": e,
        "lead": a_in, "pad": f, "material": material, "side": side, "proud": proud, "housing_w": Wf,
        "waist_w": Ww, "end_w": Ws, "channel_w": Wc, "channel_h": hc, "channel_len": x_c, "male_z": (z0, z1),
        "base_z": (z0, H), "play": {"Y": (-g, g), "Z": (-g, g)}, "barb_x": (x_bk, x_rt), "window_x": (x_we, x_w1),
        "prong_y": (y_i, y_o), "head_in": hin, "tongue_w": wt, "wing_w": ww, "swing_room": c_in,
        "male_x": (x_m0, x_tt), "female_x": (0.0, x_f1), "length": x_f1 - x_m0, "pull_out": x_rt + g + 1.0,
        "engagement": engagement, "release": rel, "strain": strain, "max_strain": eps,
        "squeeze_force": P, "insert_force": insert, "E": _SRB_E, "mu": _SRB_MU,
    })
    return male, female, spec
# ---- components/snaps/button-clasp.py ----


import math

# Flat-printed PLA in the layer plane (MPa) and PLA-on-PLA friction: the force estimates in the
# spec scale linearly with E (PETG ~2000, ABS ~2100); mu decides where a flank self-locks.
_BC_E = 2300.0
_BC_MU = 0.35


def _bc_dome(rb, rc, h, alpha, a0, grow):
    """A round button as a solid of revolution about +Y (its foot on the plane y=0, standing
    toward +Y): a cone whose flank leans ``alpha`` (rad) off the foot plane, from foot radius
    ``rb`` at y=0, running into a crest sphere of radius ``rc`` tangent to it, top at y=h.
    ``grow`` offsets every surface outward by that much (the dimple = the button + gap: crest
    sphere rc+grow on the same centre, the flank line pushed out by grow). The solid starts at
    y=``a0`` (below 0: a stub of the cone line's radius at a0 that reaches into the beam)."""
    from build123d import Axis, Line, ThreePointArc, make_face, revolve
    sa, ca, ta = math.sin(alpha), math.cos(alpha), math.tan(alpha)
    r_foot = rb + grow / sa                      # the (offset) flank line meets y=0 here
    cy = h - rc                                  # crest sphere centre on the axis
    R = rc + grow
    tang = (R * sa, cy + R * ca)                 # flank / sphere tangent point
    mid = (R * math.sin(alpha / 2.0), cy + R * math.cos(alpha / 2.0))
    r0 = r_foot - max(a0, 0.0) / ta              # radius where the solid starts
    edges = [Line((0.0, a0), (r0, a0))]
    if a0 < 0.0:
        edges += [Line((r0, a0), (r0, 0.0)), Line((r0, 0.0), tang)]
    else:
        edges += [Line((r0, a0), tang)]
    edges += [ThreePointArc(tang, mid, (0.0, h + grow)), Line((0.0, h + grow), (0.0, a0))]
    return revolve(make_face(edges), axis=Axis.Y)


def button_clasp(size, *, beam=None, height=None, bump=None, release=45.0, lead=30.0, length=None,
                 depth=None, double=False, pair=False, stops=1, pitch=None, tie=0.0, gap=None,
                 max_strain=None, label=None):
    """BUTTON CLASP (the "button clasp" leaf spring turned 90° to print): part A is a
    block standing on the bed; a straight slot along the bottom of one side face frees a thin
    BEAM lying in the bed plane, a round BUTTON stands near the beam's free end, and A pushes
    down into part B's pocket until the button pops into a DIMPLE in the pocket wall. The beam
    bends in the layer plane — it "never breaks off" — and the round button lets go again with
    a firm pull (easy in and out). Returns ``(relief, buttons, pocket, spec)`` in ONE frame,
    built SNAPPED (A seated in B):

      - A's footprint ``size`` = (x, y) mm (a number: square), centred on the origin, bed face
        z=0 (A prints as it sits). The clasp side is A's -Y face (y = -y/2): the beam runs
        along its bottom edge, ``spec.height`` tall (z 0..height) and ``spec.beam`` thick (Y;
        ``beam`` unset = auto: the thickness that bends its root 3/4 of the strain budget,
        1.2..3 mm — a firm click from any length), from its ROOT ``spec.root_x`` (the slot's
        round, U-shaped end: the stress relief) toward +X to the free TIP at A's +X face — the
        slot runs out through it. ``double=True``: two
        beams on that face, roots at both ends, tips meeting at x=0 across a ``slot_w`` cut
        (the doubled version: the pull is centred). ``pair=True``: the same on the +Y face too
        (a button each side: A cannot walk off one button, so it holds deeper).
      - ``relief`` = ``safe_cut`` it from A: the slot behind the beam (cut from below the bed,
        so the beam stands free) and, over beam and slot, a 45° CHAMFER that sets A's face back
        from the slot's far side up to the full face ``spec.chamfer_top`` above the bed — a
        square step there would sag onto the beam; the chamfer prints without support. A must
        be taller than ``spec.chamfer_top`` + 1 and solid over the beam's span.
        ``tie=0.3`` leaves the first ``tie`` mm of the slot uncut for ``slot_w`` at each tip:
        the beam's first layer then runs on into the body instead of ending in a lone tip the
        nozzle can peel up — snip it after printing.
      - ``buttons`` = ``safe_union`` it onto A (after the relief): each a cone of ``release``
        degrees (off the slide axis Z) ending in a round crest, ``bump`` proud of the face, foot
        radius ``spec.button_r``, centred at x = ``spec.button_x``, z = ``spec.button_z``. Its
        underside leans ``release`` from vertical: <= 45, so A prints as returned, no support.
      - ``pocket`` = ``safe_cut`` it from B: A's footprint grown by ``gap`` all round, floor
        z=0 (A's bed face rests on it), top z=``spec.depth`` (B's top face: set ``depth`` to
        make it deeper), a ``lead``-degree MOUTH chamfer ``spec.mouth`` = (width, height) mm
        round the top (the button rides in on it), and the DIMPLES: each button grown by
        ``gap``, ``bump`` + gap deep into the wall. Their roofs lean ``release`` <= 45° from
        vertical, so B prints pocket-up without support. B must stay solid ``spec.wall_room``
        mm outside the pocket. ``stops=n`` stacks n dimples ``pitch`` apart up the wall
        (``spec.stops_z``, home first): A clicks through each on the way down — a progressive
        snap that holds A (and what sits on it) up at n heights.
      - ``spec`` (print it): every field below plus the inputs.
    Place A and B with the same Location to put the clasp elsewhere.

    Fit: the pocket is A + 2*gap, so A can shift ``gap`` either way. ``spec.engagement`` = how
    far a button still overlaps B's wall with A shifted away from it (the least it ever holds
    by): ``bump - 2*gap`` single, ``bump - gap`` with ``pair`` (the far button holds then).
    bump defaults to engagement 0.8 (1.6 single, 1.2 pair, at gap 0.4); under 0.4 the helper
    refuses. ``spec.deflection`` = engagement: how far the beam must bend to let A out.

    Mechanics (cantilever from the slot's round end, point load at the button, ``spec.lever``
    = a out; bending about Z, I = height*beam^3/12):
      - root strain ``spec.strain`` = 3*bump*beam / (2*a^2), at the WORST deflection (A crowded
        against the clasp wall going in: the whole bump). The beam bends along its layers:
        limit 2% (PLA, repeated use; ``max_strain`` to set it). Over it the helper refuses and
        names the length (and footprint) that fits.
      - ``spec.slot_w`` lets the button go in ``bump`` + 0.2 before the tip (which moves further)
        bottoms in the slot: the slot's far side is an overtravel stop.
      - spring force at the button P = E*height*beam^3*deflection / (4*a^3), E = ``spec.E``
        (2300 MPa, flat PLA). Push-in ``spec.insert_force`` = P*(mu + tan lead)/(1 - mu*tan
        lead) (the mouth chamfer cams it in); pull-out ``spec.pull_force`` = the same with
        ``release`` (the button's flank against the dimple's lip); mu = ``spec.mu`` = 0.35;
        ``spec.spring_force`` = P; times the number of buttons. Estimates (+-50%), for comparing
        designs. ``spec.lock_angle`` = atan(1/mu) ~ 70.7°: a flank that steep would self-lock;
        ``release`` is held to 30..45 (a printable underside), so the clasp always pulls
        apart (``spec.releasable``): 45 = a firm detent (~2x the spring force), 30 slides.
    Range: release 30..45, lead 15..release (deg from the slide axis Z).
    Prove it HOLDS in a check: ``measure.escape(A, B, pull=(0, 0, spec.depth + 2), slack={"X":
    (-spec.gap, spec.gap), "Y": (-spec.gap, spec.gap)})`` must read HELD (an open pocket
    stops nothing going up: the button alone holds); A without its buttons must come out.
    """
    from build123d import Box, Cylinder, Plane, Polygon, Pos, Rot, extrude
    ctx = _label_context(label)
    if isinstance(size, (int, float)):
        X = Y = float(size)
    else:
        try:
            X, Y = float(size[0]), float(size[1])
        except Exception:
            raise SelectionError(f"button_clasp():{ctx} size must be a number (square) or (x, y) mm (got {size!r}).")
    t = 1.0 if beam is None else float(beam)
    g = PRINT_GAP if gap is None else float(gap)
    a_rel, a_in = float(release), float(lead)
    if X <= 0 or Y <= 0 or t <= 0 or g < 0:
        raise SelectionError(f"button_clasp():{ctx} size and beam must be > 0 and gap >= 0.")
    if t < 0.8:
        raise SelectionError(f"button_clasp():{ctx} beam {t:g} is under 0.8 mm (two perimeters): too thin to print.")
    if not 30.0 <= a_rel <= 45.0:
        raise SelectionError(
            f"button_clasp():{ctx} release {a_rel:g} deg is outside 30..45: the button's underside and the dimple's "
            "roof lean that far from vertical (past 45 they need support; under 30 it barely holds).")
    if not 15.0 <= a_in <= a_rel:
        raise SelectionError(
            f"button_clasp():{ctx} lead {a_in:g} deg must be 15..{a_rel:g} (release): the mouth chamfer must be "
            "shallower than the button's flank, or the flank, not the chamfer, cams it in.")
    n_stops = int(stops)
    if n_stops != stops or n_stops < 1:
        raise SelectionError(f"button_clasp():{ctx} stops must be a whole number >= 1 (got {stops!r}).")
    if max_strain is not None and float(max_strain) <= 0:
        raise SelectionError(f"button_clasp():{ctx} max_strain must be > 0 (a fraction: 0.02 = 2%).")
    eps = 0.02 if max_strain is None else float(max_strain)
    slack = g if pair else 2.0 * g
    if bump is None:
        bump = round(slack + 0.8, 6)
    h = float(bump)
    engagement = h - slack
    if engagement < 0.4 - 1e-9:
        raise SelectionError(
            f"button_clasp():{ctx} bump {h:g} leaves {engagement:.2f} mm of engagement once A shifts its {g:g} mm "
            f"gap off the wall (need >= 0.4, one nozzle width): use bump >= {slack + 0.4:g}"
            + ("." if pair else ", or pair=True so a second button holds the other way."))
    tie = float(tie)

    # ---- the button: cone of `release` off the face, crest sphere 0.6*bump ----
    al = math.radians(a_rel)
    rc = 0.6 * h
    rb = rc * math.sin(al) + (h - rc * (1.0 - math.cos(al))) / math.tan(al)
    hb_min = math.ceil((2.0 * rb + 0.6) * 10.0 - 1e-6) / 10.0
    hb = max(5.0, math.ceil(2.0 * rb + 1.0)) if height is None else float(height)
    if hb < hb_min - 1e-9:
        raise SelectionError(
            f"button_clasp():{ctx} height {hb:g} is too low for a {2 * rb:.1f} mm button ({h:g} bump, {a_rel:g} deg "
            f"flank) with 0.3 mm of beam above and below it: height >= {hb_min:g}, or lower bump.")
    if tie < 0 or tie > hb / 2.0:
        raise SelectionError(f"button_clasp():{ctx} tie {tie:g} must be 0 (none) .. height/2; one or two layers (0.2-0.3).")
    zb = hb / 2.0
    tip_m = 0.5                                       # beam left past the button's foot

    # ---- beam length: from the root (the slot's round end) to the tip ----
    def lay(s):
        """(root x, tip x, longest beam that fits) for a slot s wide: the round end keeps 1 mm of A behind it."""
        if double:
            tip = -s / 2.0
            return tip, X / 2.0 - 1.0 - s / 2.0 - s / 2.0
        return X / 2.0, X - 1.0 - s / 2.0

    def slot_for(L):
        a = L - tip_m - rb
        k_tip = 1.0 + 1.5 * (L - a) / a if a > 0 else 1.0
        return max(0.8, round(k_tip * (h + 0.2) + 0.05, 2))

    s = 0.8
    for _ in range(8):                                # the slot's width and the beam's length settle together
        tip_x, L_max = lay(s)
        L = L_max if length is None else float(length)
        s_next = slot_for(L)
        if abs(s_next - s) < 1e-9:
            break
        s = s_next
    if L > L_max + 1e-9:
        raise SelectionError(
            f"button_clasp():{ctx} length {L:g} does not fit on a {X:g} mm face"
            + (" (two beams, tips meeting at the middle)" if double else "")
            + f": at most {math.floor(L_max * 10.0) / 10.0:g}.")
    a = L - tip_m - rb
    if a - rb < 2.0:
        raise SelectionError(
            f"button_clasp():{ctx} a {L:.1f} mm beam leaves no lever under a {2 * rb:.1f} mm button: make the face "
            "longer" + (" or drop double=" if double else "") + ", or lower bump.")
    if beam is None:
        # Auto: the thickness that bends the root 3/4 of the budget (a firm click, never past it),
        # 1.2..3 mm — a long beam on a big face gets stiff enough to hold, a short one stays thin.
        t = min(3.0, max(1.2, math.floor(0.75 * eps * 2.0 * a * a / (3.0 * h) * 10.0) / 10.0))
    strain = 3.0 * h * t / (2.0 * a * a)
    if strain > eps:
        a_need = math.sqrt(3.0 * h * t / (2.0 * eps))
        L_need = math.ceil((a_need + tip_m + rb) * 10.0) / 10.0
        s_need = slot_for(L_need)
        X_need = (2.0 * (L_need + s_need + 1.0) if double else L_need + s_need / 2.0 + 1.0)
        raise SelectionError(
            f"button_clasp():{ctx} a {h:g} mm button {a:.1f} mm out on a {t:g} mm beam bends its root "
            f"{100 * strain:.1f}% when A is crowded against the wall (limit {100 * eps:g}%, bending along the "
            f"layers): it cracks after a few clicks. Lengthen the beam to >= {L_need:g} mm (size x >= "
            f"{math.ceil(X_need * 2.0) / 2.0:g}), thin the beam or lower bump.")
    root_x = tip_x - L
    if pair and Y < 2.0 * (t + s) + 2.0:
        raise SelectionError(
            f"button_clasp():{ctx} size y {Y:g} leaves no core between the two slots of pair=True: need >= "
            f"{2.0 * (t + s) + 2.0:.1f} (2*(beam + slot_w) + 2).")
    y0 = -Y / 2.0
    top = hb + t + s                                  # where the 45 deg chamfer meets A's full face

    # ---- relief (A): slot + 45 deg chamfer over it, one prism; round root end; tip cut ----
    x_end = -root_x if double else X / 2.0 + 1.0     # double: one slot behind both beams
    prof = Polygon([(y0 - 1.0, hb), (y0 + t, hb), (y0 + t, -1.0), (y0 + t + s, -1.0), (y0 + t + s, hb),
                    (y0 - 1.0, top + 1.0)], align=None)
    run = Pos(root_x, 0, 0) * extrude(Plane.YZ * prof, amount=x_end - root_x)
    roof = Polygon([(y0 - 1.0, hb), (y0 + t + s, hb), (y0 - 1.0, top + 1.0)], align=None)
    head = Pos(root_x - s / 2.0, 0, 0) * extrude(Plane.YZ * roof, amount=s / 2.0 + 0.5)
    end = Pos(root_x, y0 + t + s / 2.0, (hb - 1.0) / 2.0) * Cylinder(s / 2.0, hb + 1.0)
    relief = run + head + end
    if double:
        relief = relief + (head + end).mirror(Plane.YZ)
        relief = relief + Pos(0, y0 + (t - 1.0) / 2.0, (hb + 0.5 - 1.0) / 2.0) * Box(s, t + 1.0 + 0.01, hb + 1.5)
    if tie > 0:
        tx0 = tip_x - s
        tx1 = -tx0 if double else X / 2.0 + 1.0
        relief = relief - Pos((tx0 + tx1) / 2.0, y0 + (t + s - 1.0) / 2.0, (tie - 2.0) / 2.0) * Box(
            tx1 - tx0, t + s + 1.0 + 0.01, tie + 2.0)

    # ---- buttons (A) and dimples (B) ----
    button_x = root_x + a
    place = Pos(button_x, y0, zb) * Rot(Z=180)
    button = place * _bc_dome(rb, rc, h, al, -0.3, 0.0)
    dimple = place * _bc_dome(rb, rc, h, al, g - 0.05, g)
    r_wall = rb + g * (1.0 - math.cos(al)) / math.sin(al)   # the dimple's radius at the wall face
    p = round(2.0 * r_wall + 1.2, 2) if pitch is None else float(pitch)
    if n_stops > 1 and p < 2.0 * r_wall + 0.8:
        raise SelectionError(
            f"button_clasp():{ctx} pitch {p:g} leaves under 0.8 mm of wall between dimples {2 * r_wall:.1f} mm across: "
            f"use pitch >= {math.ceil((2.0 * r_wall + 0.8) * 10.0) / 10.0:g}.")
    stops_z = [zb + k * p for k in range(n_stops)]
    dimples = dimple
    for k in range(1, n_stops):
        dimples = dimples + Pos(0, 0, k * p) * dimple
    buttons = button
    if double:
        buttons = buttons + button.mirror(Plane.YZ)
        dimples = dimples + dimples.mirror(Plane.YZ)
    if pair:
        buttons = buttons + buttons.mirror(Plane.XZ)
        dimples = dimples + dimples.mirror(Plane.XZ)
        relief = relief + relief.mirror(Plane.XZ)

    # ---- pocket (B): footprint + gap, floor z=0, lead chamfer round the mouth, the dimples ----
    mw = round(h + 0.4, 2)
    mh = mw / math.tan(math.radians(a_in))
    d_min = stops_z[-1] + r_wall + 1.0 + mh
    D = math.ceil(d_min * 2.0 - 1e-6) / 2.0 if depth is None else float(depth)
    if D < d_min - 1e-9:
        raise SelectionError(
            f"button_clasp():{ctx} depth {D:g} puts the mouth chamfer ({mh:.1f} mm tall) into the "
            + ("top dimple" if n_stops > 1 else "dimple") + f": depth >= {math.ceil(d_min * 10.0) / 10.0:g}.")
    px, py = X + 2.0 * g, Y + 2.0 * g
    pocket = Pos(0, 0, (D + 1.0) / 2.0) * Box(px, py, D + 1.0)
    lip = Pos(0, 0, D) * extrude(Polygon([(-px / 2.0 - mw, -py / 2.0 - mw), (px / 2.0 + mw, -py / 2.0 - mw),
                                          (px / 2.0 + mw, py / 2.0 + mw), (-px / 2.0 - mw, py / 2.0 + mw)],
                                         align=None), amount=mh, dir=(0, 0, -1), taper=a_in)
    pocket = pocket + lip + Pos(0, 0, D + 0.5) * Box(px + 2.0 * mw, py + 2.0 * mw, 1.0) + dimples

    # ---- forces (estimates) ----
    mu = _BC_MU
    n_b = (2.0 if double else 1.0) * (2.0 if pair else 1.0)
    P = _BC_E * hb * t ** 3 * engagement / (4.0 * a ** 3)

    def push(angle):
        tn = math.tan(math.radians(angle))
        return n_b * P * (mu + tn) / (1.0 - mu * tn)
    lock = math.degrees(math.atan(1.0 / mu))
    if label:
        buttons.label = f"{label}_buttons"
    xs = [button_x, -button_x] if double else [button_x]
    spec = Spec("button_clasp", {
        "size": (X, Y), "gap": g, "beam": t, "height": hb, "bump": h, "release": a_rel, "lead": a_in,
        "length": L, "lever": a, "root_x": root_x, "tip_x": tip_x, "slot_w": s, "slot_y": (y0 + t, y0 + t + s),
        "double": bool(double), "pair": bool(pair), "tie": tie,
        "button_r": rb, "crest_r": rc, "button_x": xs, "button_z": zb, "chamfer_top": top,
        "depth": D, "mouth": (mw, mh), "wall_room": round(h + g + 1.6, 2),
        "stops": n_stops, "pitch": p, "stops_z": stops_z,
        "engagement": engagement, "deflection": engagement, "strain": strain, "max_strain": eps,
        "spring_force": n_b * P, "insert_force": push(a_in), "pull_force": push(a_rel),
        "releasable": a_rel < lock, "lock_angle": lock, "E": _BC_E, "mu": mu,
    })
    return relief, buttons, pocket, spec
# ---- components/snaps/cantilever-snap-fit.py ----
# Reference: Bayer MaterialScience, "Snap-Fit Joints for Plastics — A Design Guide" (cantilever
# chapter: Table 1 permissible deflection y = 0.67*eps*l^2/h for a constant section and
# y = 1.09*eps*l^2/h for one tapered to half its thickness; Fig. 14 hook profile; the mating /
# separation force W = P*(mu + tan(alpha))/(1 - mu*tan(alpha)) with the lead angle alpha going in
# and the return angle alpha' coming out — an inseparable joint where 1 - mu*tan(alpha') <= 0;
# the root-radius curve R/h >= 0.5). Copies used:
# https://fab.cba.mit.edu/classes/S62.12/people/vernelle.noel/Plastic_Snap_fit_design.pdf
# https://cdn.sparkfun.com/assets/home_page_posts/1/4/1/0/Plastic_Snap_fit_design.pdf
# (a published manufacturer guide; dimensions and formulas only).


def cantilever_snap(length, *, width=6.0, thickness=1.6, hook=1.0, lead_angle=30.0, retention_angle=90.0,
                    gap=None, pair=None, seat=0.0, taper=True, root_fillet=None, root=1.0, printed="standing",
                    max_strain=None, friction=0.4, label=None):
    """Cantilever SNAP-FIT with its matching SLOT: the arm goes into a blind slot in part B
    and its barb springs into a groove hidden inside it — no hole shows on B's outside, which is what sets
    it apart from ``snap_clip`` (whose barb latches through a window in a plate or a wall). The return face
    can be a 90° ledge (permanent) or sloped (``retention_angle`` < 90: it pulls apart at a definite force).
    Returns ``(arm, slot_cutter, spec)`` in ONE frame:

      - ``arm`` = rises along +Z from z=0 (part A's face) to z=``length``; ``width`` along X (centred), its
        barb side at y=0 with the barb toward +Y, its back at y=-``thickness``. It reaches ``root`` mm below
        z=0 so ``safe_union`` onto part A finds overlap; concave ``root_fillet`` arcs (default
        0.5*thickness, Bayer's R/h >= 0.5) flare both faces into A — keep them, a sharp root is where
        printed snaps crack. ``taper=True`` (default) thins the back to half the thickness at the tip (even
        strain along the arm, Bayer type 2); False keeps it constant.
        The barb (Bayer Fig. 14): the RETURN face from the arm at z=``spec.retention_z0`` out to ``hook`` mm
        at z=``spec.ledge_z`` (flat when ``retention_angle`` is 90), a flat LAND hook/2 long, then the
        lead-in RAMP at ``lead_angle`` from the arm axis back to the arm at the tip.
      - ``slot_cutter`` = ``safe_cut`` it from part B with B's mating face at z=``seat`` (default 0: B rests
        on A's face). It is the slot the arm enters — ``width + 2*gap`` wide, from just below B's face up to
        ``gap`` past the tip, with ``hook + gap`` of room behind the arm so it can bend in — plus the CATCH
        GROOVE in the slot's +Y wall, ``hook + gap`` deep, from ``gap`` under the return face up to the slot
        top, and a relief round the arm's root fillets at the mouth. B's material between its face and the
        groove is what the return face bears on.
      - ``spec`` (print it): ledge_z, retention_z0, tip_z, barb_h, land, lead_angle, retention_angle, hook,
        gap, engagement (hook - gap), deflection, strain, max_strain, printed, taper, separable, pull_ratio
        (separation force / insertion force from Bayer's W formula at ``friction``; None when the return
        face self-locks), friction, lateral_slop (how far B can shift sideways, toward the barb's release
        for one arm), holds_sideways (lateral_slop < engagement), pair, seat, slot (x, y, z size of one arm's slot
        below the groove), groove_y (y0, y1), groove_z (z0, z1), root_fillet, root_width (A must cover this
        in Y under the root), room_behind (how far behind the barb face, toward -Y, must stay clear in B).

    One arm in a slot holds B against a pull, but sideways B can shift toward +Y until the slot's mouth
    meets the arm's back root fillet (``spec.lateral_slop`` = hook + gap - the fillet's reach): with a
    gap over half the root fillet that passes the engagement and B slides off the barb
    (``spec.holds_sideways`` False) — do not count on a fillet's toe anyway. Locate B another way, or pass
    ``pair=spacing``:
    TWO arms back to back, barb faces ``spacing`` apart (centred on y=0, barbs out), each bending into the
    room behind it — one shared slot (the split arrow snap) when they stand close, two slots with a rib of
    B between them when they do not — and B can then shift only ``gap`` (lateral_slop) sideways while each
    barb keeps ``hook - gap``. ``spacing`` >= 2*(thickness + hook) so the arms can bend toward each other.

    Strain: pushing B on bends the arm by ``spec.deflection`` (hook - gap) at the barb; the root strain is
    deflection*thickness / (1.09*ledge_z^2) for the tapered arm (Bayer type 2) or / (0.67*ledge_z^2) for a
    constant one. Over ``max_strain`` it is refused with the length that fits. ``printed="standing"``
    (default: the arm grows layer by layer along its length, A printed face down) allows 1%, the bend
    pulling across the layer lines; ``printed="flat"`` (the arm lying in the bed plane) allows 2% — PLA,
    a few cycles; PETG takes about half again: pass ``max_strain``.
    Separation: with ``retention_angle`` >= 90 - atan(friction) (68° at the default 0.4) the return face
    self-locks — permanent; at 45° B pulls off with about ``spec.pull_ratio`` times the push-in force.
    Printing B face down on the bed: the slot is a vertical blind hole, the groove a recess in its wall
    whose ceiling is the slot's own top (one short bridge). ``hook`` >= 2*gap; ``lead_angle`` 15..60;
    ``retention_angle`` 30..90; ``length`` >= 3*thickness + the barb.
    """
    import math
    from build123d import Box, Cylinder, Plane, Polygon, Pos, Rotation, extrude
    ctx = _label_context(label)
    L, w, t, h = float(length), float(width), float(thickness), float(hook)
    if printed not in ("standing", "flat"):
        raise SelectionError(f"cantilever_snap():{ctx} printed must be \"standing\" or \"flat\" (got {printed!r}).")
    if L <= 0 or w <= 0 or t <= 0 or h <= 0:
        raise SelectionError(f"cantilever_snap():{ctx} length, width, thickness and hook must be > 0.")
    g = PRINT_GAP if gap is None else float(gap)
    if g < 0:
        raise SelectionError(f"cantilever_snap():{ctx} gap must be >= 0 (got {g:g}).")
    if h < 2.0 * g:
        raise SelectionError(f"cantilever_snap():{ctx} hook {h:g} must be >= 2*gap ({2.0 * g:g}) or the barb "
                             "springs back over nothing.")
    lead, ret = float(lead_angle), float(retention_angle)
    if not 15.0 <= lead <= 60.0:
        raise SelectionError(f"cantilever_snap():{ctx} lead_angle {lead:g} must be 15..60 deg.")
    if not 30.0 <= ret <= 90.0:
        raise SelectionError(f"cantilever_snap():{ctx} retention_angle {ret:g} must be 30..90 deg (90 = flat ledge).")
    land = 0.5 * h
    ramp_h = h / math.tan(math.radians(lead))
    ret_h = 0.0 if ret >= 90.0 - 1e-9 else h / math.tan(math.radians(ret))
    barb_h = land + ramp_h
    ledge_z = L - barb_h
    z_r0 = ledge_z - ret_h
    if z_r0 < 3.0 * t:
        raise SelectionError(
            f"cantilever_snap():{ctx} length {L:g} is too short to flex: need >= {3.0 * t + barb_h + ret_h:.2f} "
            f"(3*thickness + the {barb_h + ret_h:.2f} mm barb).")
    rf = 0.5 * t if root_fillet is None else float(root_fillet)
    rf = max(0.0, min(rf, z_r0 / 3.0))
    r0 = float(root)
    s0 = float(seat)
    if s0 < -r0 + 1e-9 or s0 > z_r0 - g - 1.0:
        raise SelectionError(f"cantilever_snap():{ctx} seat {s0:g} must lie between {-r0:g} and {z_r0 - g - 1.0:.2f} "
                             "(B keeps >= 1 mm of wall under the groove).")

    # Side profile in the YZ plane (y across the arm, z up), extruded along X by `width`.
    # The return face runs from the arm at z_r0 out to the full hook at ledge_z (flat when they coincide).
    tip_back = -t / 2.0 if taper else -t
    pts = [(-t, -r0), (0.0, -r0), (0.0, z_r0), (h, ledge_z), (h, ledge_z + land), (0.0, L), (tip_back, L),
           (-t, max(rf, 1e-3))]
    arm = extrude(Plane.YZ * Polygon(pts, align=None), amount=w / 2.0, both=True)
    if rf > 0:
        for y0, yc in ((-t - rf, -t - rf), (0.0, rf)):
            block = Pos(0, y0 + rf / 2.0, rf / 2.0) * Box(w, rf, rf)
            arc = Pos(0, yc, rf) * Rotation(0, 90, 0) * Cylinder(rf, w + 2.0)
            try:
                arm = arm + (block - arc)
            except Exception:
                _note("root-fillet-skipped", f"cantilever_snap{ctx}: a root fillet (r {rf:g}) did not apply — the arm "
                      "root is sharp on that face, where printed snaps crack; try a smaller root_fillet.", label)

    deflection = h - g
    k = 1.09 if taper else 0.67
    strain = deflection * t / (k * z_r0 * z_r0)
    eps = (0.01 if printed == "standing" else 0.02) if max_strain is None else float(max_strain)
    if strain > eps:
        need = math.sqrt(deflection * t / (k * eps)) + barb_h + ret_h
        raise SelectionError(
            f"cantilever_snap():{ctx} bending the arm {deflection:.2f} mm past its catch strains the root "
            f"{100 * strain:.1f}% (limit {100 * eps:g}% for printed={printed!r}): it cracks on the first click. "
            f"Lengthen to >= {need:.1f} mm, thin the arm, or shallow the hook.")

    def slot_for(face_y, back=None):
        """The slot + groove + mouth relief for one arm whose barb face is at y=face_y (barb toward +Y); the
        slot's back wall at y=back (default: hook + gap of bending room behind the arm)."""
        top = L + g
        z0 = s0 - 1.0
        back = face_y - t - h - g if back is None else back
        cut = Pos(0, (back + face_y + g) / 2.0, (z0 + top) / 2.0) * Box(w + 2.0 * g, face_y + g - back, top - z0)
        gy0, gy1 = face_y + g - 0.01, face_y + h + g
        gz0 = z_r0 - g
        groove = extrude(Plane.YZ * Polygon([(gy0, gz0), (gy1, ledge_z - g), (gy1, top), (gy0, top)], align=None),
                         amount=w / 2.0 + g, both=True)
        cut = cut + groove
        if rf > 0 and rf + g > s0:
            ry0, ry1 = min(back, face_y - t - rf - g), max(face_y + g, face_y + rf + g)
            rz1 = rf + g
            cut = cut + Pos(0, (ry0 + ry1) / 2.0, (z0 + rz1) / 2.0) * Box(w + 2.0 * g, ry1 - ry0, rz1 - z0)
        return cut

    # One arm: B shifts toward +Y (off the barb) until the slot's mouth relief meets the arm's back root
    # fillet, whose toe reaches `reach` past the arm's back at B's face — or until the slot's back wall meets
    # the arm, h + g along.
    zt = min(max(s0, 0.0), rf)
    reach = rf - math.sqrt(max(0.0, rf * rf - (rf - zt) ** 2)) if rf > 0 else 0.0
    slop = max(g, h + g - reach)
    if pair is None:
        cutter = slot_for(0.0)
    else:
        sp = float(pair)
        if sp < 2.0 * (t + h) - 1e-9:
            raise SelectionError(f"cantilever_snap():{ctx} pair spacing {sp:g} leaves the arms no room to bend toward "
                                 f"each other: need >= {2.0 * (t + h):g} (2*(thickness + hook)).")
        arm = Pos(0, sp / 2.0, 0) * arm + Pos(0, -sp / 2.0, 0) * arm.mirror(Plane.XZ)
        # Each arm bends into the room behind it; when the two rooms would leave B a rib under 1.2 mm
        # between them, they merge into one shared slot (the split arrow snap) instead of a sliver.
        back = sp / 2.0 - t - h - g
        one = slot_for(sp / 2.0, back=-0.5 if back < 0.6 else None)
        cutter = one + one.mirror(Plane.XZ)
        slop = g
    if label:
        arm.label = label

    mu = max(0.0, float(friction))
    def force_factor(angle):
        # Bayer: W = P * (mu + tan a) / (1 - mu * tan a); None where the face self-locks (a flat ledge always does).
        if angle >= 90.0 - 1e-9:
            return None
        ta = math.tan(math.radians(angle))
        den = 1.0 - mu * ta
        return None if den <= 1e-9 else (mu + ta) / den
    push = force_factor(lead)
    pull = force_factor(ret)
    spec = Spec("cantilever_snap", {
        "ledge_z": ledge_z, "retention_z0": z_r0, "tip_z": L, "barb_h": barb_h, "land": land, "lead_angle": lead,
        "retention_angle": ret, "hook": h, "gap": g, "engagement": h - g, "deflection": deflection,
        "strain": strain, "max_strain": eps, "printed": printed, "taper": bool(taper),
        "separable": pull is not None, "pull_ratio": None if pull is None or push is None else pull / push,
        "friction": mu, "lateral_slop": slop, "holds_sideways": slop < h - g - 1e-9,
        "pair": None if pair is None else float(pair), "seat": s0,
        "slot": (w + 2.0 * g, t + h + 2.0 * g, L + g - s0), "groove_y": (g, h + g), "groove_z": (z_r0 - g, L + g),
        "root_fillet": rf, "root_width": t + 2.0 * rf, "room_behind": t + h + g,
    })
    return arm, cutter, spec
# ---- components/snaps/four-way-snap.py ----


def _fws_taper(w0, w1, length):
    """Relief f of a cantilever whose width runs linearly w0 (root) -> w1 (load point, L out):
    forced a deflection d there, its root strain is 1.5*d*t / (L^2 * f), f = 3*w0*J/L^3 with
    J = integral_0^L (L-x)^2 / w(x) dx — f = 1 for a constant width, > 1 as it narrows."""
    import math
    if w1 >= w0 - 1e-9:
        return 1.0
    k = (w0 - w1) / length
    j = ((w0 * w0 - w1 * w1) / 2.0 - 2.0 * w1 * (w0 - w1) + w1 * w1 * math.log(w0 / w1)) / (k ** 3)
    return 3.0 * w0 * j / (length ** 3)


def four_way_snap(socket, *, thickness=1.6, bump=0.9, button_r=1.5, sleeve=None, base=3.0, chamfer=None,
                  gap=None, max_strain=None, label=None):
    """FOUR-WAY SNAP: a hollow square tenon whose four walls each end in a 45°
    TRIANGULAR TONGUE carrying a round BUTTON near its tip; it pushes into a square socket and
    the four buttons click into four dimples, one per side. Built to print LYING DOWN on a 45°
    diamond — insertion axis horizontal, every tongue bending along its layers, no supports, a
    one-rectangle first layer (the Slant 3D "four-way snap", redesigned for FDM). Returns
    ``(plug, socket_cutter, spec)`` in ONE frame, SNAPPED (installed):
      - part B carries the socket: its top face is z=0, its material below. ``socket`` = (x, y)
        mm (a number: square) is the pocket, centred on the origin, sides along X and Y.
        ``socket_cutter`` = that pocket down to ``spec.floor_z``, a 45° ``spec.mouth`` mm chamfer
        round its mouth (the buttons ride in on it) and the four dimples: ``safe_cut`` it from B.
        B must stay solid ``spec.wall_room`` mm round the pocket (the dimples go ``bump`` deep).
      - ``plug`` = the tenon, pushed in along -Z: a solid BASE (z 0..``base``) with the tube's
        outline — (socket - 2*gap) square, its four long corners chamfered ``spec.chamfer`` —
        then the SLEEVE (z -``sleeve``..0): the same outline as a closed tube ``thickness`` thick,
        no core; then each wall runs on into a TONGUE whose two edges are cut at 45° in its own
        plane, meeting in a point half the wall's width further down (a rectangular socket: the
        long walls' tongues reach further). Between two tongues each corner of the tube opens
        as a 90° V notch whose root sits on the sleeve: the tongues part only there, so each
        bends alone. A spherical-cap BUTTON (radius ``button_r``, standing ``bump`` proud of the
        wall) sits on each tongue's centre line as near its tip as the 45° edges leave room.
        The tip that leads goes in first; the base stays above B. Stops: the pocket floor
        (``gap`` past the longest tongue's point) or, fused to a bigger part A, A's face on B's
        top at z=0. Place both parts with the same Location to put the socket elsewhere.
    PRINT POSE: ``spec.print_pose * plug`` lays it down ready to slice: insertion axis along
    +Y (base face on y=0, tongues toward +Y), the (-X, -Y) corner straight down, so the
    cross-section is a diamond and every wall a plate leaning 45°. That corner's chamfer is the
    bed face (z=0): the first layer is ONE rectangle, ``spec.foot`` (w, l) mm — narrow for the
    part's height, print it with a brim. Each tongue's lower edge is its 45° tongue edge, rising
    from the V notch's root on the closed sleeve: nothing starts in mid-air (a 45° plate whose
    bottom edge runs parallel to the bed is a floating line, whatever its face angles say), no
    downward face leans past 45° (the bed face aside) — bar the buttons on the two lower
    tongues, whose caps face down-45°: a 1 mm bump the slicer prints with a little droop.
    A rectangular socket tips the diamond off its foot (the centre of mass is not over the
    bottom corner): the helper says so (note ``print-pose-off-foot``) — use a brim or ears.
    Mechanics: each tongue is a triangular cantilever from its root (the notch, where it parts
    from its neighbours) to the button, ``spec.lever`` mm (shortest tongue) — a triangle is
    nearly a constant-stress beam. Pushing in, the four buttons meet the mouth chamfer
    together, centre the plug and bend each tongue in by ``spec.deflection`` = bump - gap; the
    root strain ``spec.strain`` = 1.5*deflection*thickness / (lever^2 * f), f the taper's
    relief (f = 3*w0*J/L^3, J = integral (L-x)^2/w(x) dx), worst tongue taken. In the print
    pose the bending runs along the layers, so the budget is 2% (PLA, a few cycles;
    ``max_strain`` to set it — PETG takes about half again). Over it the helper refuses and
    says the bump that fits (a bigger socket, thinner walls or a smaller button also help).
    How it holds: seated, each button sits ``spec.engagement`` = bump - gap deep in its dimple
    with ``gap`` all round (``spec.lateral_slop`` = gap in X and Y, about as much in Z). Each
    dimple's top is a 45° roof (B printed mouth-up needs no support in it), so a pull lifts the
    buttons up a 45° flank: it comes out again with a firm tug (``spec.release`` = 45°, a
    detent — the video's "easy in and out"), pushing on reaches the floor.
    ``spec`` (print it): socket, gap, thickness, bump, button_r, engagement, deflection, base,
    sleeve, chamfer, tongue (x-walls, y-walls point lengths), lever, root_width, button_width,
    button_z (x-walls, y-walls), tip_z, floor_z, depth, mouth, wall_room, strain, max_strain,
    lateral_slop, release, foot, print_pose.
    """
    import math
    from build123d import Box, Cone, Plane, Polygon, Pos, Rot, Sphere, extrude
    ctx = _label_context(label)
    if isinstance(socket, (int, float)):
        sx = sy = float(socket)
    else:
        try:
            sx, sy = float(socket[0]), float(socket[1])
        except Exception:
            raise SelectionError(f"four_way_snap():{ctx} socket must be a number (square) or (x, y) mm (got {socket!r}).")
    t = float(thickness)
    bp = float(bump)
    R = float(button_r)
    g = PRINT_GAP if gap is None else float(gap)
    bt = float(base)
    if sx <= 0 or sy <= 0 or t <= 0 or bp <= 0 or R <= 0 or bt <= 0 or g < 0:
        raise SelectionError(f"four_way_snap():{ctx} socket, thickness, bump, button_r and base must be > 0 (gap >= 0).")
    if t < 0.8:
        raise SelectionError(f"four_way_snap():{ctx} thickness {t:g} is under 0.8 mm (two perimeters): too thin to print.")
    if bp < g + 0.4 - 1e-9:
        raise SelectionError(
            f"four_way_snap():{ctx} bump {bp:g} leaves {bp - g:.2f} mm of button in the dimple past the {g:g} gap "
            f"(need >= 0.4, one nozzle width): bump >= {g + 0.4:g}.")
    if bp > R - 1e-9:
        raise SelectionError(f"four_way_snap():{ctx} bump {bp:g} must be under button_r {R:g} (the button is a cap of "
                             "that sphere; a taller one undercuts itself).")
    if max_strain is not None and float(max_strain) <= 0:
        raise SelectionError(f"four_way_snap():{ctx} max_strain must be > 0 (a fraction: 0.02 = 2%).")
    eps = 0.02 if max_strain is None else float(max_strain)

    r2 = math.sqrt(2.0)
    A, B = sx / 2.0 - g, sy / 2.0 - g        # the tube's outer faces
    if min(A, B) <= 2.0 * t + 1.0:
        raise SelectionError(f"four_way_snap():{ctx} socket {sx:g} x {sy:g} is too small for {t:g} mm walls.")
    cf_max = 2.0 * t - 0.8 * r2              # a chamfer past this leaves the corner under 0.8 mm
    cf = (max(0.6, min(cf_max, 2.0 * t - 1.2))) if chamfer is None else float(chamfer)
    if cf < 0 or cf > cf_max + 1e-9:
        raise SelectionError(f"four_way_snap():{ctx} chamfer {cf:g} must be 0..{cf_max:.2f} (past that the tube's "
                             f"corner is under 0.8 mm of wall).")
    if sleeve is None:
        sl = max(2.0, math.floor(min(A, B)) / 2.0)
    else:
        sl = float(sleeve)
        if sl < 0:
            raise SelectionError(f"four_way_snap():{ctx} sleeve must be >= 0 (got {sl:g}).")

    # The button: a cap of a radius-R sphere standing bp proud of the wall; rb its foot circle.
    rb = math.sqrt(R * R - (R - bp) ** 2)
    margin = 0.4                             # tongue left beside the button's foot

    def tongue(half, tt):
        """(point length, lever, root width, width at the button, button depth below the root)."""
        wb = half - r2 * (rb + margin)       # the foot circle clears both 45° edges by margin
        w_root = tt + g                      # down from the notch root, where two tongues have parted by gap
        return half, wb - w_root, 2.0 * (half - w_root), 2.0 * (half - wb), wb

    def worst(tt, a, b):
        """Root strain of the worst tongue (None: no lever left) and the tongues by wall."""
        ts = {"x": tongue(b, tt), "y": tongue(a, tt)}   # x-walls span Y (half b); y-walls span X (half a)
        if any(lever <= 0.5 or w1 <= 0 for _, lever, _, w1, _ in ts.values()):
            return None, ts
        return max(1.5 * (bp - g) * tt / (lever * lever * _fws_taper(w0, w1, lever))
                   for _, lever, w0, w1, _ in ts.values()), ts

    delta = bp - g
    strain, tongues = worst(t, A, B)
    if strain is None:
        raise SelectionError(
            f"four_way_snap():{ctx} socket {sx:g} x {sy:g} is too small for a {2 * R:g} mm button: the 45° tongues "
            f"leave no lever between the notch and the button. Use a bigger socket or a smaller button_r.")
    lever_min = min(tongues["x"][1], tongues["y"][1])
    if strain > eps:
        fixes = []
        fits = g + delta * eps / strain
        if fits >= g + 0.4:
            fixes.append(f"shallow the bump to <= {math.floor(fits * 20.0) / 20.0:g}")
        tt = round(t - 0.1, 2)
        while tt >= 0.8 and (worst(tt, A, B)[0] or 1.0) > eps:
            tt = round(tt - 0.1, 2)
        if tt >= 0.8:
            fixes.append(f"thin the walls to <= {tt:g}")
        grow = 0.5
        while (worst(t, A + grow / 2.0, B + grow / 2.0)[0] or 1.0) > eps:
            grow += 0.5
        fixes.append(f"grow the socket to >= {sx + grow:g} x {sy + grow:g}")
        raise SelectionError(
            f"four_way_snap():{ctx} bending each tongue {delta:.2f} mm (bump - gap) strains its {lever_min:.1f} mm lever "
            f"{100 * strain:.1f}% at the root (limit {100 * eps:g}%): it cracks on the first click. "
            f"Fix: {', or '.join(fixes)} (a smaller button_r also lengthens the lever).")

    z_tip = -sl - max(A, B)
    floor_z = z_tip - g
    S = 4.0 * (A + B + sl + bt) + 50.0

    outline = [(-A + cf, -B), (A - cf, -B), (A, -B + cf), (A, B - cf), (A - cf, B), (-A + cf, B), (-A, B - cf), (-A, -B + cf)]

    # ---- base + sleeve: one prism of the chamfered outline, hollowed below z=0 ----
    plug = Pos(0, 0, -sl) * extrude(Polygon(outline, align=None), amount=sl + bt)
    if sl > 0:
        plug = safe_cut(plug, Pos(0, 0, -sl / 2.0 - 0.5) * Box(2.0 * (A - t), 2.0 * (B - t), sl + 1.0),
                        label="four_way_snap sleeve")

    # ---- tongues: the -X one built in place (a triangle in its wall), turned for the others ----
    ov = min(0.5, sl + bt)

    def tongue_solid(d, half):
        tri = Polygon([(-(half + ov), -sl + ov), (half + ov, -sl + ov), (0.0, -sl - half)], align=None)
        return extrude(Plane.YZ.offset(-d) * tri, amount=t, dir=(1, 0, 0))

    def button_solid(d, zb):
        cap = Pos(-d - bp + R, 0, zb) * Sphere(R)
        return cap & (Pos(-d + 0.3 - S / 2.0, 0, zb) * Box(S, 4.0 * R, 4.0 * R))

    def dimple_solid(d, zb):
        r = R + g
        roof = Pos(-d - bp + R, 0, zb + r / r2 + r / (2.0 * r2)) * Cone(r / r2, 0.0, r / r2)
        return Pos(-d - bp + R, 0, zb) * Sphere(r) + roof

    clip = Pos(0, 0, -S / 2.0) * extrude(Polygon(outline, align=None), amount=S)
    walls = [("-X", A, "x", 0), ("-Y", B, "y", 90), ("+X", A, "x", 180), ("+Y", B, "y", 270)]
    dimples = []
    for name, d, key, rot in walls:
        half, _, _, _, wb = tongues[key]
        zb = -sl - wb
        f = (Rot(Z=rot) * tongue_solid(d, half)) & clip
        plug = safe_union(plug, f, label=f"four_way_snap tongue {name}")
        plug = safe_union(plug, Rot(Z=rot) * button_solid(d, zb), label=f"four_way_snap button {name}")
        dimples.append(Rot(Z=rot) * dimple_solid(d, zb))

    # ---- socket: pocket to the floor, 45° mouth chamfer, the four dimples ----
    mouth = round(delta + 0.4, 2)
    pocket = Pos(0, 0, (floor_z + 1.0) / 2.0) * Box(sx, sy, 1.0 - floor_z)
    lip = extrude(Polygon([(-sx / 2.0 - mouth, -sy / 2.0 - mouth), (sx / 2.0 + mouth, -sy / 2.0 - mouth),
                                          (sx / 2.0 + mouth, sy / 2.0 + mouth), (-sx / 2.0 - mouth, sy / 2.0 + mouth)],
                                         align=None), amount=mouth, dir=(0, 0, -1), taper=45.0)
    socket_cutter = pocket + lip + (Pos(0, 0, 0.5) * Box(sx + 2.0 * mouth, sy + 2.0 * mouth, 1.0))
    for dm in dimples:
        socket_cutter = socket_cutter + dm

    # Print pose: base face to y=0, the (-X, -Y) corner's chamfer down on z=0.
    v_bed = (-A - B + cf) / r2
    print_pose = Pos(0, bt, -v_bed) * Rot(X=90) * Rot(Z=45)
    if abs(A - B) > cf + 1e-9:
        _note("print-pose-off-foot", f"four_way_snap{ctx}: a {sx:g} x {sy:g} socket's diamond stands "
              f"{abs(A - B) / r2:.1f} mm beside its {cf * r2:.1f} mm foot in the print pose (the centre of mass is not over "
              "the bottom corner): print it with a brim or mouse ears, or it tips.", label)

    spec = Spec("four_way_snap", {
        "socket": (sx, sy), "gap": g, "thickness": t, "bump": bp, "button_r": R,
        "engagement": delta, "deflection": delta, "base": bt, "sleeve": sl, "chamfer": cf,
        "tongue": (tongues["x"][0], tongues["y"][0]), "lever": lever_min,
        "root_width": min(tongues["x"][2], tongues["y"][2]), "button_width": min(tongues["x"][3], tongues["y"][3]),
        "button_z": (-sl - tongues["x"][4], -sl - tongues["y"][4]), "tip_z": z_tip, "floor_z": floor_z,
        "depth": -floor_z, "mouth": mouth, "wall_room": round(bp + 1.6, 2), "strain": strain, "max_strain": eps,
        "lateral_slop": g, "release": 45.0, "foot": (cf * r2, sl + bt + cf), "print_pose": print_pose,
    })
    return plug, socket_cutter, spec
# ---- components/snaps/snap-cap.py ----
# Reference: Bayer MaterialScience, "Snap-Fit Joints for Plastics — A Design Guide", annular snap
# joints (section D): Fig. 28 / calculation example, a lamp housing and its push-on cover — the
# housing's outer wall carries a 90° V BEAD (45° lead and return flanks), the cover's skirt a
# matching 90° V GROOVE near its open end, 1 mm undercut, both walls the same 2.5 mm; strain =
# undercut / joint diameter (halved when both parts flex). Copies used:
# https://fab.cba.mit.edu/classes/S62.12/people/vernelle.noel/Plastic_Snap_fit_design.pdf
# https://cdn.sparkfun.com/assets/home_page_posts/1/4/1/0/Plastic_Snap_fit_design.pdf
# (a published manufacturer guide; dimensions and figures only).


def snap_cap(diameter, height, *, wall=2.0, lid_thickness=2.0, skirt=6.0, bead=0.8, gap=None,
             skirt_thickness=None, label=None):
    """ROUND push-on snap CAP for a cylindrical container you already built — the
    annular snap joint of Bayer's snap-fit guide (Fig. 28, lamp housing and cover): a 90° V
    BEAD standing proud of the container's outer wall just under the rim, and a matching 90° V
    GROOVE inside the cap's skirt near its open end. Push the cap down: the skirt's mouth rides
    up the bead's 45° upper flank, stretches over it and clicks shut with the bead in the
    groove; the bead's 45° lower flank is the return angle (pry it off). Unlike
    ``snap_lid_box`` it does not build the container: it fits one you have.
    Returns ``(bead_ring, cap, spec)``:

      - ``bead_ring`` = a ring to ``safe_union`` onto the container, in the CONTAINER's frame
        (axis Z, base at z=0, rim top at z=``height``, outer Ø ``diameter``): a V of 45° flanks
        standing ``bead`` proud of the wall, centred ``spec.bead_z`` (seated groove centre),
        reaching 0.5 mm into the wall so the union has overlap. ``wall`` is the container's wall
        (only checked: the bead must not need it, but the cap's skirt defaults to it).
      - ``cap`` = built RIGHT WAY UP FOR PRINTING: the plate lies on z=0..``lid_thickness``
        (Ø ``spec.cap_od``) and the skirt rises from it to z = lid_thickness + skirt, ``spec.skirt_t``
        thick (default = ``wall``: both parts alike, as in the reference), with the V GROOVE in
        its inner face ``spec.lip`` above the groove's mouth-side edge from the skirt's tip.
        Print as returned (plate on the bed, skirt up): the groove's 45° flanks need no support.
      - ``spec`` = seat (``cap_on = spec.seat * cap``: plate on the rim, a ``Rot(X=180)``),
        rim_z, seated_plate_z, bead_z (bead centre, container frame), bead_r (its crest radius),
        bead_span (z0, z1 where it meets the wall), groove_r (groove root radius), cap_groove_z
        (groove centre, cap frame), skirt_behind_groove, engagement (bead - gap), skirt_t,
        skirt_inner_r (= diameter/2 + gap), cap_od, skirt_tip_z (seated), hoop_strain (a
        FRACTION: 0.01 = 1 %), plus the inputs. To seat it with a mate instead: ``circular``
        mate, the cap's skirt-inner circle (radius ``spec.skirt_inner_r`` at z = lid_thickness)
        onto the jar's rim circle, ``flip=True`` (the cap is authored upright) — it lands
        exactly where ``spec.seat`` puts it.

    Fit: the skirt clears the container by ``gap`` (default PRINT_GAP) radially; the bead
    reaches ``bead - gap`` past the skirt's inner face (the undercut); the groove is the bead's
    V grown by ``gap`` along its flanks, so seated nothing touches. The click is the skirt ring
    stretching by bead - gap: hoop strain (bead - gap) / (diameter/2 + gap), Bayer's
    undercut / diameter with the container taken rigid — ~2 % on a Ø40 jar at the defaults
    (half that if the jar wall flexes as much as the skirt); warning ``snap-cap-strain`` past 2.5 % (PLA whitens or cracks: lower ``bead``). ``skirt``
    must be between 3 and height - 3 and leave the groove room; the skirt must keep >= 0.8 mm
    behind the groove root.
    """
    import math
    from build123d import Axis, Cylinder, Plane, Polygon, Pos, Rot, revolve
    d, H = float(diameter), float(height)
    if d <= 0 or H <= 0:
        raise SelectionError(f"snap_cap():{_label_context(label)} diameter and height must be > 0.")
    wall = float(wall)
    t = float(lid_thickness)
    g = PRINT_GAP if gap is None else float(gap)
    bead = float(bead)
    skirt = float(skirt)
    if wall <= 0 or t <= 0 or bead <= 0 or g < 0:
        raise SelectionError(f"snap_cap():{_label_context(label)} wall, lid_thickness and bead must be > 0; gap >= 0.")
    if bead <= g + 0.2:
        raise SelectionError(f"snap_cap():{_label_context(label)} bead {bead:g} must exceed gap + 0.2 ({g + 0.2:g}) to engage.")
    if skirt < 3.0 or skirt > H - 3.0:
        raise SelectionError(f"snap_cap():{_label_context(label)} skirt must be between 3 and height - 3 (= {H - 3.0:g}).")
    R = d / 2.0
    st = wall if skirt_thickness is None else float(skirt_thickness)
    r_in = R + g                       # skirt inner radius
    r_out = r_in + st                  # cap outer radius
    s2 = math.sqrt(2.0)
    r_groove = R + bead + g * s2       # the bead's V offset by `gap` along its 45° flanks
    half = r_groove - r_in             # groove half-width at the skirt's inner face
    if r_out - r_groove < 0.8:
        raise SelectionError(
            f"snap_cap():{_label_context(label)} the groove leaves {r_out - r_groove:.2f} mm of skirt behind it "
            f"(need >= 0.8): use skirt_thickness >= {r_groove - r_in + 0.8:.1f} or a smaller bead.")
    lip = max(1.0, bead)               # skirt left between the groove and the skirt's tip
    if lip + 2.0 * half > skirt - 0.5:
        raise SelectionError(
            f"snap_cap():{_label_context(label)} skirt {skirt:g} is too short for the {2.0 * half:.2f} mm groove "
            f"{lip:g} mm from its tip: need skirt >= {lip + 2.0 * half + 0.5:.1f}.")
    strain = (bead - g) / r_in
    if strain > 0.025:
        _note("snap-cap-strain",
              f"snap_cap{_label_context(label)}: the skirt stretches {100.0 * strain:.1f} % over the bead "
              f"(bead - gap = {bead - g:g} on a Ø{2.0 * r_in:g} ring) — past 2.5 % PLA whitens or cracks; lower bead.",
              label)

    # ---- cap (own frame, print orientation): plate + skirt, the V groove near the skirt's tip ----
    plate = Pos(0, 0, t / 2.0) * Cylinder(r_out, t)
    ring = (Pos(0, 0, t - 1.0 + (skirt + 1.0) / 2.0) * Cylinder(r_out, skirt + 1.0)) - \
        (Pos(0, 0, t + skirt / 2.0 + 0.5) * Cylinder(r_in, skirt + 3.0))
    cap = safe_add(plate, ring, min_overlap=0.9, label="snap_cap skirt")
    zg = t + skirt - lip - half                  # groove centre, cap frame
    groove_profile = Plane.XZ * Polygon((r_groove, zg), (r_in - 0.5, zg - half - 0.5),
                                        (r_in - 0.5, zg + half + 0.5), align=None)
    cap = cap - revolve(groove_profile, axis=Axis.Z)

    # ---- bead ring (container frame) ----
    zc = H + t - zg                              # groove centre once seated (plate on the rim)
    bead_profile = Plane.XZ * Polygon((R + bead, zc), (R - 0.5, zc - bead - 0.5), (R - 0.5, zc + bead + 0.5),
                                      align=None)
    bead_ring = revolve(bead_profile, axis=Axis.Z)
    if label:
        cap.label = f"{label}_cap"
        bead_ring.label = f"{label}_bead"
    spec = Spec("snap_cap", {
        "diameter": d, "height": H, "wall": wall, "gap": g, "bead": bead, "lid_thickness": t, "skirt": skirt,
        "skirt_t": st, "skirt_inner_r": r_in, "cap_od": 2.0 * r_out, "rim_z": H, "seat": Pos(0, 0, H + t) * Rot(X=180),
        "seated_plate_z": (H, H + t), "skirt_tip_z": H - skirt, "bead_z": zc, "bead_r": R + bead,
        "bead_span": (zc - bead, zc + bead), "groove_r": r_groove, "cap_groove_z": zg, "lip": lip,
        "skirt_behind_groove": r_out - r_groove, "engagement": bead - g, "hoop_strain": strain,
    })
    return bead_ring, cap, spec
# ---- components/snaps/snap-clip.py ----
# Reference: Bayer MaterialScience, "Snap-Fit Joints for Plastics — A Design Guide" (cantilever
# chapter: Fig. 1 lugs tapering h -> h/2, Table 1 row 2 y = 1.09*eps*l^2/h, Fig. 12 hook through
# a window, Fig. 14 hook profile — 90° retention face, a flat land, a lead ramp at angle alpha
# down to a blunt tip face —, the calculation example's alpha = 30°, Fig. 3 chassis-cover clips
# through a wall window, the root-radius curve R/h >= 0.5). Copies used:
# https://fab.cba.mit.edu/classes/S62.12/people/vernelle.noel/Plastic_Snap_fit_design.pdf
# https://cdn.sparkfun.com/assets/home_page_posts/1/4/1/0/Plastic_Snap_fit_design.pdf
# (a published manufacturer guide; dimensions and figures only).


def snap_clip(length, *, width=6.0, thickness=1.6, hook=None, catch="plate", catch_t=None, gap=None,
              standoff=None, root_fillet=None, root=1.0, pair=None, printed="standing", max_strain=None,
              lead_angle=30.0, label=None):
    """Cantilever SNAP-FIT clip: a tapered arm with a barbed tip, plus the window it
    clicks through. Returns ``(hook, catch_cutter, spec)`` in ONE shared frame:
      - ``hook`` = the arm rising along +Z from z=0 (it also reaches ``root`` mm below z=0
        so ``safe_union`` onto part A sees real overlap — part A must cover the arm's whole
        footprint, ``spec.root_width`` wide in Y, or the union finds nothing). Its back face
        tapers from ``thickness`` at the root to half that at the tip (even strain along the
        arm); the barb is the Bayer hook (Fig. 14 of their snap-fit guide): a flat 90 deg
        retention LEDGE ``hook`` mm deep toward +Y at z = ``spec.ledge_z``, a flat LAND hook/2
        long standing at y = hook, then the lead-in RAMP at ``lead_angle`` (default 30 deg, the
        guide's example) from the arm axis running back to the arm's face at the tip, which ends
        in a blunt end face (the arm's tip thickness, thickness/2). So the barb is
        ``spec.barb_h`` = hook/2 + hook/tan(lead_angle) tall and ledge_z = length - barb_h.
        Concave root fillets (radius ``root_fillet``, default 0.5*thickness) flare BOTH faces
        into part A, so at the root the arm is ``thickness + 2*root_fillet`` wide and its toe
        reaches ``root_fillet`` past the barb face (y = root_fillet) — a wall standing closer
        than that clashes with the toe. Keep the fillets: a sharp root is where printed clips
        crack.
      - ``catch_cutter`` = the window in part B, by ``catch``:
          "plate" (default): part B is a plate PERPENDICULAR to the arm that the arm pokes
            through (a cover on a base). A rectangular through-window for a plate
            ``catch_t`` thick (default 2*thickness) whose TOP face sits at
            z = ``spec.catch_top_z`` = ledge_z - gap: ``safe_cut`` it from that plate placed
            there. The window is the arm footprint plus ``hook`` of deflection room behind it
            plus ``gap`` all round; the barb bends in to pass, springs back over the window
            edge, and its ledge latches on the plate top with ``hook - gap`` of engagement.
          "wall": part B is a wall PARALLEL to the arm on the barb side — the common lid
            clip, an arm hanging from a lid along the inside of a box wall with the barb
            hooking out through a window in that wall. The wall's inner face stands at
            y = ``standoff`` (default max(gap, root_fillet): the least that clears the root
            toe) and is ``catch_t`` thick (default 2*thickness). The cutter is a
            through-window along Y, ``width + 2*gap`` wide, from z = ledge_z - gap (the window
            edge nearest the arm root is what the ledge latches on) up to z = length + gap:
            ``safe_cut`` it from the wall in this frame. Engagement is ``hook - standoff``;
            keep hook >= standoff + 0.5 (1.4 mm hooks on 0.8 standoffs latch crisply). The
            default standoff puts the root toe in CONTACT with the wall face (zero margin);
            pass ``standoff=root_fillet + gap`` for daylight there. ``spec.window`` is the
            HOLE's size (x, y, z); the cutter itself runs 1 mm past the wall on both faces.
      - ``spec`` (print it): ledge_z, tip_z, barb_h, engagement, deflection, strain,
        max_strain, lateral_slop (plate: how far B can shift toward the barbs — None for
        "wall", where the box's own fit decides), pair, standoff,
        root_width (part A must be at least this wide in Y under the root), room_behind (how
        far BEHIND THE BARB FACE, toward -Y, must stay clear: the arm's thickness plus its
        deflection, or the root toe, whichever reaches further), window (size x, y, z) and
        window_z (z0, z1); "plate" adds catch_top_z. For "wall" pass ``catch_t`` = the wall's
        real thickness (the default 2*thickness is a plate's).
      - ``hook`` defaults to 1.0 for "plate" and ``standoff + 0.6`` for "wall" (the wall
        stands ``standoff`` off the arm, so a 1.0 hook would barely reach it).
      - ``pair=spacing`` (mm, "plate" only) builds TWO arms back to back, barbs facing out,
        their faces ``spacing`` apart along Y (centred on y=0), and one cutter holding both
        windows. Pushing B sideways now drives the far arm's window edge into that arm after
        ``gap``, so ``spec.lateral_slop`` = gap < engagement: the pair holds where one arm
        cannot. ``spacing`` >= 2*(hook + gap) so the arms can bend toward each other.
      - Strain: forcing the barb past its catch bends the arm by ``spec.deflection``; the root
        strain is ``spec.strain`` = 1.09*deflection*thickness/ledge_z^2 (a beam tapered to half
        its thickness). Over ``max_strain`` the helper refuses and says the length that fits.
        ``printed="standing"`` (default: the arm grows layer by layer along its length, as on a
        lid printed plate-down) allows 1%, because the bend pulls across the layer lines;
        ``printed="flat"`` (arm lying in the bed plane) allows 2% — PLA, a few cycles. PETG
        takes about half again: pass ``max_strain`` to set it yourself.
    Orientation: ``width`` runs along X, deflection is along Y, the arm rises +Z from part A.
    A clip HANGING from a lid is the same arm turned over: build the lid plate on z=0 with the
    arms rising from its top face (``hook.moved(Pos(x, y, plate_t))``) and let the seat
    (``spec.seat`` of the box helper, or the planar mate) flip the whole lid — the
    window's z0 edge, "the bottom edge the ledge latches on" in this frame, becomes the top
    edge of the window in the box wall once hung, with the ledge resting on it from below. To
    turn one arm over in place instead: ``Rotation(180, 0, 0) * hook`` points it -Z with the
    barb toward -Y. An arm that must lie IN the lid's plane (so a flat-printed lid prints the
    arm flat too) is ``Rotation(-90, 0, 0) * hook``: it then runs along +Y from the lid's edge
    with the barb pointing -Z, and its catch is a ledge or the wall top it hooks under — place
    that edge at ``spec.ledge_z`` along the arm. Print orientation is the strain budget: a lid
    printed plate-down grows its arms standing, layer lines across the bend — the weak way,
    hence the 1% default; the in-plane arm prints flat and may take ``printed="flat"``. The arm
    needs ``length`` >= 3*thickness + barb_h to flex at all; ``hook`` >= 2*gap; ``lead_angle``
    15..60 deg (steeper pushes harder; the 90 deg ledge is what holds).
    """
    import math
    from build123d import Box, Cylinder, Plane, Polygon, Pos, Rotation, extrude
    L = float(length)
    w = float(width)
    t = float(thickness)
    if catch not in ("plate", "wall"):
        raise SelectionError(f"snap_clip():{_label_context(label)} catch must be \"plate\" or \"wall\" (got {catch!r}).")
    if printed not in ("standing", "flat"):
        raise SelectionError(f"snap_clip():{_label_context(label)} printed must be \"standing\" or \"flat\" (got {printed!r}).")
    if pair is not None and catch != "plate":
        raise SelectionError(f"snap_clip():{_label_context(label)} pair= is for catch=\"plate\"; wall clips pair "
                             "through the box: put one on each opposite wall.")
    g = PRINT_GAP if gap is None else float(gap)
    if hook is None:
        # A wall clip's barb has to cross the standoff before it reaches the wall at all.
        rf0 = 0.5 * t if root_fillet is None else float(root_fillet)
        so0 = max(g, rf0) if standoff is None else float(standoff)
        hook = 1.0 if catch == "plate" else max(1.0, so0 + 0.6)
    h = float(hook)
    if L <= 0 or w <= 0 or t <= 0 or h <= 0:
        raise SelectionError(f"snap_clip():{_label_context(label)} length, width, thickness and hook must be > 0.")
    if h < 2.0 * g:
        raise SelectionError(
            f"snap_clip():{_label_context(label)} hook {h:g} must be >= 2*gap ({2.0 * g:g}) or the barb "
            "springs back over nothing.")
    lead = float(lead_angle)
    if not 15.0 <= lead <= 60.0:
        raise SelectionError(f"snap_clip():{_label_context(label)} lead_angle {lead:g} must be 15..60 deg.")
    land = 0.5 * h                        # the hook's flat top (Bayer Fig. 14)
    ramp_h = h / math.tan(math.radians(lead))
    barb_h = land + ramp_h
    ledge_z = L - barb_h
    if ledge_z < 3.0 * t:
        raise SelectionError(
            f"snap_clip():{_label_context(label)} length {L:g} is too short to flex: need >= "
            f"{3.0 * t + barb_h:.2f} (3*thickness + the {barb_h:.2f} mm barb).")
    rf = 0.5 * t if root_fillet is None else float(root_fillet)
    rf = max(0.0, min(rf, ledge_z / 3.0))
    ct = 2.0 * t if catch_t is None else float(catch_t)
    r0 = float(root)

    # Side profile in the YZ plane (y across the arm, z up), extruded along X by `width`.
    # The back face stays vertical through the fillet zone, then tapers to t/2 at the tip.
    pts = [(-t, -r0), (0.0, -r0), (0.0, ledge_z), (h, ledge_z), (h, ledge_z + land), (0.0, L), (-t / 2.0, L),
           (-t, max(rf, 1e-3))]
    arm = extrude(Plane.YZ * Polygon(pts, align=None), amount=w / 2.0, both=True)
    if rf > 0:
        # Concave root fillets: a block on each face minus the cylinder that leaves the arc.
        for y0, yc in ((-t - rf, -t - rf), (0.0, rf)):
            block = Pos(0, y0 + rf / 2.0, rf / 2.0) * Box(w, rf, rf)
            arc = Pos(0, yc, rf) * Rotation(0, 90, 0) * Cylinder(rf, w + 2.0)
            try:
                arm = arm + (block - arc)
            except Exception:
                _note("root-fillet-skipped", f"snap_clip{_label_context(label)}: a root fillet (r {rf:g}) did not "
                      "apply — the arm root is sharp on that face, where printed clips crack; try a smaller root_fillet.", label)

    win_w = w + 2.0 * g
    if catch == "plate":
        # Window: arm footprint + deflection room (`hook`) behind it + gap all round, through
        # the catch plate whose top sits `gap` under the ledge; 1 mm overshoot each side.
        win_d = t + h + 2.0 * g
        catch_cutter = Pos(0, -(t + h) / 2.0, ledge_z - g - ct / 2.0) * Box(win_w, win_d, ct + 2.0)
        engagement = h - g
        so = g
        extra = {"catch_top_z": ledge_z - g, "window_z": (ledge_z - g - ct, ledge_z - g),
                 "window": (win_w, win_d, ct)}
    else:
        so = max(g, rf) if standoff is None else float(standoff)
        if so < rf - 1e-9:
            raise SelectionError(
                f"snap_clip():{_label_context(label)} standoff {so:g} is inside the root fillet's toe "
                f"({rf:g}): the wall would clash with the arm root — raise standoff or lower root_fillet.")
        engagement = h - so
        if engagement < 0.5:
            raise SelectionError(
                f"snap_clip():{_label_context(label)} hook {h:g} minus standoff {so:g} leaves {engagement:.2f} mm "
                "of engagement (need >= 0.5): deepen the hook or stand the wall closer.")
        z0, z1 = ledge_z - g, L + g
        win_h = z1 - z0
        catch_cutter = Pos(0, so + ct / 2.0, (z0 + z1) / 2.0) * Box(win_w, ct + 2.0, win_h)
        extra = {"window_z": (z0, z1), "window": (win_w, ct, win_h)}
    deflection = engagement
    # Root strain of a cantilever tapered to half its thickness, forced `deflection` at the ledge.
    strain = 1.09 * deflection * t / (ledge_z * ledge_z)
    eps = (0.01 if printed == "standing" else 0.02) if max_strain is None else float(max_strain)
    if strain > eps:
        need = math.sqrt(1.09 * deflection * t / eps) + barb_h
        raise SelectionError(
            f"snap_clip():{_label_context(label)} bending the arm {deflection:.2f} mm past its catch strains the root "
            f"{100 * strain:.1f}% (limit {100 * eps:g}% for printed={printed!r}): it cracks on the first click. "
            f"Lengthen to >= {need:.1f} mm, thin the arm, or shallow the hook.")
    if catch == "plate":
        # B's free play toward the barb side: the deflection room behind the arm (at the root —
        # the taper only adds to it). One arm: more than the engagement, so B slides off.
        slop = h + g
        if pair is not None:
            sp = float(pair)
            if sp < 2.0 * (h + g):
                raise SelectionError(
                    f"snap_clip():{_label_context(label)} pair spacing {sp:g} leaves the arms no room to bend toward "
                    f"each other: need >= {2.0 * (h + g):g} (2*(hook + gap)).")
            # Arm faces at y = +-sp/2, barbs out; the -Y arm is the +Y one mirrored.
            arm = Pos(0, sp / 2.0, 0) * arm + Pos(0, -sp / 2.0, 0) * arm.mirror(Plane.XZ)
            catch_cutter = Pos(0, sp / 2.0, 0) * catch_cutter + Pos(0, -sp / 2.0, 0) * catch_cutter.mirror(Plane.XZ)
            slop = g
    else:
        slop = None   # how far the lid can pull off the wall is the box's fit, not the clip's
    spec = Spec("snap_clip", {
        "catch": catch, "ledge_z": ledge_z, "tip_z": L, "barb_h": barb_h, "land": land, "lead_angle": lead,
        "hook": h, "gap": g,
        "catch_t": ct, "standoff": so, "engagement": engagement, "deflection": deflection,
        "strain": strain, "max_strain": eps, "printed": printed, "lateral_slop": slop,
        "pair": None if pair is None else float(pair),
        "root_fillet": rf, "root_width": t + 2.0 * rf, "room_behind": t + max(deflection, rf), **extra,
    })
    return arm, catch_cutter, spec
# ---- components/snaps/twin-leaf-snap.py ----


_TLS_SLOT = 0.6        # slot under the leaf at its root: one clean printed gap
_TLS_BELLY = 0.7       # the bow's outermost point, as a fraction of the leaf (root -> tip centre)
_TLS_CLEAR = 0.3       # the least air left behind the leaf at its largest bend


def _tls_leaf(bump, leaf, recess, length):
    """One bowed leaf: its circular centre line and what bending it ``bump`` at the belly does.

    In (u, v) — u along the face from the root, v out from the recess floor — the centre line is
    a circular arc of radius rho through the root (0, v0) whose highest point, the BELLY, sits at
    u = um = 0.7 * length, v = va, and which comes back toward the face to the tip centre
    (length, vt). v0 = slot + leaf/2 (the root clears the floor by the slot), va = recess + bump -
    leaf/2 (the belly's outside stands ``bump`` proud of the face). The strip is ``leaf`` thick
    along the arc's normal, so EI is constant. A load F at the belly, normal to the face, bends the
    arc between root and belly with M(s) = F*(um - u(s)); by unit load the belly moves
    d = F*J/(EI), J = integral_root^belly (um - u)^2 ds, and the root's outer fibre strains
    M(0)*(leaf/2)/(EI) = d*um*leaf / (2*J). A point Q of the leaf moves
    d * integral_root^min(Q, belly) (um - u)(u_Q - u) ds / J toward the floor: the tail beyond the
    belly swings in further than the belly does. Returns a dict: um, rho, v0, va, vt, rise, drop,
    p0, p1 (the arc's angles at root and tip, 0 = belly), strain, tip_move, clear (least gap left
    between the leaf's underside and the recess floor at that bend; None: no arc)."""
    import math
    um = _TLS_BELLY * length
    v0 = _TLS_SLOT + leaf / 2.0
    va = recess + bump - leaf / 2.0
    rise = va - v0
    if rise <= 0.05 or length <= 0:
        return None
    rho = (um * um + rise * rise) / (2.0 * rise)
    tail = length - um
    if tail >= rho:
        return None
    p0, p1 = -math.asin(um / rho), math.asin(tail / rho)

    def u_at(p):
        return um + rho * math.sin(p)

    def v_at(p):
        return va - rho + rho * math.cos(p)

    n = 160

    def integral(p_end, uq):
        acc = 0.0
        for i in range(n):
            p = p0 + (p_end - p0) * (i + 0.5) / n
            u = u_at(p)
            acc += (um - u) * (uq - u) * rho * (p_end - p0) / n
        return acc

    j = integral(0.0, um)
    strain = bump * um * leaf / (2.0 * j)
    clear, tip_move = 1e9, 0.0
    for k in range(25):
        pq = p0 + (p1 - p0) * k / 24
        move = bump * integral(min(pq, 0.0), u_at(pq)) / j
        clear = min(clear, v_at(pq) - leaf / 2.0 - move)   # the strip's underside (and the round tip's) less its move
        tip_move = move
    return {"um": um, "rho": rho, "v0": v0, "va": va, "vt": v_at(p1), "rise": rise, "drop": va - v_at(p1),
            "p0": p0, "p1": p1, "strain": strain, "tip_move": tip_move, "clear": clear}


def twin_leaf_snap(length, width, height, *, depth=None, leaf=1.0, bump=1.4, spring=3.0, recess=3.0,
                   spring_length=None, fillet=1.0, gap=None, tie=None, max_strain=None, label=None):
    """TWIN LEAF-SPRING SNAP: a solid rectangular block (part A) that presses straight
    down into a rectangular pocket in part B and clicks in on TWO short bowed leaf springs side by
    side along the bottom of ONE long face (+Y); the opposite face (-Y) is plain and bears on the
    pocket wall. The quick, stiff, short-throw version of one long leaf ("6 ways to make snap
    fits", #3): two leaves, mirrored, so the block presses in square instead of being angled in.
    Each leaf is ONE circular arc, ``leaf`` mm thick all along, ``spring`` mm tall, lying in the
    bed plane and BULGING OUTWARD like a bow: rooted on a solid end of the block it arcs out away
    from the face, crests at its BELLY (70% of the way along) ``bump`` proud of the face, and comes
    back toward the face to a small round free tip. The belly is the catch. Nothing touches the
    leaf but its root: the recess is open behind and between the leaves. Both parts print the way
    they are assembled (A on its bottom, B mouth-up), so the leaves bend IN their layers (the
    strong way) and nothing needs support. Returns ``(insert, pocket, spec)`` in ONE frame, SEATED:
      - part B's top face is z=0, its material below. ``pocket`` = the cutter: the pocket
        (length + 2*gap) x (width + 2*gap), long side along X, x centred on the origin, y from
        -width/2 (the plain wall) to width/2 + 2*gap (``spec.pocket_y``), down to ``spec.floor_z``
        (= -depth); a 45° ``spec.mouth`` mm chamfer round its mouth (it cams the leaves in) and,
        along the bottom of the +Y wall only, a GROOVE the bellies spring out into, its top a 45°
        roof (B prints mouth-up with no support). ``safe_cut`` it from B; B must stay solid
        ``spec.wall_room`` mm round the pocket.
      - ``insert`` = part A, the block ``length`` x ``width`` x ``height`` centred on x=0, y=0 (its
        four outer vertical edges rounded ``fillet``), bottom at ``spec.bottom_z`` = floor_z + gap,
        top at ``spec.top_z``. SEATED the leaves have pushed it over onto the plain wall: its -Y
        face lies ON the pocket's -Y wall and all the side clearance (2*gap) is on the leaf side.
        Along the bottom of the +Y face a RECESS ``recess`` deep runs between two solid end STUBS
        (``spec.stub`` mm long), from the bed up to ``spec.band`` = spring + gap, its top cut back
        at 45° to the full face (``spec.chamfer_top`` above A's bottom): no flat ceiling to sag onto
        the leaves. The two leaves grow from the two stubs toward the middle, each leaving its stub
        ``spec.root_slot`` off the recess floor at ``spec.root_angle``° to the face (its outer root
        corner rounded 0.5 mm, the tension side); its centre line is an arc of radius ``spec.radius``
        that climbs ``spec.rise`` to the belly at ``spec.belly_x`` and drops ``spec.drop`` back to
        the round tip at ``spec.tip_x`` (``spec.spring_length`` from the root); ``spec.tip_gap`` mm
        of air between the two tips. ``spec.print_pose * insert`` stands A on the bed (z=0).
    How it works: pushed in (-Z), the mouth chamfer squeezes the bellies in and the plain face
    slides down the plain wall: passing the pocket wall each belly is bent ``spec.deflection`` =
    bump - 2*gap — the preload that presses the block onto the plain wall. At the bottom the
    bellies spring out into the groove. Pulled (+Z), their tops meet the groove's 45° roof
    (``spec.axial_play`` = (gap down to the floor, gap up to the roof)): a firm tug cams them back
    in and it comes out again — a detent, not a lock. Seated, each belly overlaps the wall line by
    ``spec.engagement`` = bump - 2*gap (>= 0.4, one nozzle). The block can be pulled off the plain
    wall by up to ``spec.lateral_slop`` = gap and still be free (and held) in the groove.
    What limits the bend: shove the block off the plain wall and the two stubs — the block's own
    +Y face — meet the pocket wall when each belly has gone in by ``bump``
    (``spec.max_deflection``); the leaf itself never reaches the recess floor (at that bend its
    tail, which swings in further than the belly, ``spec.tip_move`` at the tip, still clears the
    floor by ``spec.clearance`` >= 0.3, else the helper refuses).
    Strain: the strip is constant-thickness, so with the load at the belly (``spec.lever`` = its
    distance from the root along the face) the root strain is d*lever*leaf / (2*J),
    J = integral_root^belly (lever - u)^2 ds along the arc (a straight leaf: 1.5*d*leaf/lever^2):
    ``spec.strain`` at d = bump. Bending runs along the layers: the budget is 2% (PLA, a few
    cycles; ``max_strain`` to set it — PETG takes about half again); over it the helper refuses and
    names the bump, leaf or block length that fits. Short leaves are stiff — that is the point (a
    quick tight grip) — but each halving of the lever quadruples the strain.
    First layer: ``tie`` (mm, default None = off) lays an opt-in sacrificial film under each tip to
    the recess floor so no lone tip can peel up; it props the leaf until you slice it off with a
    blade after printing — leave it off unless the tips lift on your printer.
    ``spec`` (print it): the inputs plus depth, floor_z, bottom_z, top_z, band, chamfer_top, stub,
    spring_length, lever, radius, rise, drop, root_angle, root_slot, clearance, tip_move, tip_gap,
    root_x, belly_x, tip_x, pocket_y, mouth, groove (z0, z1 eave, roof apex z), groove_y (wall line,
    outer wall), groove_x, engagement, min_engagement, deflection, max_deflection, strain,
    max_strain, lateral_slop, axial_play, wall_room, springs, print_pose.
    Refuses: sizes <= 0, a leaf under 0.8 mm (two perimeters), a bump that leaves under one nozzle
    width of catch past the 2*gap side clearance, a recess too shallow to hide the leaf's root
    behind the face or to keep its bent tail off the recess floor, a core under 3 mm, a block too
    short for its leaves, a pocket too shallow for the groove and mouth (or deeper than the block),
    a tie thicker than half the spring, and over-strain.
    """
    import math
    from build123d import Axis, Box, Plane, Polygon, Pos, extrude
    ctx = _label_context(label)
    L, W, H = float(length), float(width), float(height)
    t = float(leaf)
    e = float(bump)
    hs = float(spring)
    r = float(recess)
    f = float(fillet)
    g = PRINT_GAP if gap is None else float(gap)
    if min(L, W, H, t, e, hs, r) <= 0 or f < 0 or g < 0:
        raise SelectionError(f"twin_leaf_snap():{ctx} length, width, height, leaf, bump, spring and recess must be "
                             "> 0 (fillet, gap >= 0).")
    if t < 0.8 - 1e-9:
        raise SelectionError(f"twin_leaf_snap():{ctx} leaf {t:g} is under 0.8 mm (two perimeters): too thin to print.")
    if e - 2.0 * g < 0.4 - 1e-9:
        raise SelectionError(
            f"twin_leaf_snap():{ctx} bump {e:g} leaves {e - 2.0 * g:.2f} mm of belly past the wall line (the block bears "
            f"on the plain wall, so the leaf side has 2 x {g:g} of clearance; need >= 0.4, one nozzle width): "
            f"bump >= {round(2.0 * g + 0.4, 2):g}.")
    if max_strain is not None and float(max_strain) <= 0:
        raise SelectionError(f"twin_leaf_snap():{ctx} max_strain must be > 0 (a fraction: 0.02 = 2%).")
    eps = 0.02 if max_strain is None else float(max_strain)

    s0 = _TLS_SLOT
    rf = 0.5                                  # outer (tension-side) root fillet
    between = 2.0                             # air between the two round tips at the middle
    stub = max(2.0, f + 1.0)
    h = W / 2.0
    if W - r < 3.0 - 1e-9:
        raise SelectionError(
            f"twin_leaf_snap():{ctx} width {W:g} leaves a {W - r:.2f} mm core behind the {r:g} mm recess (need >= 3): "
            f"widen to >= {r + 3.0:g} or shallow the recess.")
    xr = L / 2.0 - stub                       # the stubs' inner faces (the leaves' roots)
    l_max = xr - between / 2.0 - t / 2.0      # root to the centre of the round tip
    ls = l_max if spring_length is None else float(spring_length)
    if spring_length is not None and (ls <= 0 or ls > l_max + 1e-9):
        raise SelectionError(
            f"twin_leaf_snap():{ctx} spring_length {ls:g} must be in (0, {l_max:.2f}]: a {L:g} mm block keeps "
            f"{stub:g} mm stubs at its ends and {between:g} mm between the round tips.")
    l_min = max(6.0 * t, 6.0)
    if ls < l_min - 1e-9:
        raise SelectionError(
            f"twin_leaf_snap():{ctx} a {ls:.2f} mm leaf is too short to bow and bend (need >= {l_min:g}): lengthen the "
            f"block to >= {2.0 * (l_min + stub) + between + t:g}.")

    def root_top(lf):
        """How high the root's outer corner, round included, reaches up the stub's wall (v)."""
        p0 = lf["p0"]
        th = -p0                              # the root's lean off the face
        alpha = math.pi / 2.0 - th            # between the stub's wall and the leaf's outer edge
        return lf["v0"] + (t / 2.0) / math.cos(th) + rf / math.tan(alpha / 2.0)

    def fits(lf):
        return lf is not None and root_top(lf) <= r + 1e-9 and lf["clear"] >= _TLS_CLEAR - 1e-9

    lf = _tls_leaf(e, t, r, ls)
    if not fits(lf):
        rr = math.ceil(r * 10.0) / 10.0
        while rr < W - 3.0 and not (lambda q: q is not None and root_top(q) <= rr + 1e-9 and q["clear"] >= _TLS_CLEAR - 1e-9)(_tls_leaf(e, t, rr, ls)):
            rr = round(rr + 0.1, 2)
        why = ("leaves no room for the bow" if lf is None else
               "puts the leaf's root above the face" if root_top(lf) > r + 1e-9 else
               f"lets the bent leaf's tail swing to {lf['clear']:.2f} mm off the recess floor (need >= {_TLS_CLEAR:g})")
        raise SelectionError(
            f"twin_leaf_snap():{ctx} recess {r:g} {why}: deepen the recess to >= {rr:g}"
            + ("." if rr < W - 3.0 else f" (and widen the block past {rr + 3.0:g})."))
    strain = lf["strain"]
    if strain > eps:
        def ok(q):
            return fits(q) and q["strain"] <= eps
        fixes = []
        b = math.floor(e * 20.0) / 20.0
        while b - 2.0 * g >= 0.4 - 1e-9 and not ok(_tls_leaf(b, t, r, ls)):
            b = round(b - 0.05, 2)
        if b - 2.0 * g >= 0.4 - 1e-9:
            fixes.append(f"shallow the bump to <= {b:g}")
        tt = math.floor(t * 10.0) / 10.0
        while tt >= 0.8 and not ok(_tls_leaf(e, tt, r, ls)):
            tt = round(tt - 0.1, 2)
        if tt >= 0.8:
            fixes.append(f"thin the leaf to <= {tt:g}")
        if spring_length is None:
            grow = 0.5
            while grow < 200.0 and not ok(_tls_leaf(e, t, r, ls + grow / 2.0)):
                grow += 0.5
            fixes.append(f"lengthen the block to >= {L + grow:g}")
        else:
            need = ls
            while need <= l_max and not ok(_tls_leaf(e, t, r, need)):
                need = round(need + 0.1, 2)
            if need <= l_max:
                fixes.append(f"lengthen the leaves to spring_length >= {need:g}")
        raise SelectionError(
            f"twin_leaf_snap():{ctx} bending each leaf {e:g} mm at its belly (its bump: the block's face is the stop) "
            f"strains its {lf['um']:.1f} mm lever {100 * strain:.1f}% at the root (limit {100 * eps:g}%, printed flat): "
            f"it cracks. Fix: {', or '.join(fixes) if fixes else 'a longer block'}.")
    if tie is None or float(tie) <= 0:
        tz = 0.0
    else:
        tz = float(tie)
        if tz < 0.1 or tz > hs / 2.0:
            raise SelectionError(f"twin_leaf_snap():{ctx} tie {tz:g} must be one or two layers (0.1 .. {hs / 2.0:g} mm), "
                                 "or None for no tie.")

    band = hs + g                             # recess height: the leaf plus a gap under the chamfer
    chamfer_top = band + r
    catch = e - 2.0 * g                       # how far a seated belly reaches past the wall line
    mouth = round(catch + 0.4, 2)
    apex = g + hs + catch                     # floor to the groove roof's apex at the wall line
    min_depth = apex + 0.8 + mouth
    dp = max(min_depth, H - 3.0) if depth is None else float(depth)
    if dp < min_depth - 1e-9 or dp > H + 1e-9:
        raise SelectionError(
            f"twin_leaf_snap():{ctx} depth {dp:g} must be {min_depth:.2f} .. {H:g}: the groove (to {apex:.2f} above the "
            f"floor), 0.8 mm of wall and the {mouth:g} mm mouth must fit, and the block must reach the top.")
    if chamfer_top > H - 1.0 + 1e-9:
        raise SelectionError(f"twin_leaf_snap():{ctx} height {H:g} is too low for the {chamfer_top:.2f} mm spring band "
                             f"and its chamfer: height >= {chamfer_top + 1.0:g}.")

    # ---- part A, built standing on z=0 (its print pose), moved down to seat at the end ----
    insert = Pos(0, 0, H / 2.0) * Box(L, W, H)
    if f > 0:
        insert = safe_fillet(insert, insert.edges().filter_by(Axis.Z), f, label="twin_leaf_snap block corners")
    # The recess along +Y: YZ profile out from the recess floor, its top a 45° chamfer up to the face.
    prof = [(h - r, -1.0), (h + 1.0, -1.0), (h + 1.0, band + r + 1.0), (h - r, band)]
    cutter = Pos(-xr, 0, 0) * extrude(Plane.YZ * Polygon(_tls_ccw(prof), align=None), amount=2.0 * xr, dir=(1, 0, 0))
    insert = safe_cut(insert, cutter, label="twin_leaf_snap recess")

    # One leaf in (u, v): u along the face from the root toward the middle, v out from the recess
    # floor. Centre line: the circle (um + rho*sin p, va - rho + rho*cos p), p0 (root) .. p1 (tip),
    # outward normal (sin p, cos p); the strip t thick along it, a half-round tip on its end.
    um, rho, va, p0, p1 = lf["um"], lf["rho"], lf["va"], lf["p0"], lf["p1"]

    def c(p):
        return um + rho * math.sin(p), va - rho + rho * math.cos(p)

    def off(p, k):
        cu, cv = c(p)
        return cu + k * math.sin(p), cv + k * math.cos(p)

    n = 40
    ps = [p0 + (p1 - p0) * i / n for i in range(n + 1)]
    # Root: the outer edge meets the stub's wall (u=0) at q; a concave round of radius rf joins them.
    th = -p0
    dvec = (math.cos(p0), -math.sin(p0))      # the arc's tangent at the root (up and along)
    q = (0.0, lf["v0"] + (t / 2.0) / math.cos(th))
    alpha = math.pi / 2.0 - th
    a_t = rf / math.tan(alpha / 2.0)
    wpt = (0.0, q[1] + a_t)                   # where the round leaves the wall
    tpt = (q[0] + a_t * dvec[0], q[1] + a_t * dvec[1])   # where it lands on the leaf
    bis = (dvec[0], 1.0 + dvec[1])
    bl = math.hypot(bis[0], bis[1])
    cen = (q[0] + bis[0] / bl * rf / math.sin(alpha / 2.0), q[1] + bis[1] / bl * rf / math.sin(alpha / 2.0))
    a_w = math.atan2(wpt[1] - cen[1], wpt[0] - cen[0])
    a_l = math.atan2(tpt[1] - cen[1], tpt[0] - cen[0])
    while a_l > a_w:
        a_l -= 2.0 * math.pi
    if a_w - a_l > math.pi:                   # take the short way round, the side facing the corner
        a_l += 2.0 * math.pi
    fil = [(cen[0] + rf * math.cos(a_w + (a_l - a_w) * k / 8.0), cen[1] + rf * math.sin(a_w + (a_l - a_w) * k / 8.0))
           for k in range(9)]
    outer = [off(p, t / 2.0) for p in ps]
    outer = [pt for pt in outer if pt[0] > tpt[0] + 0.05]
    inner = [off(p, -t / 2.0) for p in ps]
    tu, tv = c(p1)
    a_out = math.atan2(math.cos(p1), math.sin(p1))
    cap = [(tu + (t / 2.0) * math.cos(a_out - math.pi * k / 12.0), tv + (t / 2.0) * math.sin(a_out - math.pi * k / 12.0))
           for k in range(1, 12)]
    root_in = (inner[0][0] - 0.8 * dvec[0], inner[0][1] - 0.8 * dvec[1])   # buried in the stub
    leaf_uv = [(-0.6, wpt[1])] + fil + outer + cap + list(reversed(inner)) + [root_in, (-0.6, root_in[1])]

    def v_centre(u):
        return va - rho + rho * math.cos(math.asin((u - um) / rho))

    tie_uv = [(ls - 1.0, -0.5), (ls, -0.5), (ls, tv), (ls - 1.0, v_centre(ls - 1.0))]

    def place(uv, sx):
        return [(sx * (xr - u), h - r + v) for u, v in uv]

    for sx in (1.0, -1.0):
        body = extrude(Polygon(_tls_ccw(place(leaf_uv, sx)), align=None), amount=hs, dir=(0, 0, 1))
        insert = safe_union(insert, body, label="twin_leaf_snap leaf")
        if tz > 0:
            film = extrude(Polygon(_tls_ccw(place(tie_uv, sx)), align=None), amount=tz, dir=(0, 0, 1))
            insert = safe_union(insert, film, label="twin_leaf_snap tie")
    tip_x = xr - ls

    # ---- seat it: B's top at z=0, floor at -depth, A's bottom gap above the floor ----
    floor_z = -dp
    bottom_z = floor_z + g
    insert = Pos(0, 0, bottom_z) * insert

    # ---- part B's cutter: pocket (plain wall flush with A's -Y face), mouth chamfer, +Y groove ----
    px = L / 2.0 + g
    y0, y1 = -h, h + 2.0 * g
    pocket = Pos(0, (y0 + y1) / 2.0, (floor_z + 1.0) / 2.0) * Box(2.0 * px, y1 - y0, 1.0 - floor_z)
    mx, ma, mb = px + mouth, y0 - mouth, y1 + mouth
    lip = extrude(Polygon([(-mx, ma), (mx, ma), (mx, mb), (-mx, mb)], align=None), amount=mouth,
                  dir=(0, 0, -1), taper=45.0)
    pocket = pocket + lip + Pos(0, (ma + mb) / 2.0, 0.5) * Box(2.0 * mx, mb - ma, 1.0)
    y_out = h + e + g                         # gap outside the seated bellies
    z_eave = bottom_z + hs                    # so the roof stands gap over each belly's outermost point
    prof = [(0.0, floor_z), (y_out, floor_z), (y_out, z_eave), (y1, z_eave + (y_out - y1)), (0.0, z_eave + (y_out - y1))]
    pocket = pocket + Pos(-xr, 0, 0) * extrude(Plane.YZ * Polygon(_tls_ccw(prof), align=None), amount=2.0 * xr,
                                              dir=(1, 0, 0))

    spec = Spec("twin_leaf_snap", {
        "length": L, "width": W, "height": H, "depth": dp, "leaf": t, "bump": e, "spring": hs, "recess": r,
        "fillet": f, "gap": g, "tie": tz if tz > 0 else None, "springs": 2,
        "floor_z": floor_z, "bottom_z": bottom_z, "top_z": bottom_z + H, "band": band, "chamfer_top": chamfer_top,
        "stub": stub, "spring_length": ls, "lever": um, "radius": rho, "rise": lf["rise"], "drop": lf["drop"],
        "root_angle": math.degrees(th), "root_slot": s0, "clearance": lf["clear"], "tip_move": lf["tip_move"],
        "tip_gap": 2.0 * tip_x - t, "root_x": xr, "belly_x": xr - um, "tip_x": tip_x, "pocket_y": (y0, y1),
        "mouth": mouth, "groove": (floor_z, z_eave, z_eave + (y_out - y1)), "groove_y": (y1, y_out),
        "groove_x": (-xr, xr), "engagement": catch, "min_engagement": catch, "deflection": catch,
        "max_deflection": e, "strain": strain, "max_strain": eps, "lateral_slop": g, "axial_play": (g, g),
        "wall_room": round(max(e - g, mouth) + 1.6, 2), "print_pose": Pos(0, 0, -bottom_z),
    })
    return insert, pocket, spec


def _tls_ccw(pts):
    """The polygon wound counter-clockwise in its own plane (positive shoelace area)."""
    a = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    return list(pts) if a > 0 else list(reversed(pts))
# ---- runtime.py ----


import json
import sys
from pathlib import Path

from build123d import Compound


# --------------------------------------------------------------------------- #
# Referenced models — refs/<slug>/ mounts, read-only geometry from the user's  #
# other models. The platform materializes each declared reference's built      #
# preview.brep + metadata.json under refs/<slug>/ and keeps them tracking the  #
# source model LIVE; ref_model() is the only supported way to consume them.    #
# --------------------------------------------------------------------------- #


def _is_ref_slug(slug: str) -> bool:
    if not (1 <= len(slug) <= 48):
        return False
    if not ("a" <= slug[0] <= "z"):
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" or c == "_" for c in slug)


def _refs_project_root() -> Path:
    """The folder of the model.py being run, else the working directory: what imports/ and refs/ are relative to."""
    frame = sys._getframe(1)
    while frame is not None:
        file = frame.f_globals.get("__file__")
        if file and Path(str(file)).name == "model.py":
            return Path(file).resolve().parent
        frame = frame.f_back
    return Path.cwd()


def _load_ref(slug: str, caller: str):
    """The mounted shape + parsed metadata for refs/<slug>/, with actionable errors."""
    slug = str(slug)
    if not _is_ref_slug(slug):
        raise SelectionError(
            f"{caller}({slug!r}): a reference slug is a lowercase identifier "
            "([a-z][a-z0-9_]*) — pass the slug shown in the model's references, not a "
            "model name or path."
        )
    root = _refs_project_root()
    refs_dir = root / "refs"
    ref_dir = refs_dir / slug
    if not (ref_dir / "preview.brep").is_file():
        available = (
            sorted(p.name for p in refs_dir.iterdir() if (p / "preview.brep").is_file())
            if refs_dir.is_dir()
            else []
        )
        if available:
            hint = f" Mounted references: {', '.join(available)}."
        else:
            hint = (
                " No references are mounted — they are declared in assembly.json 'refs' "
                "(via the editor or the add_model_reference tool), and the source model "
                "must have been built at least once."
            )
        raise SelectionError(
            f"{caller}({slug!r}): no mounted geometry at refs/{slug}/preview.brep."
            + hint
            + " If the reference was JUST added, it materializes on the next tool call — retry."
        )
    from build123d import import_brep

    shape = import_brep(str(ref_dir / "preview.brep"))
    meta: dict = {}
    meta_path = ref_dir / "metadata.json"
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text())
            if isinstance(loaded, dict):
                meta = loaded
        except (OSError, ValueError):
            meta = {}
    return shape, meta


def _ref_solids_by_body(shape, meta: dict):
    """{body name: [solids]} via the metadata order map, or None when unmapped.

    The source build writes ``assembly_mesh_solid_bodies`` = one body name per solid in
    the exact order the solids sit in the world compound (a body whose geom is several
    disjoint solids repeats), so a positional zip reconstructs the grouping — the same
    order contract the motion preview relies on."""
    solids = list(shape.solids())
    names = meta.get("assembly_mesh_solid_bodies")
    if not isinstance(names, list) or len(names) != len(solids) or not solids:
        return None
    by_body: dict = {}
    for name, solid in zip(names, solids):
        by_body.setdefault(str(name), []).append(solid)
    return by_body


def ref_model(slug: str, *, body: str = None):
    """Load a referenced model (a refs/<slug>/ mount) as read-only geometry — for
    MEASURING and cutting mating features, not for assembling.

    The build already composes every mounted reference into the assembly as its
    own rigid body named ``<slug>`` (declared and posed in assembly.json
    ``refs``, which the user configures in the editor) — do NOT also add the
    returned geometry to ``result``/``assembly()`` or the reference renders
    twice. Use this accessor to measure against the reference or to cut mating
    features into YOUR bodies. ``ref_model("gearbox")`` returns the WHOLE
    referenced model as one shape in its as-built world frame (apply the ref
    body's pos/quat to compare world positions); ``ref_model("gearbox",
    body="output_shaft")`` returns just that source body's placed solid. The
    referenced model itself can NOT be edited from here — its files under
    refs/<slug>/ track the source model live; to change the geometry, edit the
    source model in its own project.

    Example (bolt holes in the base matching a referenced motor's pattern)::

        motor = ref_model("motor")
        bores = motor.faces().filter_by(GeomType.CYLINDER)   # measure its bolt bores
        for f in bores:
            base = safe_cut(base, Pos(f.center().X, f.center().Y, 0) *
                            Cylinder(1.6, BASE_H), label="motor bolt hole")

    ``body=`` needs the source's body map (an assembly built by this platform);
    for a single-part reference just use the whole-model form. Body names:
    ``ref_bodies(slug)``.
    """
    shape, meta = _load_ref(slug, "ref_model")
    if body is None:
        return shape
    by_body = _ref_solids_by_body(shape, meta)
    if by_body is None:
        raise SelectionError(
            f"ref_model({slug!r}, body={body!r}): this reference has no per-body map "
            "(single-part source, or its metadata is missing/mismatched) — use "
            f"ref_model({slug!r}) to get the whole model."
        )
    solids = by_body.get(str(body))
    if not solids:
        raise SelectionError(
            f"ref_model({slug!r}, body={body!r}): no body named {body!r}. "
            f"Available bodies: {', '.join(sorted(by_body))}."
        )
    return solids[0] if len(solids) == 1 else Compound(children=solids)


def ref_bodies(slug: str) -> list:
    """Body names available in a referenced model, for ``ref_model(slug, body=...)``.
    Empty list when the reference has no per-body map (single-part source)."""
    shape, meta = _load_ref(slug, "ref_bodies")
    by_body = _ref_solids_by_body(shape, meta)
    return sorted(by_body) if by_body else []


def import_cad(path: str):
    """Load an uploaded CAD file (STEP or BREP) as this model's geometry.

    ``path`` resolves relative to the project root — the platform's import flow stores
    the uploaded original under ``imports/<file>`` and scaffolds
    ``model = Model(bodies=[Body("<file>", geometry=import_cad("imports/<file>"))])``.
    STEP (.step/.stp) and BREP (.brep/.brp)
    are true B-rep solids, so the returned shape carries real faces and edges: face
    selection, ``safe_fillet``/``safe_chamfer``, booleans and refs all work on it
    exactly like a natively-built part.

    A multi-solid file comes back as a Compound of every solid — use it as one Body's
    geometry, or split it with ``.solids()`` into one named ``Body`` per solid.
    """
    p = Path(str(path))
    if not p.is_absolute():
        p = _refs_project_root() / p
    suffix = p.suffix.lower()
    # A STEP may arrive as its converted BREP alone (imports/<file>.step.brep, which
    # build123d's import_step loads in its place) — the browser kernel is not sent both.
    converted = suffix in (".step", ".stp") and Path(str(p) + ".brep").is_file()
    if not p.is_file() and not converted:
        raise SelectionError(
            f"import_cad({path!r}): no file at {p}. The uploaded original mounts under "
            "imports/ on build — re-import the file if it has gone missing."
        )
    if suffix in (".step", ".stp"):
        from build123d import import_step

        shape = import_step(str(p))
    elif suffix in (".brep", ".brp"):
        from build123d import import_brep

        shape = import_brep(str(p))
    else:
        raise SelectionError(
            f"import_cad({path!r}): unsupported extension {suffix!r} "
            "(expected .step / .stp / .brep / .brp)."
        )
    if _solid_count(shape) == 0:
        raise SelectionError(
            f"import_cad({path!r}): imported with no solids — the file may be empty or "
            "surface-only (this importer handles solid B-rep geometry, not meshes)."
        )
    return shape


def scad_part(path: str):
    """An OpenSCAD part of this project, as one solid: ``scad_part("parts/arm.scad")``.

    ``path`` is a .scad file of the project, as a plain string literal: the platform renders that file with OpenSCAD
    before the build (its own ``include``/``use`` resolve as OpenSCAD resolves them) and converts it into exact
    geometry, so what comes back is a real B-rep — faces and edges to select, fillet and cut, like a part built here.
    Its faces trace back to the .scad lines that made them. Place it with ``Pos``/``Rot`` and give it a ``Body``; the
    .scad stays the part's source: change the part there, not here. A part OpenSCAD can only give as facets (a
    ``minkowski()``, an ``import()`` of a mesh) arrives as a mesh solid, and the build says so — selecting its edges
    is then unreliable. Parameters are the file's own top-level values; nothing is passed in.
    """
    if not isinstance(path, str) or not path.lower().endswith(".scad"):
        raise ValueError(f"scad_part({path!r}): name a .scad file of the project, e.g. scad_part(\"parts/arm.scad\")")
    shape = __f3d_scad_part__(path)
    if shape is None:
        raise SelectionError(f"scad_part({path!r}): OpenSCAD renders nothing from it — the part is empty")
    return shape


def mesh_bounds(path: str):
    """Axis-aligned bounds of an uploaded mesh (STL or 3MF, or a generated GLB) under ``imports/``.

    A 3MF is read as what its build places, in mm (every item, components and their transforms).

    Returns ``(lo, hi)`` — two ``[x, y, z]`` lists in the FILE's own coordinates, so
    ``hi[0] - lo[0]`` is its X size. A ``MeshRef`` places the mesh by the centre of this
    box: ``pos=(0, 0, (hi[2] - lo[2]) / 2)`` stands it on the ground at the origin.
    Reads the triangles only — nothing enters the kernel, so it is cheap at any size.
    """
    from cadkit._stock import mesh_bounds as _host_mesh_bounds

    lo, hi = _host_mesh_bounds(str(path))
    return lo, hi


def mesh_section(path: str, z=None, tol=0.05):
    """The closed outline(s) where the plane Z = ``z`` cuts an uploaded mesh under ``imports/``.

    Returns a list of closed ``Wire`` objects in ``Plane.XY`` (the file's X/Y, at that z),
    LARGEST AREA FIRST — ``mesh_section(path)[0]`` is the outer perimeter; later entries are
    islands or holes. ``z`` defaults to the mesh's mid-height (``mesh_bounds``); ``tol`` is
    how far the simplified outline may stray from the triangles, in mm (``0`` keeps every
    crossing point). The section is exact for a part that is flat through that height —
    a puzzle, a plate, a lid — and the right profile to build AROUND the mesh:

        outline = mesh_section("imports/puzzle.stl")[0]
        pocket = offset(make_face(outline), amount=1.0)   # 1 mm clearance all round
        tray = extrude(offset(make_face(outline), amount=3.0), amount=5.0) - extrude(pocket, amount=5.0)

    The wires sit at Z = 0 in the file's X/Y frame; if the MeshRef that shows the mesh is
    moved, move what you build from the section the same way.
    """
    from build123d import Polyline
    from cadkit._stock import mesh_section_loops

    loops = mesh_section_loops(str(path), z, tol)
    return [Polyline([(x, y) for x, y in loop], close=True) for loop in loops]


def mesh_deviation(shape, path: str):
    """How far a solid lies from an uploaded mesh under ``imports/`` — the check for a solid made FROM that mesh.

    ``shape`` is the solid (a Part / Solid / Compound, or a ``Body``); ``path`` is the mesh it was converted from, e.g.
    the STL ``convert_mesh`` turned into a STEP. Both are measured in the FILE's coordinates — the converted STEP keeps
    them, so check the solid before moving it. Returns a dict, distances in mm:

        d = mesh_deviation(part, "imports/bracket.stl")
        d["mesh_to_solid"]   # the mesh's points to the solid's surface: a face fitted off the part, a hole or a
                             # boss of the mesh that the solid lacks
        d["solid_to_mesh"]   # the solid's surface to the mesh: a face bulging past the part, a feature the solid
                             # has and the mesh has not
        d["worst"]           # up to 6 places, farthest first: {"at": [x, y, z], "distance", "of": "mesh" | "solid"}
        d["resolution"]      # the solid is measured through a tessellation this fine: nothing is better than it
        d["mesh_flaws"]      # only when there is one: a pinhole or a spike of the mesh under 0.05 mm across that
                             # reads past the rebuild line — a mesh writer's flaw, not a feature of the part.
                             # {"at", "distance"} each; they are in none of the numbers above
        d["mesh_scale"]      # only when it is not 1: an STL has no unit, and one under a unit across beside a solid
                             # many times its size is read as metres, its numbers times this

    Each way is ``{"max", "mean", "at", "vertex_max", "samples", "every"}``: ``at`` is where ``max`` is; ``every`` is 1
    when every triangle was measured and n when every n-th was (past 200 000 triangles).

    Reading a curved face: a mesh is flat chords, so even an exactly right round reads ``max`` of about the mesh's
    chord sag (r·(1 − cos(half a facet's angle))) both ways. ``mesh_to_solid["vertex_max"]`` is the mesh's own
    vertices alone, which lie ON the designed surface: near 0 (within ``resolution``) there says the surface is the
    right one; a wrong radius or a shifted axis shows in it.
    """
    from cadkit._stock import mesh_deviation_raw

    geometry = getattr(shape, "geometry", shape)
    if isinstance(geometry, (list, tuple)):
        geometry = Compound(children=list(geometry))
    resolution, to_solid, to_mesh, worst, *rest = mesh_deviation_raw(geometry, str(path))
    flaws = rest[0] if rest else []
    scale = rest[1] if len(rest) > 1 else 1

    def side(s):
        return {"max": s[0], "mean": s[1], "at": list(s[4]), "vertex_max": s[5], "samples": int(s[2]), "every": int(s[3])}

    return {
        "resolution": resolution,
        "mesh_to_solid": side(to_solid),
        "solid_to_mesh": side(to_mesh),
        "worst": [{"at": [w[0], w[1], w[2]], "distance": w[3], "of": "mesh" if w[4] == 0 else "solid"} for w in worst],
        **({"mesh_flaws": [{"at": [u[0], u[1], u[2]], "distance": u[3]} for u in flaws]} if flaws else {}),
        **({"mesh_scale": scale} if scale != 1 else {}),
    }


class Mesh:
    """A triangle mesh as a body's geometry: an uploaded STL / 3MF / GLB (``import_mesh``) and what booleans with
    solids made of it (``mesh_cut`` / ``mesh_union`` / ``mesh_intersect``). It stays triangles: no B-rep faces to
    select, fillet or write to STEP. Show it as a body, ``Body("part", geometry=mesh)``; its numbers are the FILE's
    own coordinates, the ones ``mesh_bounds`` / ``mesh_section`` report.

    ``mesh - tool``, ``mesh + tool`` and ``mesh & tool`` are ``mesh_cut`` / ``mesh_union`` / ``mesh_intersect``."""

    def __init__(self, handle, label):
        self._h = handle
        self._label = label

    def moved(self, loc):
        """The mesh moved by a ``Location`` (``Pos(...)``, ``Rot(...)``, ``Pos(...) * Rot(...)``)."""
        from cadkit._stock import mesh_transform

        return Mesh(mesh_transform(self._h, loc, 1.0), self._label)

    def scaled(self, factor):
        """The mesh scaled about the origin: one factor (``scaled(1000)`` for a file written in metres), or one per axis,
        ``scaled((1, 1, 0.8))`` — 80 % of its height."""
        from cadkit._stock import mesh_transform

        if isinstance(factor, (list, tuple)):
            return Mesh(mesh_transform(self._h, None, [float(f) for f in factor]), self._label)
        return Mesh(mesh_transform(self._h, None, float(factor)), self._label)

    def mirror(self, about=None):
        """The mesh reflected about a plane, as build123d's ``mirror``: ``mirror(Plane.YZ)`` mirrors X (the default),
        ``Plane.XZ`` Y, ``Plane.XY`` Z; a plane moved off the origin (``Plane.YZ.offset(20)``) mirrors about itself."""
        from build123d import Plane
        from cadkit._stock import mesh_mirror

        return Mesh(mesh_mirror(self._h, Plane.YZ if about is None else about), self._label)

    def bounds(self):
        """``(lo, hi)``: two ``[x, y, z]`` lists, the mesh's axis-aligned bounds."""
        from cadkit._stock import mesh_info

        lo, hi, _count = mesh_info(self._h)
        return lo, hi

    @property
    def volume(self):
        """The material the triangles enclose, mm³ (a closed mesh; an open one encloses nothing and reads a number
        that is not a volume)."""
        from cadkit._stock import mesh_measure

        return mesh_measure(self._h)[0]

    @property
    def area(self):
        """The triangles' surface area, mm²."""
        from cadkit._stock import mesh_measure

        return mesh_measure(self._h)[1]

    def __sub__(self, other):
        return mesh_cut(self, other)

    def __add__(self, other):
        return mesh_union(self, other)

    def __and__(self, other):
        return mesh_intersect(self, other)

    def __repr__(self):
        from cadkit._stock import mesh_info

        lo, hi, count = mesh_info(self._h)
        size = " x ".join(f"{h - l:.4g}" for l, h in zip(lo, hi))
        return f"Mesh({self._label}, {count} triangles, {size} mm)"


def import_mesh(path: str):
    """An uploaded mesh under ``imports/`` (STL, 3MF — what its build places, in mm — or a GLB) as a ``Mesh``, in the
    file's own coordinates. A body shows it as it is; booleans with solids edit it as triangles:

        part = import_mesh("imports/bracket.stl")
        hole = Pos(12, 0, 0) * Cylinder(3, 40)
        part = mesh_cut(part, hole)                         # or part - hole
        model = Model(bodies=[Body("bracket", geometry=part)])

    Booleans need a closed mesh (every edge shared by two triangles); an open one shows as it is and refuses them.
    """
    from cadkit._stock import mesh_load

    path = str(path)
    return Mesh(mesh_load(path), path)


def _from_manifold(value):
    hook = globals().get("__f3d_mf_mesh__")
    handle = None if hook is None else hook(value)
    return value if handle is None else Mesh(handle, "manifold")


def to_manifold(shape, tolerance=None):
    """A solid or a Mesh as a ``manifold3d.Manifold`` — the way from build123d geometry (or an upload) into
    ``manifold3d``'s own operations (``warp_batch``, ``hull``, ``split``, a ``level_set`` blended in …):

        import manifold3d as m3d
        base = to_manifold(Box(40, 40, 10))                    # a solid, as triangles
        scan = to_manifold(import_mesh("imports/scan.stl"))    # an upload, as it is
        part = (base + m3d.Manifold.sphere(12)).warp_batch(bulge)
        model = Model(bodies=[Body("part", geometry=part)])    # a Manifold is a body's geometry, as a Mesh is

    ``shape`` is a Part / Solid / Compound, a ``Body``, or a ``Mesh`` (which has to be closed). A solid's curved faces
    become flat triangles no farther than ``tolerance`` mm from the surface (default: 1/2000 of the part's size).
    The way back needs no call: ``Body(..., geometry=manifold)`` shows a Manifold, and ``mesh_cut`` / ``mesh_union`` /
    ``mesh_intersect`` take one wherever they take a Mesh. What comes back stays triangles — no B-rep faces to select
    or fillet, nothing for a STEP — so keep what must be exact in build123d and cut it into the sculpt last.
    """
    hook = globals().get("__f3d_to_manifold__")
    if hook is None:
        raise SelectionError("to_manifold(): this engine has no manifold3d")
    geometry = getattr(shape, "geometry", shape) if isinstance(shape, Body) else shape
    geometry = _from_cadquery(geometry)
    if isinstance(geometry, (list, tuple)):
        geometry = Compound(children=list(geometry))
    if tolerance is not None and (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not tolerance > 0):
        raise SelectionError(f"to_manifold(): tolerance is a length in mm, above 0; got {tolerance!r}")
    return hook(geometry._h if isinstance(geometry, Mesh) else geometry, tolerance)


def _mesh_operands(op, mesh, tools):
    mesh = _from_manifold(mesh)
    if not isinstance(mesh, Mesh):
        raise SelectionError(f"{op}(mesh, ...): the first argument is a Mesh (import_mesh(...)) or a manifold3d Manifold; got {mesh!r}")
    flat = []
    for tool in tools:
        if isinstance(tool, (list, tuple)):
            flat.extend(tool)
        else:
            flat.append(tool)
    if not flat:
        raise SelectionError(f"{op}(mesh, tool, ...): name at least one tool — a solid (Part / Solid / Compound), a Mesh or a Manifold")
    return mesh, flat


def _mesh_boolean(op, kind, mesh, tools):
    from cadkit._stock import mesh_boolean

    mesh, flat = _mesh_operands(op, mesh, tools)
    h = mesh._h
    for tool in flat:
        tool = getattr(tool, "geometry", tool) if isinstance(tool, Body) else tool
        tool = _from_manifold(tool)
        h = mesh_boolean(kind, h, tool._h if isinstance(tool, Mesh) else tool)
    return Mesh(h, mesh._label)


def mesh_cut(mesh, *tools):
    """``mesh`` minus each tool, on the triangles: a hole, a slot, a pocket, engraved text. A tool is a solid (Part /
    Solid / Compound, any build123d shape) or another Mesh; solids are tessellated finely for the cut. A
    ``manifold3d.Manifold`` stands wherever a Mesh does. → Mesh."""
    return _mesh_boolean("mesh_cut", "cut", mesh, tools)


def mesh_union(mesh, *tools):
    """``mesh`` joined with each tool, on the triangles: a boss, a plug, a tab, raised text. → Mesh."""
    return _mesh_boolean("mesh_union", "union", mesh, tools)


def mesh_intersect(mesh, *tools):
    """What ``mesh`` and each tool share: keep one side of a cut (intersect with a box), trim to an outline. → Mesh."""
    return _mesh_boolean("mesh_intersect", "intersect", mesh, tools)

# ---- project.py ----


_MATE_KINDS = ("planar", "cylindrical", "conical", "circular", "point")
_CONNECTOR_FITS = ("press", "snug", "running", "loose", "sliding")
_POLARITIES = ("move-to-ref", "ref-to-move")
_DRIVE_MODES = ("spin", "hold", "sweep")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _opt_str(value, label):
    """`value` as a non-empty string, or None passed through."""
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise SelectionError(f"{label}: expected a non-empty string; got {value!r}")
    return value


def _range2(value, label):
    """`value` as a JSON-safe [min, max] float pair with min <= max."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise SelectionError(f"{label}: expected a (min, max) pair; got {value!r}")
    lo = _num(value[0], label)
    hi = _num(value[1], label)
    if lo > hi:
        raise SelectionError(f"{label}: min must be <= max; got ({lo}, {hi})")
    return [lo, hi]


def _enum_str(value, allowed, label):
    """`value` as one of the `allowed` strings, with the choices in the error."""
    if not isinstance(value, str) or value not in allowed:
        raise SelectionError(f"{label}: expected one of {list(allowed)}; got {value!r}")
    return value


def _declaring_model_line():
    """The outermost model.py frame's line on the current call stack, or None (a body made outside model.py)."""
    import sys

    frame = sys._getframe(1)
    line = None
    while frame is not None:
        if frame.f_code.co_filename == "model.py":
            line = frame.f_lineno
        frame = frame.f_back
    return line


class PrintSettings(dict):
    """`Body(..., print_settings=...)` spelled as a call: the same optional keys as the dict."""

    def __init__(self, walls=None, infill=None, supports=None):
        given = {"walls": walls, "infill": infill, "supports": supports}
        super().__init__({key: value for key, value in given.items() if value is not None})


def _print_settings(value, label):
    """`value` checked, as a plain dict of the fields it sets — None when it sets none."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise SelectionError(
            f'{label}: expected a dict like {{"walls": 3, "infill": 40, "supports": True}}; got {value!r}'
        )
    unknown = [key for key in value if key not in ("walls", "infill", "supports")]
    if unknown:
        raise SelectionError(f"{label}: unknown setting {unknown[0]!r} — it takes walls, infill and supports")
    out = {}
    walls = value.get("walls")
    if walls is not None:
        if isinstance(walls, bool) or not isinstance(walls, int) or not 1 <= walls <= 20:
            raise SelectionError(f"{label}: walls is a whole number of wall loops, 1 to 20; got {walls!r}")
        out["walls"] = walls
    infill = value.get("infill")
    if infill is not None:
        if isinstance(infill, bool) or not isinstance(infill, (int, float)) or not 0 <= infill <= 100:
            raise SelectionError(f"{label}: infill is a percentage as a number, 0 to 100; got {infill!r}")
        out["infill"] = infill
    supports = value.get("supports")
    if supports is not None:
        if not isinstance(supports, bool):
            raise SelectionError(f"{label}: supports is True or False; got {supports!r}")
        out["supports"] = supports
    return out or None


class Body:
    """One named rigid body of the model: stable identity + geometry + authored
    feature selectors (RFC §4.1).

    - `name`: unique, stable body name — any non-empty string except quotes,
      backslashes and tabs/newlines. Spaces and non-ASCII are fine; it is a
      display/scene name, not a file path. Sketch and feature IDS are stricter
      (ASCII slugs) because they get re-parsed out of source.
    - `geometry`: ONE Shape/Part/Compound or a list/tuple/ShapeList of them
      (`_flatten_solids` semantics — a multi-solid list stays one body).
    - `features`: optional ``{feature_name: <finished selector query>}`` dict
      of authored selectors — ``selector.faces().where(Q.normal("+z")).one()``
      style, always ending in .one()/.all()/.take(n). A resolved Face here is
      exactly the fingerprint-shaped mistake this API removes.
    - `appearance`: optional design-default ``Appearance(...)``. The managed
      Assembly.appearance mapping contains only editor/user overrides.
    - `purchased`: marks a BOUGHT part (a bearing, an extrusion, a T-nut, a
      brass insert, a screw) rather than a printed one — the BOM line as a
      string (``purchased=spec.part`` from a catalog helper, or your own
      "M3x10 ISO 7380 button-head screw"), or ``True`` to list it under the
      body name. Printed bodies leave it unset. It changes no geometry: it
      lands in the model IR and the scene so viewers and the catalog can tell
      what to buy from what to print.
    - `print_group`: bodies printed TOGETHER as one object in several colours
      (a base and the flush inlay text / logo bodies cut into it): the same
      string on each. They stay one object with N coloured parts in the 3MF
      (a slicer keeps their XYZ locked instead of dropping each to the bed),
      one unit on the print plate, one shared side down in the print check.
      Same rules as a body name (no quotes, backslashes, tabs/newlines);
      never on a `purchased` body. Unset = printed on its own.
    - `print_settings`: the slicer settings this part should be printed with,
      ``{"walls": 3, "infill": 40, "supports": True}`` (every key optional:
      walls 1-20 loops, infill 0-100 %, supports on / off). Written into the
      3MF for Bambu Studio / OrcaSlicer / PrusaSlicer; it changes no geometry.
      Bodies of one `print_group` print as one object with the strongest of
      theirs. Never on a `purchased` body.

    The flattened solids land in `self._solids` (extract-model reads them);
    feature uniqueness inside the body is inherent to the dict literal.
    `self.geometry` reads back ONE measurable shape (the solid, or a Compound
    of them) — POST-`*_feature`: deferred features run in the TS build after
    exec, and the geometry stage writes their result back onto this body
    before any probe code runs. So `body.geometry.volume` is the finished part
    and matches what `rebuild` reports.

    Two limits on that. An intermediate local (`plate = extrude(...)`) is NOT
    rewritten — it stays the value its own expression produced, so measure the
    body, not the variable that fed it. And the write-back is body-local and
    pre-connector: assembly transforms and connector geometry land later still.

    The declarations are SEALED once `__init__` returns (`__setattr__`): the
    body is its constructor arguments plus the typed `*_feature` operations
    appended to `_feature_ops`, and the source-derivation layers (outline,
    body split, step edit) read exactly those. A late `body.geometry = …`
    never reached the build — `_solids` kept the authored shape while probes
    read the new one — so it raises instead of silently dropping the cut.
    """

    _SEALED_ATTRS = (
        "name", "geometry", "features", "appearance", "purchased", "print_group", "print_settings",
        "_solids", "_mesh", "_feature_ops", "_feature_shapes",
    )
    _sealed = False

    def __init__(self, name, geometry=None, features=None, appearance=None, purchased=None, print_group=None, print_settings=None):
        if not _is_body_name(name):
            raise SelectionError(
                f"Body(): body name {name!r} must be a non-empty string. Spaces and non-ASCII "
                "are fine; quotes, backslashes and tabs/newlines are not."
            )
        if geometry is None:
            raise SelectionError(
                f"Body({name!r}): geometry is required — pass a Shape/Compound or a non-empty list of solids."
            )
        self.name = name
        geometry = _from_cadquery(geometry)
        # FeatureGeometry is a deferred wrapper around the base shape. Keep the
        # ordered declarations beside the flattened solids; extraction turns
        # these JSON-safe dictionaries into FeatureOperationIR.
        self._feature_ops = []
        # Non-JSON geometry a feature carries (a pocket's footprint sketch),
        # feature id -> Shape; extract-model reads it beside `_feature_ops`.
        self._feature_shapes = {}
        if isinstance(geometry, FeatureGeometry):
            self._feature_ops = list(geometry._operations)
            self._feature_shapes.update(geometry._shapes)
            geometry = geometry._base
        elif isinstance(geometry, (list, tuple)):
            for item in geometry:
                if isinstance(item, FeatureGeometry):
                    self._feature_ops.extend(item._operations)
                    self._feature_shapes.update(item._shapes)
        seen_feature_ids = set()
        for operation in self._feature_ops:
            operation_id = operation.get("id") if isinstance(operation, dict) else None
            if operation_id in seen_feature_ids:
                raise SelectionError(f"Body({name!r}): duplicate geometry feature id {operation_id!r}")
            seen_feature_ids.add(operation_id)
        geometry = _from_manifold(geometry)
        if isinstance(geometry, Mesh):
            from cadkit._stock import mesh_as_solid

            solid = mesh_as_solid(geometry._h)
            if solid is not None:
                geometry = solid
        self._mesh = geometry if isinstance(geometry, Mesh) else None
        if self._mesh is not None and self._feature_ops:
            raise SelectionError(f"Body({name!r}): a Mesh takes no pocket_feature — edit it with mesh_cut / mesh_union")
        self._solids = [] if self._mesh is not None else _flatten_solids(geometry, name, caller=f"Body({name!r})")
        self.geometry = self._mesh if self._mesh is not None else (
            self._solids[0] if len(self._solids) == 1 else Compound(self._solids))
        if features is None:
            features = {}
        if not isinstance(features, dict):
            raise SelectionError(
                f"Body({name!r}): features must be a dict of {{feature_name: selector query}}; got {features!r}"
            )
        for fname, query in features.items():
            if not isinstance(fname, str) or not fname:
                raise SelectionError(
                    f"Body({name!r}): feature names must be non-empty strings; got {fname!r}"
                )
            if not isinstance(query, SelectQuery):
                if isinstance(query, SelectorChain):
                    raise SelectionError(
                        f"Body({name!r}): feature {fname!r} is an unfinished selector chain — "
                        "declare how it is consumed: end it with .one(), .all(), or .take(n)."
                    )
                if isinstance(query, GeometrySelect):
                    raise SelectionError(
                        f"Body({name!r}): feature {fname!r} is bound to a body — features are "
                        "body-local; use selector.faces()... (no selector.on()) inside Body(features=...)."
                    )
                if _is_geometry(query):
                    raise SelectionError(
                        f"Body({name!r}): feature {fname!r} is resolved geometry — pass a selector "
                        "query instead: selector.faces().where(Q.normal('+z')).one(), "
                        "selector.faces().where(Q.surface('cylinder')).where(Q.radius(3)).all(), ..."
                    )
                raise SelectionError(
                    f"Body({name!r}): feature {fname!r} must be a finished selector query "
                    f"(selector.faces()....one()/.all()/.take(n)); got {query!r}"
                )
        self.features = features
        if appearance is not None and not isinstance(appearance, Appearance):
            raise SelectionError(
                f"Body({name!r}): appearance must be an Appearance(...); got {appearance!r}"
            )
        self.appearance = appearance
        if purchased is True:
            purchased = name
        elif purchased is False:
            purchased = None
        if purchased is not None and (not isinstance(purchased, str) or not purchased.strip()):
            raise SelectionError(
                f"Body({name!r}): purchased must be the part's BOM line as a string "
                f"(purchased=spec.part, or \"M3x10 ISO 7380 screw\") or True; got {purchased!r}"
            )
        self.purchased = purchased.strip() if purchased is not None else None
        print_group = _opt_str(print_group, f"Body({name!r}).print_group")
        if print_group is not None and not _is_body_name(print_group):
            raise SelectionError(
                f"Body({name!r}): print_group {print_group!r} must be a non-empty name. Spaces and non-ASCII "
                "are fine; quotes, backslashes and tabs/newlines are not."
            )
        if print_group is not None and self.purchased is not None:
            raise SelectionError(
                f"Body({name!r}): a purchased part is bought, not printed — it cannot be in print_group {print_group!r}"
            )
        self.print_group = print_group.strip() if print_group is not None else None
        self.print_settings = _print_settings(print_settings, f"Body({name!r}).print_settings")
        if self.print_settings is not None and self.purchased is not None:
            raise SelectionError(f"Body({name!r}): a purchased part is bought, not printed — it takes no print_settings")
        self._decl_line = _declaring_model_line()
        self._sealed = True

    def __setattr__(self, name, value):
        if self._sealed and name in Body._SEALED_ATTRS:
            if name in ("geometry", "_solids"):
                raise SelectionError(
                    f"Body({self.name!r}).geometry cannot be reassigned after the Body is built — the "
                    "build reads the geometry passed to Body(geometry=...), so a later assignment would "
                    "be dropped. Finish the shape first, then pass it: `shape = safe_cut(shape, cutter)` "
                    f"... `Body({self.name!r}, geometry=shape)`. Holes, fillets and shells go on the "
                    "shape too, before Body(...): safe_cut(...) / safe_fillet(...) / safe_shell(...)."
                )
            if name.startswith("_"):
                raise SelectionError(
                    f"Body({self.name!r}).{name} is internal and cannot be reassigned — finish the shape "
                    "first (safe_cut / safe_fillet / safe_shell), then pass it as Body(..., geometry=shape)."
                )
            raise SelectionError(
                f"Body({self.name!r}).{name} cannot be reassigned after the Body is built — declare it "
                f"in the constructor: Body({self.name!r}, ..., {name}=...)."
            )
        super().__setattr__(name, value)

    def __repr__(self):
        return f"Body({self.name!r}, solids={len(self._solids)}, features={list(self.features)!r})"

    _GEOMETRY_ATTRS = (
        "bounding_box", "volume", "area", "center", "faces", "edges", "vertices",
        "solids", "wires", "moved", "located", "rotate", "translate", "scale",
        "is_valid", "wrapped", "clean", "mirror",
    )

    def __getattr__(self, name):
        if name in Body._GEOMETRY_ATTRS:
            raise AttributeError(
                f"'Body' has no '{name}' — a Body is identity + declarations; the measurable shape is "
                f"`body.geometry`. Write `body.geometry.{name}` (e.g. "
                "`model.bodies[0].geometry.bounding_box()`). For whole-model numbers use measure.*: "
                "measure.span(model, 'Z')."
            )
        raise AttributeError(f"'Body' object has no attribute {name!r}")


class Sketch:
    """A first-class 2D sketch: a
    stable id + a planar area + optional construction curves, registered on the
    Model INDEPENDENTLY of any body.

    - `id`: unique, stable sketch id matching ``[A-Za-z0-9_.-]+`` (the sketch's
      project-wide identity — a feature refers back to it by this id).
    - `geometry`: the sketch AREA — a build123d planar Face / Sketch, typically
      a ``BuildSketch`` result's ``.sketch``. This is the whole area a region
      selects a cell from; there is no privileged profile.
    - `curves`: optional list of source-authored construction ``Line`` s that
      divide the area into cells. ``region(seed=...)`` splits by exactly these.

    The key Phase ② inversion: a sketch owns only its curves. WHICH cell to keep
    and HOW deep to extrude are properties of the *feature* that consumes the
    sketch (see ``region(seed=...)``, called on the extrude side), so one sketch
    can feed several features that each pick their own cell. The Sketch stores
    only JSON-inert geometry handles + the id, so extract-model can walk it into
    ModelIR.sketches like it walks Body._solids.
    """

    def __init__(self, id=None, geometry=None, curves=None, plane="XY"):
        if not isinstance(id, str) or not _is_body_label(id):
            raise SelectionError(
                f"Sketch(): sketch id {id!r} must be a non-empty string matching [A-Za-z0-9_.-]+."
            )
        if not _is_geometry(geometry):
            raise SelectionError(
                f"Sketch({id!r}): geometry is required — pass a planar sketch area "
                "(a BuildSketch result's .sketch, or a Face)."
            )
        named_plane = isinstance(plane, str) and plane in ("XY", "XZ", "YZ")
        frame_plane = isinstance(plane, dict) and all(k in plane for k in ("origin", "normal", "xDir"))
        if frame_plane:
            for key in ("origin", "normal", "xDir"):
                value = plane[key]
                if not isinstance(value, (list, tuple)) or len(value) != 3 or any(
                    isinstance(n, bool) or not isinstance(n, (int, float)) for n in value
                ):
                    frame_plane = False
                    break
        if not named_plane and not frame_plane:
            raise SelectionError(
                f"Sketch({id!r}): plane must be 'XY'/'XZ'/'YZ' or a frame dict "
                "with finite origin/normal/xDir 3-vectors."
            )
        if curves is None:
            curves = []
        if not isinstance(curves, (list, tuple)):
            raise SelectionError(
                f"Sketch({id!r}): curves must be a list of construction Lines; got {curves!r}"
            )
        for curve in curves:
            if not _is_geometry(curve):
                raise SelectionError(
                    f"Sketch({id!r}): every curve must be a source-authored Line; got {curve!r}"
                )
        self.id = id
        self.geometry = geometry
        self.curves = list(curves)
        # The base plane this sketch is authored on. extract-model reads it to
        # project the kernel's world-3D arrangement cells into the plane-local 2D
        # frame; region() forwards it to the sketch_region bridge for the pick.
        self.plane = plane

    def region(self, seed=None, region_id=None):
        """Split this sketch's area by its curves and keep the unique cell that
        contains `seed` (an interior point in sketch-plane mm). Returns the
        selected cell Face, ready for ``extrude(...)``.

        The seed lives on the CONSUMING feature, not on the sketch — different
        features pass different seeds to keep different cells of the same sketch.
        `region_id` defaults to the sketch id (fine when one feature consumes the
        sketch); pass an explicit id when one sketch feeds several regions so each
        keeps a stable identity. Delegates to the ``sketch_region`` kernel bridge,
        which fails closed if the seed no longer lands in exactly one cell.
        """
        from cadkit._stock import sketch_region
        rid = region_id if region_id is not None else self.id
        return sketch_region(self.geometry, self.curves, seed=seed, region_id=rid, sketch_id=self.id, plane=self.plane)

    def __repr__(self):
        return f"Sketch(id={self.id!r}, curves={len(self.curves)})"


class Model:
    """The model.py entry value: the ordered list of named bodies (RFC §4.1),
    plus the first-class sketches (Phase ②) they may consume.

    Body names must be unique across the model — they are the project-wide
    stable identity every transform/appearance/selector keys on. Sketch ids form
    a separate id space (a sketch is not a scene body) and are likewise unique;
    a feature refers back to a sketch by ``model.sketch(id)``.
    """

    def __init__(self, bodies=None, sketches=None):
        # An empty body list is a valid "blank" model — a sketch-first starting
        # point the UI builds up (the first extrude adds the first body). Build,
        # scene and viewer all treat zero geometry as an empty (not failed) scene.
        if bodies is None:
            bodies = []
        if not isinstance(bodies, (list, tuple)):
            raise SelectionError(
                "Model(bodies=[...]): pass a list of Body(...) values."
            )
        seen = set()
        for b in bodies:
            if not isinstance(b, Body):
                raise SelectionError(
                    f"Model(): every entry must be a Body(...); got {b!r}. "
                    "Wrap raw geometry as Body(name, geometry=...)."
                )
            if b.name in seen:
                raise SelectionError(
                    f"Model(): duplicate body name {b.name!r}; each body needs a unique name."
                )
            seen.add(b.name)
        self.bodies = list(bodies)
        self.sketches = []
        if sketches is None:
            sketches = []
        if not isinstance(sketches, (list, tuple)):
            raise SelectionError(
                f"Model(sketches=[...]): expected a list of Sketch(...) values; got {sketches!r}"
            )
        for sk in sketches:
            self.add_sketch(sk)

    def __getattr__(self, name):
        """Near-misses a check author writes, answered with where the thing is.

        `model.geometry` is the one that keeps happening: geometry belongs to a
        BODY (a model is a list of them), and the bare "'Model' object has no
        attribute 'geometry'" reads as "the model is broken" rather than "look
        one level down". Only reached when the normal lookup missed.
        """
        if name == "geometry":
            raise AttributeError(
                "'Model' has no 'geometry' — geometry belongs to each Body. Use "
                "model.bodies[0].geometry (or sum(b.geometry.volume for b in model.bodies) for the "
                "whole model's volume). measure.* takes the model itself: measure.span(model, 'Z')."
            )
        raise AttributeError(f"'Model' object has no attribute {name!r}")

    def body_names(self):
        """The body names, in declaration order."""
        return [b.name for b in self.bodies]

    def sketch_ids(self):
        """The registered sketch ids, in declaration order."""
        return [sk.id for sk in self.sketches]

    def add_sketch(self, sketch):
        """Register one more first-class Sketch on the model, after construction.

        The UI sketch tool emits ``model.add_sketch(Sketch("s1", geometry=...))``
        right after ``model = Model(...)`` (and BEFORE any body that consumes it),
        the sketch-block half of the two managed blocks. Extraction reads the live
        ``self.sketches`` list at the end of the build, so a sketch registered here
        appears in ModelIR.sketches even when NO body extrudes it. Validates
        eagerly (Sketch type + unique id) so a bad append fails here with an
        actionable message instead of deep in extraction. Returns ``self``.
        """
        if not isinstance(sketch, Sketch):
            raise SelectionError(
                f"Model.add_sketch(): expected a Sketch(...); got {sketch!r}."
            )
        if sketch.id in set(self.sketch_ids()):
            raise SelectionError(
                f"Model.add_sketch(): duplicate sketch id {sketch.id!r}; each sketch needs a unique id."
            )
        self.sketches.append(sketch)
        return self

    def sketch(self, id):
        """Look up a registered Sketch by id, or fail closed.

        A feature block reads ``model.sketch("s1").region(seed=...)``; a missing
        id means a dangling cross-block reference (the sketch block was deleted or
        never emitted), which must break the build with an actionable message
        rather than silently producing no geometry.
        """
        for sk in self.sketches:
            if sk.id == id:
                return sk
        raise SelectionError(
            f"Model.sketch({id!r}): no sketch with that id is registered "
            f"(known sketches: {self.sketch_ids()!r}). Register it with model.add_sketch(Sketch({id!r}, ...))."
        )

    def body(self, name):
        """Look up a declared Body by name, or fail closed.

        The canvas feature tools emit ``pocket_feature(model.body("part"), ...)``
        whenever the source has no ``part = Body("part", ...)`` assignment to
        name — a body built inline inside ``Model(bodies=[...])``, in a loop, or
        assigned from a raw geometry expression (``part = base.fuse(...)``).
        ``pocket_feature`` only mutates in place when handed a Body, so
        the UI needs a reference expression that works for EVERY body in the
        model, not just the ones that happen to have their own assignment.
        A missing name means the recorded feature outlived its body, which must
        break the build with an actionable message rather than silently
        producing no geometry.
        """
        for b in self.bodies:
            if b.name == name:
                return b
        raise SelectionError(
            f"Model.body({name!r}): no body with that name is declared "
            f"(known bodies: {self.body_names()!r})."
        )

    def add_body(self, body):
        """Append one more Body to the model, after construction.

        The UI sketch tool emits ``model.add_body(Body("...", geometry=...))``
        right after ``model = Model(...)`` to register a freshly sketched solid
        as a new body — the base-plane sketch case, which (unlike the
        selector-anchored ``*_feature`` helpers) creates a body rather than
        editing one. Extraction reads the live ``self.bodies`` list at the end
        of the build, so a post-construction append is picked up exactly like an
        in-place ``*_feature(body, ...)``. Validates eagerly (Body type + unique
        name) so a bad append fails here with an actionable message instead of
        deep in extraction. Returns ``self`` for chaining.
        """
        if not isinstance(body, Body):
            raise SelectionError(
                f"Model.add_body(): expected a Body(...); got {body!r}. "
                "Wrap raw geometry as Body(name, geometry=...)."
            )
        if body.name in set(self.body_names()):
            raise SelectionError(
                f"Model.add_body(): duplicate body name {body.name!r}; each body needs a unique name."
            )
        self.bodies.append(body)
        return self

    def __repr__(self):
        return f"Model(bodies={self.body_names()!r})"


class Transform:
    """A body rest pose: position + optional rotation.

    Rotation is EITHER `quat=(w, x, y, z)` OR `euler=(rx, ry, rz)`, never both. Fields are stored
    raw; the engine normalizes euler→quat at extraction, so hand-written
    degrees survive verbatim in the source file.
    """

    def __init__(self, pos=(0, 0, 0), quat=None, euler=None):
        self.pos = _point3(pos, "Transform(pos)")
        if quat is not None and euler is not None:
            raise SelectionError("Transform(): pass quat OR euler, not both.")
        if quat is not None:
            if not isinstance(quat, (tuple, list)) or len(quat) != 4:
                raise SelectionError(f"Transform(quat): expected (w, x, y, z); got {quat!r}")
            quat = [_num(c, "Transform(quat)") for c in quat]
            if quat[0] == 0.0 and quat[1] == 0.0 and quat[2] == 0.0 and quat[3] == 0.0:
                raise SelectionError("Transform(quat): the zero quaternion is not a rotation.")
        self.quat = quat
        if euler is not None:
            euler = _point3(euler, "Transform(euler)")
        self.euler = euler

    def __repr__(self):
        rot = f", quat={self.quat!r}" if self.quat is not None else (f", euler={self.euler!r}" if self.euler is not None else "")
        return f"Transform(pos={self.pos!r}{rot})"


class Appearance:
    """Body appearance: optional '#rrggbb' color and/or a viewer material
    preset name."""

    def __init__(self, color=None, material=None):
        if color is not None:
            ok = (
                isinstance(color, str)
                and len(color) == 7
                and color[0] == "#"
                and all(c in _HEX_DIGITS for c in color[1:])
            )
            if not ok:
                raise SelectionError(
                    f"Appearance(color): expected '#rrggbb' (6 hex digits); got {color!r}"
                )
            color = color.lower()
        self.color = color
        self.material = _opt_str(material, "Appearance(material)")

    def __repr__(self):
        return f"Appearance(color={self.color!r}, material={self.material!r})"


class Hinge:
    """A hinge (revolute) joint declaration on a connection.

    `range` is (min, max) degrees. `axis`/`pos` (body-local, move side) may be
    omitted when the mate geometry pins them (cylindrical/circular mates:
    the bore axis); a planar mate cannot derive them, so the build reports a
    diagnostic asking for an explicit axis. `drive` is 'spin' | 'hold' |
    'sweep' with `speed` in deg/s.
    """

    def __init__(self, range=None, axis=None, pos=None, drive=None, speed=None):
        if range is None:
            raise SelectionError("Hinge(range=(min_deg, max_deg)): range is required.")
        data = {"type": "hinge", "range": _range2(range, "Hinge(range)")}
        if axis is not None:
            data["axis"] = _direction3(axis, "Hinge(axis)")
        if pos is not None:
            data["pos"] = _point3(pos, "Hinge(pos)")
        if drive is not None:
            data["drive"] = _enum_str(drive, _DRIVE_MODES, "Hinge(drive)")
        if speed is not None:
            data["speed"] = _num(speed, "Hinge(speed)")
        self._data = data

    def __repr__(self):
        return f"Hinge({self._data!r})"


class Slider:
    """A slider (prismatic) joint declaration on a connection. `travel` is (min, max) mm along the derived/explicit axis.
    `drive="sweep"` plays it back and forth across `travel` in the preview at
    `speed` mm/s (default 20); without a drive it is travel freedom only — the
    preview shows it at rest. 'spin' is a hinge's: a slide has no full turn."""

    def __init__(self, travel=None, axis=None, pos=None, drive=None, speed=None):
        if travel is None:
            raise SelectionError("Slider(travel=(min_mm, max_mm)): travel is required.")
        data = {"type": "slider", "travel": _range2(travel, "Slider(travel)")}
        if axis is not None:
            data["axis"] = _direction3(axis, "Slider(axis)")
        if pos is not None:
            data["pos"] = _point3(pos, "Slider(pos)")
        if drive is not None:
            data["drive"] = _enum_str(drive, ("hold", "sweep"), "Slider(drive)")
        if speed is not None:
            data["speed"] = _num(speed, "Slider(speed)")
        self._data = data

    def __repr__(self):
        return f"Slider({self._data!r})"


def _connector_data(type_, label, polarity, fit, gap, diameter=None, length=None,
                    width=None, height=None, neck_length=None):
    data = {
        "type": type_,
        "polarity": _enum_str(polarity, _POLARITIES, f"{label}(polarity)"),
    }
    if fit is not None:
        data["fit"] = _enum_str(fit, _CONNECTOR_FITS, f"{label}(fit)")
    if gap is not None:
        data["gapMm"] = _num(gap, f"{label}(gap)")
    size = {}
    if diameter is not None:
        size["diameterMm"] = _positive(diameter, f"{label}(diameter)")
    if length is not None:
        size["lengthMm"] = _positive(length, f"{label}(length)")
    if width is not None:
        size["widthMm"] = _positive(width, f"{label}(width)")
    if height is not None:
        size["heightMm"] = _positive(height, f"{label}(height)")
    if neck_length is not None:
        size["neckLengthMm"] = _positive(neck_length, f"{label}(neck_length)")
    data["size"] = size
    return data


def _positive(value, label):
    """`value` as a strictly positive float (connector dimensions)."""
    v = _num(value, label)
    if v <= 0:
        raise SelectionError(f"{label}: must be > 0; got {value!r}")
    return v


def _positive_int(value, label, *, minimum=1):
    """`value` as an integer >= `minimum` (pattern copy counts). Rejects floats
    with a fractional part so a pattern count is never silently truncated."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SelectionError(f"{label}: must be an integer; got {value!r}")
    if isinstance(value, float) and not value.is_integer():
        raise SelectionError(f"{label}: must be a whole number; got {value!r}")
    v = int(value)
    if v < minimum:
        raise SelectionError(f"{label}: must be >= {minimum}; got {value!r}")
    return v


class _Connector:
    """Marker base for the connector declarations below — `mate(connector=...)`
    accepts any subclass; each stores its ConnectorIR dict in `_data`."""


class Pin(_Connector):
    """A printed pivot pin + bore pair across a connection: the polarity side
    grows the pin, the other side gets the matching bore (fit-compensated).
    Sized by `diameter` (mm) and optional `length`; `fit`/`gap` control the
    printed clearance (`gap` in mm overrides the `fit` preset)."""

    def __init__(self, diameter=None, length=None, fit="running", gap=None, polarity="move-to-ref"):
        if diameter is None:
            raise SelectionError("Pin(diameter=mm): diameter is required.")
        self._data = _connector_data("pin", "Pin", polarity, fit, gap, diameter=diameter, length=length)

    def __repr__(self):
        return f"Pin({self._data!r})"


class Peg(_Connector):
    """A locating peg + socket pair across a connection (registration, not
    rotation — default fit 'snug'). Same field semantics as Pin."""

    def __init__(self, diameter=None, length=None, fit="snug", gap=None, polarity="move-to-ref"):
        if diameter is None:
            raise SelectionError("Peg(diameter=mm): diameter is required.")
        self._data = _connector_data("peg", "Peg", polarity, fit, gap, diameter=diameter, length=length)

    def __repr__(self):
        return f"Peg({self._data!r})"


class Dovetail(_Connector):
    """A sliding dovetail rail + groove pair across a connection: `width` is
    the rail's narrow face, `height` its depth, optional `length` along the
    slide direction; `gap` (mm) overrides the printed clearance."""

    def __init__(self, width=None, height=None, length=None, gap=None, polarity="move-to-ref"):
        if width is None or height is None:
            raise SelectionError("Dovetail(width=mm, height=mm): width and height are required.")
        self._data = _connector_data("dovetail", "Dovetail", polarity, None, gap,
                                     length=length, width=width, height=height)

    def __repr__(self):
        return f"Dovetail({self._data!r})"


class SnapPin(_Connector):
    """A snap-fit pin (slotted head that clicks into its bore) across a
    connection. Sized by `diameter`; with no `length` the pin runs through the
    female body's wall along the mate axis, its lip seated at the far face
    (`length` overrides, and a pin too short to bend in is refused). `gap` (mm)
    overrides the printed clearance."""

    def __init__(self, diameter=None, length=None, gap=None, polarity="move-to-ref"):
        if diameter is None:
            raise SelectionError("SnapPin(diameter=mm): diameter is required.")
        self._data = _connector_data("snap_pin", "SnapPin", polarity, None, gap,
                                     diameter=diameter, length=length)

    def __repr__(self):
        return f"SnapPin({self._data!r})"


class Ball(_Connector):
    """A ball-and-socket stud across a connection: `diameter` is the ball,
    `neck_length` the stud below it; `gap` (mm) overrides the printed
    clearance."""

    def __init__(self, diameter=None, neck_length=None, gap=None, polarity="move-to-ref"):
        if diameter is None:
            raise SelectionError("Ball(diameter=mm): diameter is required.")
        self._data = _connector_data("ball", "Ball", polarity, None, gap,
                                     diameter=diameter, neck_length=neck_length)

    def __repr__(self):
        return f"Ball({self._data!r})"


class GeometrySelect:
    """A persisted geometry reference: body name + finished selector query. Produced by finishing a bound chain —
    ``selector.on("lid").feature("bottom").one()`` — and kept as a class (not
    a bare dict) so `mate()` can reject shape-typos with a clear error."""

    def __init__(self, body, query):
        if not isinstance(body, str) or not body:
            raise SelectionError(f"GeometrySelect: body must be a non-empty body-name string; got {body!r}")
        if not isinstance(query, SelectQuery):
            raise SelectionError(f"GeometrySelect: query must be a finished selector query; got {query!r}")
        self.body = body
        self.query = query

    def __repr__(self):
        return f"selector.on({self.body!r})<{self.query._data!r}>"


class Connection:
    """One mate declaration — construct via `mate()`.

    `id` may be None until `Assembly(...)` assigns the canonical
    ``conn-<move.body>``; every other field is validated by `mate()`.
    """

    def __init__(self, move, ref, kind, flip, spin, joint, connector, id, enabled):
        self.move = move
        self.ref = ref
        self.kind = kind
        self.flip = flip
        self.spin = spin
        self.joint = joint
        self.connector = connector
        self.id = id
        self.enabled = enabled

    def __repr__(self):
        return f"mate(id={self.id!r}, move={self.move!r}, ref={self.ref!r}, kind={self.kind!r})"


def mate(move=None, ref=None, kind="planar", flip=False, spin=0.0, joint=None,
         connector=None, id=None, enabled=True):
    """Declare a connection between two geometry selections (RFC §6.1).

    - `move` / `ref`: bound selector queries — ``selector.on("lid").feature("bottom").one()``
      — the move side is re-posed onto the ref side by the constraint solver.
    - `kind`: 'planar' | 'cylindrical' | 'conical' | 'circular' | 'point'
      (the solver's mate vocabulary).
    - `flip`: reverse the solver's default direction for ANY kind. planar: the
      faces' normals are opposed by default (materials on opposite sides), flipped
      = aligned. cylindrical / circular / conical: the default is whichever sign
      turns the move body LESS from its authored rest orientation, flipped = the
      other sign — so a lid authored upright that must seat upside down on a
      circular mate needs `flip=True` (built upright it would "rotate less" by
      staying upright, and land through the box).
    - A 180° turn has no shortest arc; the solver turns about the Y axis for a
      ±Z mate direction, which mirrors the move body
      in X. Hand-posing with `Rot(X=180)` mirrors it in Y instead. Symmetric parts
      cannot tell the difference; an asymmetric lid can — add `spin=180` and mirror
      the two anchor points in y (Y-turn + 180° spin = `Rot(X=180)`, verified exact),
      or pose it by hand with the helper's `spec.seat`. Swapping +X / -X anchors
      only moves the translation, never the mirror.
    - Where a planar / cylindrical side anchors: the entity's centroid, unless the
      query ends in `.nearest((x, y, z))` — then that point (body-local) is the
      anchor. A rim ring with one notch cut into it has a centroid that drifted
      toward the far side; anchor it with `.nearest(...)` or mate on circles.
    - `spin`: axial spin about the mate direction, degrees. The default keeps the
      authored spin, which is what keeps a `thread_pair` meshed.
    - `joint`: optional `Hinge(...)` / `Slider(...)` motion declaration.
    - `connector`: optional printed connector (`Pin`/`Peg`/`Dovetail`/
      `SnapPin`/`Ball`) generated across the interface in the same build.
    - `id`: stable connection id; omitted → `Assembly` assigns
      ``conn-<move.body>`` (one connection per move body).
    - `enabled`: keep the declaration but skip solving when False.
    """
    if isinstance(move, SelectorChain) or isinstance(ref, SelectorChain):
        raise SelectionError(
            "mate(move=..., ref=...): a side is an unfinished selector chain — "
            "end it with .one() or .take(1) so the pick is explicit."
        )
    if not isinstance(move, GeometrySelect) or not isinstance(ref, GeometrySelect):
        raise SelectionError(
            "mate(move=..., ref=...): both sides must be bound selector queries "
            f"(selector.on(\"body\").feature(\"name\").one(), ...); got move={move!r}, ref={ref!r}."
        )
    kind = _enum_str(kind, _MATE_KINDS, "mate(kind)")
    if not isinstance(flip, bool):
        raise SelectionError(f"mate(flip): expected True/False; got {flip!r}")
    spin = _num(spin, "mate(spin)")
    if joint is not None and not isinstance(joint, (Hinge, Slider)):
        raise SelectionError(f"mate(joint): expected Hinge(...) or Slider(...); got {joint!r}")
    if connector is not None and not isinstance(connector, _Connector):
        raise SelectionError(
            f"mate(connector): expected Pin/Peg/Dovetail/SnapPin/Ball; got {connector!r}"
        )
    id = _opt_str(id, "mate(id)")
    if not isinstance(enabled, bool):
        raise SelectionError(f"mate(enabled): expected True/False; got {enabled!r}")
    return Connection(move, ref, kind, flip, spin, joint, connector, id, enabled)


class Reference:
    """A cross-model reference mount: another model
    (id or share slug) placed into this assembly at `transform`."""

    def __init__(self, model=None, transform=None):
        if not isinstance(model, str) or not model:
            raise SelectionError(f"Reference(model): expected a model id / share slug string; got {model!r}")
        self.model = model
        if transform is None:
            transform = Transform()
        if not isinstance(transform, Transform):
            raise SelectionError(f"Reference(transform): expected a Transform; got {transform!r}")
        self.transform = transform

    def __repr__(self):
        return f"Reference(model={self.model!r}, transform={self.transform!r})"


class MeshRef:
    """A native mesh body: a project-relative mesh
    file (e.g. 'imports/bracket.stl', or a .3mf — what its build places, in mm)
    placed at `transform`."""

    def __init__(self, file=None, transform=None, appearance=None):
        if not isinstance(file, str) or not file:
            raise SelectionError(f"MeshRef(file): expected a project-relative mesh path string; got {file!r}")
        self.file = file
        if transform is None:
            transform = Transform()
        if not isinstance(transform, Transform):
            raise SelectionError(f"MeshRef(transform): expected a Transform; got {transform!r}")
        self.transform = transform
        if appearance is not None and not isinstance(appearance, Appearance):
            raise SelectionError(f"MeshRef(appearance): expected an Appearance; got {appearance!r}")
        self.appearance = appearance

    def __repr__(self):
        return f"MeshRef(file={self.file!r})"


class Assembly:
    """The managed model.py assembly entry value (RFC §4.2): rest transforms, appearance,
    connections, references and mesh refs over a `Model`'s bodies.

    Validation is eager and name-domain aware: `transforms` / `appearance`
    keys must name a model body, a reference slug, or a mesh-ref name; the
    three name domains must not collide (they share the scene namespace).
    Connections get their canonical ``conn-<move.body>`` id assigned here
    when omitted; duplicate ids — including two id-less mates moving the same
    body — are rejected (one connection per move body, the upsert key).
    """

    def __init__(self, model=None, transforms=None, appearance=None, connections=None,
                 references=None, mesh_refs=None):
        if not isinstance(model, Model):
            raise SelectionError(
                "Assembly(model=...): model must be the Model declared earlier in model.py."
            )
        self.model = model
        body_names = set(model.body_names())

        references = {} if references is None else references
        if not isinstance(references, dict):
            raise SelectionError(f"Assembly(references): expected {{slug: Reference}}; got {references!r}")
        for slug, ref in references.items():
            if not isinstance(slug, str) or not _is_ref_slug(slug):
                raise SelectionError(
                    f"Assembly(references): slug {slug!r} must match [a-z][a-z0-9_]* (1..48 chars)."
                )
            if not isinstance(ref, Reference):
                raise SelectionError(f"Assembly(references): {slug!r} must map to a Reference(...); got {ref!r}")
        self.references = references

        mesh_refs = {} if mesh_refs is None else mesh_refs
        if not isinstance(mesh_refs, dict):
            raise SelectionError(f"Assembly(mesh_refs): expected {{name: MeshRef}}; got {mesh_refs!r}")
        for mname, mref in mesh_refs.items():
            if not _is_body_name(mname):
                raise SelectionError(
                    f"Assembly(mesh_refs): name {mname!r} must be a non-empty string without "
                    "quotes, backslashes or tabs/newlines (it becomes a scene body name)."
                )
            if not isinstance(mref, MeshRef):
                raise SelectionError(f"Assembly(mesh_refs): {mname!r} must map to a MeshRef(...); got {mref!r}")
        self.mesh_refs = mesh_refs

        # The three name domains share the scene namespace — a collision would
        # make transforms/appearance keys ambiguous, so reject it here.
        known = set(body_names)
        for slug in references:
            if slug in known:
                raise SelectionError(
                    f"Assembly(): reference slug {slug!r} collides with a body name; rename the reference."
                )
            known.add(slug)
        for mname in mesh_refs:
            if mname in known:
                raise SelectionError(
                    f"Assembly(): mesh ref name {mname!r} collides with a body/reference name; rename it."
                )
            known.add(mname)

        transforms = {} if transforms is None else transforms
        if not isinstance(transforms, dict):
            raise SelectionError(f"Assembly(transforms): expected {{body: Transform}}; got {transforms!r}")
        for bname, t in transforms.items():
            if bname not in known:
                raise SelectionError(
                    f"Assembly(transforms): {bname!r} is not a body of the model "
                    f"(bodies: {sorted(body_names)}), a reference slug, or a mesh ref name."
                )
            if not isinstance(t, Transform):
                raise SelectionError(f"Assembly(transforms): {bname!r} must map to a Transform(...); got {t!r}")
        self.transforms = transforms

        appearance = {} if appearance is None else appearance
        if not isinstance(appearance, dict):
            raise SelectionError(f"Assembly(appearance): expected {{body: Appearance}}; got {appearance!r}")
        for bname, a in appearance.items():
            if bname not in known:
                raise SelectionError(
                    f"Assembly(appearance): {bname!r} is not a body of the model "
                    f"(bodies: {sorted(body_names)}), a reference slug, or a mesh ref name."
                )
            if not isinstance(a, Appearance):
                raise SelectionError(f"Assembly(appearance): {bname!r} must map to an Appearance(...); got {a!r}")
        self.appearance = appearance

        connections = [] if connections is None else connections
        if not isinstance(connections, (list, tuple)):
            raise SelectionError(f"Assembly(connections): expected a list of mate(...) values; got {connections!r}")
        seen_ids = set()
        for c in connections:
            if not isinstance(c, Connection):
                raise SelectionError(
                    f"Assembly(connections): every entry must come from mate(...); got {c!r}"
                )
            cid = c.id if c.id is not None else f"conn-{c.move.body}"
            if cid in seen_ids:
                raise SelectionError(
                    f"Assembly(connections): duplicate connection id {cid!r} — one connection per move "
                    "body (or give each mate an explicit unique id=)."
                )
            seen_ids.add(cid)
            c.id = cid
        self.connections = list(connections)

    def __repr__(self):
        return (
            f"Assembly(bodies={self.model.body_names()!r}, "
            f"connections={[c.id for c in self.connections]!r})"
        )


# ---- cadkit.py (facade) ----

"""cadkit — robust selection & operation helpers for build123d.

Ships with the Forgent3D Node CAD engine. Generated ``model.py`` files can
import any helper from this stable facade without further setup::

    from cadkit import selector, safe_fillet, safe_add

Implementations live in :mod:`_cadkit`; existing imports remain backwards
compatible. Helpers operate on finalized geometry and return build123d-native
types so their results compose with standard boolean, fillet, sweep, and loft
operations. Selection failures raise an actionable :class:`SelectionError`.
"""


def shown_shapes():
    """The 3D shapes this program handed to show() / show_object() so far, in call order (show_all(): every 3D
    value in its caller's scope) — the list a script's model export indexes. Empty when nothing was shown."""
    return list(__f3d_handed__("show"))


def exported_shapes():
    """The 3D shapes this program handed to export_step / export_stl / export_brep / export_gltf / export_3mf /
    Mesher.add_shape so far, in call order (one handed to two writers is listed twice) — the list a script's
    model export indexes. Nothing is written: a model's files are the platform's downloads."""
    return list(__f3d_handed__("export"))


__all__ = [
    "SelectionError",
    "ShapeListElementError",
    "TopologyError",
    # Referenced models (refs/<slug>/ mounts)
    "ref_model",
    "ref_bodies",
    # Imported CAD files (imports/<file> — STEP / BREP)
    "import_cad",
    "scad_part",
    # Uploaded meshes (imports/<file>.stl / .3mf / .glb): a body's geometry as triangles, booleans with solids
    "Mesh",
    "import_mesh",
    "mesh_cut",
    "mesh_union",
    "mesh_intersect",
    # manifold3d (model.py's `import manifold3d`): a solid / an upload as a Manifold; a Manifold is a body's geometry
    "to_manifold",
    "mesh_bounds",
    "mesh_section",
    "mesh_deviation",
    # Selector-anchored geometry features
    "pocket_feature",
    # Dimension readback off built geometry (checks, drawing reconciliation)
    "measure",
    # Safe ops
    "safe_fillet",
    "safe_chamfer",
    "safe_add",
    "safe_cut",
    "safe_union",
    # Members / struts
    "beam_between",
    "rod_between",
    # Bars and profiles along a 3D polyline
    "tube_along",
    "sweep_along",
    # Assembly fits (matched mating features)
    "FIT_CLEARANCE",
    "fit_clearance",
    "Spec",
    "pin_and_bore",
    # Printed pockets (the cavity a named object drops into)
    "POCKET_FIT",
    "pocket_clearance",
    # 3D-printing joints (FDM print gap baked in)
    "PRINT_GAP",
    "dovetail_pair",
    "dovetail_slide_joint",
    "ball_and_socket",
    "telescoping_slide",
    # Hinges (catalog/components/hinges): axle hinges and living hinges
    "pip_hinge",
    "pin_hinge",
    "FLEX_STRAIN",
    "flex_strain",
    "flap_hinge",
    "circular_hinge",
    "toothed_hinge",
    "slatted_hinge",
    "grooved_hinge",
    # Snap fits (catalog/components/snaps)
    "snap_clip",
    "snap_cap",
    "twin_leaf_snap",
    "button_clasp",
    "four_way_snap",
    "cantilever_snap",
    # Quick-release (catalog/components/quick-release)
    "bayonet",
    "side_release_buckle",
    "cam_lever",
    "drop_slide_lock",
    # Aluminium extrusion framing (catalog/components/extrusions)
    "EXTRUSIONS",
    "EXTRUSION_SLOTS",
    "extrusion",
    "T_NUTS",
    "t_nut",
    "extrusion_bracket",
    "EU_SLOT",
    "EU_EXTRUSIONS",
    "eu_extrusion",
    "printed_t_nut",
    # Gears (catalog/components/gears)
    "spur_gear",
    "gear_mesh",
    # Printed threads (screw + nut, both printed)
    "thread_pair",
    # Metal fasteners in printed parts (catalog/components/fasteners)
    "heat_set_boss",
    "heat_set_hole",
    "heat_set_insert",
    "HEAT_SET_INSERTS",
    "ribbed_heat_set_boss",
    "screw_hole",
    "nut_trap",
    # Bought parts in printed pockets (catalog/components/fits)
    "magnet_pocket",
    "magnet_mount",
    "bearing_seat",
    "BEARINGS",
    "bearing",
    # Standard mounting patterns (catalog/components/mounts)
    "standoffs",
    "hole_pattern",
    "MOUNT_PATTERNS",
    "BOARD_PORTS",
    "board_ports",
    # Boxes with lids (catalog/components/enclosures)
    "snap_lid_box",
    "lip_lid_box",
    "sliding_lid_box",
    # Wall cutters (catalog/components/cutouts)
    "port_cutout",
    "PORT_OPENINGS",
    "vent_grille",
    "cable_slot",
    "zip_tie_slots",
    "cable_channel",
]


_WITHHELD = {
    "toolbox_latch": "it follows the Rugged Box clip latch (CC BY-SA 4.0)",
    "snap_pin": "it follows Tony Buser's Pin Connectors V2 (CC BY-SA)"
}


def __getattr__(name):
    if name in _WITHHELD:
        raise ImportError(f"cadkit.{name} is not in the open-source package: {_WITHHELD[name]}")
    raise AttributeError(f"module 'cadkit' has no attribute {name!r}")


_record_note = _note


def _note(code, message, label=None):
    """A helper gave less than it was asked for: say so, since nothing here collects the notes."""
    import warnings

    _record_note(code, message, label)
    warnings.warn(f"{label + ': ' if label else ''}{message} [{code}]", stacklevel=3)
