"""
ANGLE/PARAM EXTENSION: the x-scheme (ganak --mode=3, ordinary polynomials over the rationals).

Real "tangent half-angle" substitution instead of z = exp(i*beta):

    x_j = tan(beta_j / 2)        cos(beta) = (1 - x^2) / (1 + x^2)        sin(beta) = 2x / (1 + x^2)
    x0  = exp(i*pi/4)            (only used for T / Tdg:  1/sqrt2 = (x0 - x0^3)/2  because x0^4 = -1)

Both weights share the denominator (1 + x^2), so the solver only counts numerators. Per symbolic rotation R_P(beta_j)
(P = X, Y or Z on one qubit) and per Pauli-string history:

    string commutes with P                 weight  1 + x_j^2
    anticommutes and stays                 weight  1 - x_j^2          (cos numerator)
    anticommutes and flips                 weight  sign * 2 x_j       (sin numerator; sign = Sym.sign, flipped by 'dg')

Every history passes through every rotation exactly once, so all histories carry the same denominator

    D(x) = prod_j (1 + x_j^2)^(M_j)        M_j = number of rotation gates with symbol j in the miter

and the solver returns the numerator N(x). The two circuits are equivalent for all parameter values iff

    N(x) = 4^n * D(x)          (as polynomials in x_1..x_m, after reducing x0^4 = -1)

because the cyclic count equals |tr U|^2 = 4^n exactly when the miter U is the identity up to a phase.
The other check types of eq.py change only the constant in front of D (every history carries the same denominator, whatever the
initial / final string constraints are):

    cyclic          N = 4^n * D       sum over all 4^n Pauli strings
    cyclic_linear   N = 2n  * D       sum over the 2n generators X_i, Z_i
    cyclic_noY      N = 3^n * D       sum over the strings without Y
    linear          N_i = 1 * D       one file per generator (2n files), each must give D

Each coefficient c_P of P in U P U^dagger is at most 1, so the sum reaches its maximum exactly when U fixes every string in the
sum, which (for the generators) means U is the identity up to a phase.
This is sound for all real beta: x = tan(beta/2) covers every real beta except beta = pi (x = infinity), and a
polynomial identity that holds on a dense set holds everywhere.

The data structure and the solver-output readers live in poly.py (shared with the z-scheme in laurent.py).
"""
from fractions import Fraction
from math import comb, prod

from .poly import Poly, parse_rest

ROT_GATES = ("rx", "ry", "rz", "rxdg", "rydg", "rzdg")

X0 = Poly.var(0)
T_WEIGHT = (X0 - Poly.var(0, 3)) * Fraction(1, 2)       # 1/sqrt2 for T / Tdg, non-negative exponents only


def rot_weights(index, sign=1):
    """the three branch weights of one symbolic rotation by sign * beta_index (sign = +1 / -1):
    {"commute": 1 + x^2, "stay": 1 - x^2, "flip": sign * 2x}"""
    x = Poly.var(index)
    x2 = x * x
    return {"commute": 1 + x2, "stay": 1 - x2, "flip": (2 * (1 if sign >= 0 else -1)) * x}


def count_sym_gates(circ):
    """{j: M_j} = number of symbolic rotation gates per symbol index in a normalised gate list
    (entries [name, Sym(index, sign), qubit]); gates with numeric angles and Clifford+T gates are not counted"""
    counts = {}
    for g in circ:
        if g and len(g) >= 3 and g[0] in ROT_GATES and hasattr(g[1], "index") and hasattr(g[1], "sign"):
            counts[g[1].index] = counts.get(g[1].index, 0) + 1
    return counts


def denominator(counts):
    """D(x) = prod_j (1 + x_j^2)^M_j as a Poly"""
    d = Poly.const(1)
    for j, m in sorted(counts.items()):
        d = d * ((1 + Poly.var(j) * Poly.var(j)) ** m)
    return d


def reduce_poly(poly):
    """exact reduction of a Poly modulo x0^4 + 1, in the same format as poly.reduce_stream:
    {(x0 exponent 0..3, 'x1^2*x3'): coeff}"""
    out = {}
    for mono, c in poly.reduce_z0().t.items():
        r = dict(mono).get(0, 0)
        rest = "*".join(f"x{i}" + (f"^{e}" if e != 1 else "") for i, e in mono if i != 0)
        out[(r, rest)] = c
    return out


def decide_tangent(reduced, counts, n, scale=None):
    """True iff N = scale * D exactly, with scale = 4^n by default (the cyclic check); other checks pass their own constant:
    2n (cyclic_linear), 3^n (cyclic_noY), 1 (each file of the linear check).
    `reduced` = poly.reduce_stream(solver text, "x") (or reduce_result_file); counts = {j: M_j}; n = number of qubits.
    One pass over the terms, D is never expanded: N has to be supported exactly on the monomials prod x_j^(2 a_j),
    0 <= a_j <= M_j, with coefficient scale * prod binom(M_j, a_j)."""
    if len(reduced) != prod(m + 1 for m in counts.values()):
        return False
    scale = 4 ** n if scale is None else int(scale)
    for (r, rest), c in reduced.items():
        if r:
            return False                                   # a leftover x0 power: not a rational constant
        coef = scale
        for j, e in parse_rest(rest, "x").items():
            if e % 2 or j not in counts or e // 2 > counts[j]:
                return False
            coef *= comb(counts[j], e // 2)
        if c != coef:
            return False
    return True


def identity_residual(reduced, counts, n, scale=None):
    """N - scale * D as {(r, rest): coeff} (empty iff equivalent; scale = 4^n by default). Expands D, so use it for diagnostics on small cases."""
    want = reduce_poly((4 ** n if scale is None else int(scale)) * denominator(counts))
    keys = set(reduced) | set(want)
    return {k: reduced.get(k, 0) - want.get(k, 0) for k in keys if reduced.get(k, 0) != want.get(k, 0)}
