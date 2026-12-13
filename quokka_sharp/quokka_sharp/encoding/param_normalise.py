
import copy
import math
import re
from fractions import Fraction
from math import lcm

from .param_angle import Angle

# ANGLE/PARAM EXTENSION: normalisation of parameterised circuits (Circuit -> Circuit).
# Run on the MITER (after Circuit.append), because the base-angle denominators D_j and the
# symbol indices must be shared by both circuits.

ROT_BASE = {"rx": "rx", "ry": "ry", "rz": "rz", "rxdg": "rx", "rydg": "ry", "rzdg": "rz"}

# Rz(m*pi/4) up to global phase, m in 0..7, as Clifford+T names
RZ_QUARTER_PI = {0: [], 1: ["t"], 2: ["s"], 3: ["s", "t"], 4: ["z"],
                 5: ["sdg", "tdg"], 6: ["sdg"], 7: ["tdg"]}


class NormaliseError(Exception):
    pass


class Sym:
    """ANGLE/PARAM EXTENSION: base symbol (+/-) beta_j = theta_j / D_j; `index` j >= 1 (z_0 is reserved)."""
    __slots__ = ("index", "sign")

    def __init__(self, index, sign=1):
        self.index = int(index)
        self.sign = 1 if sign >= 0 else -1

    def __neg__(self):
        return Sym(self.index, -self.sign)

    def __eq__(self, o):
        return isinstance(o, Sym) and (self.index, self.sign) == (o.index, o.sign)

    def __hash__(self):
        return hash((self.index, self.sign))

    def __float__(self):
        raise NormaliseError(f"{self!r} is symbolic")

    def __repr__(self):
        return f"Sym({'+' if self.sign > 0 else '-'}z{self.index})"

    __str__ = __repr__


def param_sort_key(name):
    """Natural sort: _t_2_ < _t_10_. Depends on the name only, never on declaration order."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def _shift_gates(base, quarter_steps, q):
    """Exact gates for rotation by quarter_steps*pi/4 about the axis of `base`."""
    m = quarter_steps % 8
    zs = [[g, q] for g in RZ_QUARTER_PI[m]]
    if not zs:
        return []
    if base == "rz":
        return zs
    if base == "rx":
        return [["h", q]] + zs + [["h", q]]
    return [["sdg", q], ["h", q]] + zs + [["h", q], ["s", q]]  # ry = S Rx Sdg (as in the encoder)


def normalise(circuit, on_inexact="error"):
    """
    ANGLE/PARAM EXTENSION. Returns a new Circuit in which every symbolic rotation is a single-symbol
    rotation by +/- beta_j (angle slot holds `Sym`), and every constant shift that is a multiple of
    pi/4 is a Clifford+T gate. Attributes added to the result:
      sym_index {name: j}, sym_name {j: name}, sym_den {name: D}  (theta_name = D * beta_j).
    on_inexact: "error" (default) raises for constants that are not multiples of pi/4;
                "float" keeps them as float rotations (cannot be encoded exactly in mode 13).
    Circuits without declared parameters are returned unchanged.
    """
    if not getattr(circuit, "params", None):
        return circuit
    if on_inexact not in ("error", "float"):
        raise ValueError("on_inexact must be 'error' or 'float'")

    names = sorted(set(circuit.params), key=param_sort_key)
    sym_index = {nm: j for j, nm in enumerate(names, start=1)}  # z_0 reserved
    den = {nm: 1 for nm in names}
    for g in circuit.circ:
        if g and g[0] in ROT_BASE and isinstance(g[1], Angle):
            for nm, c in g[1].terms.items():
                den[nm] = lcm(den[nm], c.denominator)

    out_circ = []
    for g in circuit.circ:
        if not (g and g[0] in ROT_BASE and isinstance(g[1], Angle)):
            out_circ.append(copy.deepcopy(g))
            continue
        name, ang, q = g[0], g[1], g[2]
        base, dag = ROT_BASE[name], name.endswith("dg")
        for nm in sorted(ang.terms, key=param_sort_key):
            n = ang.terms[nm] * den[nm]
            assert n.denominator == 1
            n = int(n)
            sym = Sym(sym_index[nm], 1 if n > 0 else -1)
            out_circ.extend([name, sym, q] for _ in range(abs(n)))
        m = ang.pi * 4
        if ang.const != 0 or m.denominator != 1:
            if on_inexact == "error":
                raise NormaliseError(f"constant part of {ang} is not a multiple of pi/4")
            out_circ.append([name, float(ang.pi) * math.pi + float(ang.const), q])
            continue
        out_circ.extend(_shift_gates(base, -int(m) if dag else int(m), q))

    out = copy.deepcopy(circuit)
    out.circ = out_circ
    out.tgate = sum(1 for g in out_circ if g and g[0] in ("t", "tdg"))
    out.sym_index = sym_index
    out.sym_name = {j: nm for nm, j in sym_index.items()}
    out.sym_den = den
    return out
