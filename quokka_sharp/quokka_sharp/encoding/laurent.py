"""
ANGLE/PARAM EXTENSION: the z-scheme (ganak --mode=13, Laurent polynomials).

Variables are z0, z1, ...; z0 is reserved for exp(i*pi/4) (so z0^4 = -1), z_j (j >= 1) is exp(i*beta_j).
The polynomial data structure and the solver-output readers live in poly.py (shared with the tangent scheme);
they are re-exported here so that existing imports keep working.
"""
from fractions import Fraction

from .poly import (  # noqa: F401  (re-exports)
    MAX_WRITE_DENOMINATOR, RESULT_MARKER, MARKER_LAURENT, MARKER_POLY,
    Poly, weight_to_poly, parse_poly, parse_rest,
    reduce_stream, reduces_to_constant, reduce_result_file, poly_text,
    _fold, _frac, _poly, _mono_mul,
)

_MARKER = MARKER_LAURENT
_poly_text = poly_text


# ---- building blocks used by the encoder ----
Z0 = Poly.var(0)
INV_SQRT2 = (Z0 + Poly.var(0, -1)) * Fraction(1, 2)          # cos(pi/4) = 1/sqrt(2)


def cos_sym(sym):
    """cos(beta_j) = (z_j + z_j^-1)/2   (Sym: .index = j, .sign = +/-1; cos is even)"""
    return (Poly.var(sym.index) + Poly.var(sym.index, -1)) * Fraction(1, 2)


def sin_sym(sym):
    """sign * sin(beta_j) = sign * (-i/2)(z_j - z_j^-1),  i = z0^2"""
    return (Poly.var(0, 2) * (Poly.var(sym.index) - Poly.var(sym.index, -1))) * Fraction(-sym.sign, 2)


def get_result_laurent(result, expected, regex=None):
    """True iff the solver's polynomial reduces (mod z0^4+1) to the constant `expected`; exact, no tolerance.
    `regex` is accepted for backwards compatibility and ignored (the result line is located directly)."""
    return reduces_to_constant(poly_text(result, MARKER_LAURENT), Fraction(expected))
