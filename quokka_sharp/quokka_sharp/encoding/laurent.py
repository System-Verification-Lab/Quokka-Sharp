"""
ANGLE/PARAM EXTENSION: exact Laurent polynomials for ganak --mode=13.

Variables are z0, z1, ...; z0 is reserved for exp(i*pi/4) (so z0^4 = -1), z_j (j >= 1) is exp(i*beta_j).
Only exact rationals are used: mode 13 cannot read decimals.
"""
import re
from decimal import Decimal
from fractions import Fraction

MAX_WRITE_DENOMINATOR = 10**9   # larger denominators come from float/Decimal approximations, never from exact weights


class Poly:
    """Laurent polynomial {monomial: Fraction}; monomial = tuple of (variable index, exponent), sorted, exponent != 0."""
    __slots__ = ("t",)

    def __init__(self, terms=None):
        self.t = {k: Fraction(v) for k, v in (terms or {}).items() if v != 0}

    # constructors
    @staticmethod
    def const(c):
        return Poly({(): _frac(c)})

    @staticmethod
    def var(i, e=1):
        return Poly({((i, e),): Fraction(1)}) if e != 0 else Poly.const(1)

    # algebra
    def __add__(self, o):
        o = _poly(o); t = dict(self.t)
        for k, v in o.t.items():
            t[k] = t.get(k, 0) + v
        return Poly(t)
    __radd__ = __add__

    def __neg__(self):
        return Poly({k: -v for k, v in self.t.items()})

    def __sub__(self, o):
        return self + (-_poly(o))

    def __rsub__(self, o):
        return _poly(o) + (-self)

    def __mul__(self, o):
        o = _poly(o); t = {}
        for ka, ca in self.t.items():
            for kb, cb in o.t.items():
                k = _mono_mul(ka, kb); t[k] = t.get(k, 0) + ca * cb
        return Poly(t)
    __rmul__ = __mul__

    def __eq__(self, o):
        try:
            return self.t == _poly(o).t
        except TypeError:
            return False

    def __hash__(self):
        return hash(frozenset(self.t.items()))

    def __bool__(self):
        return bool(self.t)

    def is_const(self):
        return all(k == () for k in self.t)

    def max_var(self):
        return max((i for k in self.t for i, _ in k), default=-1)

    def evaluate(self, point):
        """numeric value at point = {var index: complex}"""
        total = 0
        for k, c in self.t.items():
            m = complex(c)
            for i, e in k:
                m *= point[i] ** e
            total += m
        return total

    def reduce_z0(self):
        """exact reduction modulo z0^4 + 1:  z0^e = (-1)^q z0^r  with e = 4q + r"""
        t = {}
        for k, c in self.t.items():
            e0 = next((e for i, e in k if i == 0), 0)
            q, r = divmod(e0, 4)
            rest = tuple(p for p in k if p[0] != 0)
            key = ((0, r),) + rest if r else rest
            t[key] = t.get(key, 0) + (-c if q % 2 else c)
        return Poly(t)

    # solver syntax
    def as_str(self):
        """weight text for ganak mode 13, exact rationals only, e.g. 1/2*z0^1-1/2*z0^-1"""
        if not self.t:
            return "0"
        out = []
        for k in sorted(self.t):
            c = self.t[k]
            if c.denominator > MAX_WRITE_DENOMINATOR:
                raise ValueError(f"mode 13 weight coefficient {c} looks like a float approximation; use exact rationals / Laurent weights")
            coef = str(c.numerator) if c.denominator == 1 else f"{c.numerator}/{c.denominator}"
            mono = "*".join(f"z{i}^{e}" for i, e in k)
            term = coef if not mono else f"{coef}*{mono}"
            out.append(term if not out or term.startswith("-") else "+" + term)
        return "".join(out)

    def __repr__(self):
        return f"Poly({self.as_str()})"


def _frac(x):
    if isinstance(x, Fraction):
        return x
    if isinstance(x, (int, Decimal)):
        return Fraction(x)
    if isinstance(x, float):
        return Fraction(x)         # exact binary value; the writer rejects it if its denominator is huge
    raise TypeError(f"cannot use {type(x).__name__} as a polynomial coefficient")


def _poly(x):
    if isinstance(x, Poly):
        return x
    if isinstance(x, complex):
        if x.imag != 0:
            raise TypeError("complex weights are not supported in mode 13")
        x = x.real
    return Poly.const(_frac(x))


def _mono_mul(a, b):
    d = dict(a)
    for i, e in b:
        d[i] = d.get(i, 0) + e
    return tuple(sorted((i, e) for i, e in d.items() if e != 0))


# ---- building blocks used by the encoder ----
Z0 = Poly.var(0)
INV_SQRT2 = (Z0 + Poly.var(0, -1)) * Fraction(1, 2)          # cos(pi/4) = 1/sqrt(2)


def cos_sym(sym):
    """cos(beta_j) = (z_j + z_j^-1)/2   (Sym: .index = j, .sign = +/-1; cos is even)"""
    return (Poly.var(sym.index) + Poly.var(sym.index, -1)) * Fraction(1, 2)


def sin_sym(sym):
    """sign * sin(beta_j) = sign * (-i/2)(z_j - z_j^-1),  i = z0^2"""
    return (Poly.var(0, 2) * (Poly.var(sym.index) - Poly.var(sym.index, -1))) * Fraction(-sym.sign, 2)


def weight_to_poly(w):
    """accept int / Fraction / Decimal / Poly (and real complex); reject float approximations"""
    return _poly(w)


# ---- reading solver output (general, small results) ----
_TERM_SPLIT = re.compile(r"(?<=[0-9z])(?=[+-])")   # a sign that follows a digit or 'z' starts a new term ('^-1' does not)


def parse_poly(s):
    """parse a Laurent polynomial: solver output ('3/4*z0^2*z1 - 3/4*z0', '0', '8') or our own weight syntax
    ('1/2*z0^1+1/2*z0^-1'); spaces are ignored"""
    s = s.replace(" ", "")
    t = {}
    for term in _TERM_SPLIT.split(s):
        sign = 1
        if term.startswith("-"):
            sign, term = -1, term[1:]
        elif term.startswith("+"):
            term = term[1:]
        coef, exps = Fraction(1), {}
        for part in term.split("*"):
            if part[0] == "z":
                name, _, e = part.partition("^")
                i = int(name[1:]); exps[i] = exps.get(i, 0) + (int(e) if e else 1)
            else:
                coef *= Fraction(part)
        key = tuple(sorted((i, e) for i, e in exps.items() if e != 0))
        t[key] = t.get(key, 0) + sign * coef
    return Poly(t)


# ---- reading solver output (fast path for large results) ----
# One pass, no intermediate Poly: z0^e is folded into (-1)^q z0^r (e = 4q + r) while reading, and the rest of the
# monomial is kept as text (the solver prints monomials in a fixed order, z0 first).  Result: {(r, "z1^2*z3^-1"): coeff}.
_TERM = re.compile(r"(?:(\d+)(?:/(\d+))?(?:\*|$))?(z0(?:\^(-?\d+))?(?:\*|$))?(.*)")
_MARKER = "c s exact laurent "


def _fold(text, acc):
    """add the terms of `text` ('t1 + t2 - t3', optionally starting with a sign token '+ ' / '- ') to acc"""
    text = text.replace(" - ", " + -")
    if text.startswith("+ "):
        text = text[2:]
    elif text.startswith("- "):
        text = "-" + text[2:]
    for term in text.split(" + "):
        neg = term[0] == "-"
        if neg:
            term = term[1:]
        num, den, z0, e0, rest = _TERM.match(term).groups()
        if "z0" in rest:
            raise ValueError(f"z0 is not the leading variable in term {term!r}")
        q, r = divmod(0 if z0 is None else (int(e0) if e0 else 1), 4)
        c = 1 if num is None else int(num)
        if den is not None:
            c = Fraction(c, int(den))
        if neg ^ (q & 1):
            c = -c
        key = (r, rest)
        acc[key] = acc.get(key, 0) + c


def reduce_stream(s):
    """reduce the polynomial text modulo z0^4 + 1 in one pass; returns {(z0 exponent 0..3, rest of monomial): coefficient}"""
    acc = {}
    _fold(s.strip(), acc)
    return {k: v for k, v in acc.items() if v}


def reduces_to_constant(s, value):
    return reduce_stream(s) == ({(0, ""): value} if value else {})


def reduce_result_file(path, chunk=1 << 24):
    """same as reduce_stream, but reads the solver's output file in chunks (memory stays small for 100s of MB);
    returns None if the file has no 'c s exact laurent' line"""
    acc, buf, started = {}, "", False
    with open(path, "r") as f:
        while True:
            ch = f.read(chunk)
            if not ch:
                break
            buf += ch
            if not started:
                i = buf.find(_MARKER)
                if i < 0:
                    buf = buf[-len(_MARKER):]
                    continue
                buf, started = buf[i + len(_MARKER):], True
            j = buf.find("\n")
            if j >= 0:
                _fold(buf[:j].strip(), acc)
                return {k: v for k, v in acc.items() if v}
            cut = max(buf.rfind(" + "), buf.rfind(" - "))
            if cut > 0:
                _fold(buf[:cut], acc)
                buf = buf[cut + 1:]
    if not started:
        return None
    _fold(buf.strip(), acc)
    return {k: v for k, v in acc.items() if v}


def _poly_text(result):
    """the polynomial after 'c s exact laurent ' in the solver output (bytes or str)"""
    b = bytes(result) if isinstance(result, (bytes, bytearray)) else str(result).encode()
    i = b.find(_MARKER.encode())
    if i < 0:
        raise ValueError(f"Model counter produced no parseable result\n  output = {result!r:.500}")
    j = b.find(b"\n", i)
    return b[i + len(_MARKER): j if j >= 0 else len(b)].decode().strip()


def get_result_laurent(result, expected, regex=None):
    """True iff the solver's polynomial reduces (mod z0^4+1) to the constant `expected`; exact, no tolerance.
    `regex` is accepted for backwards compatibility and ignored (the result line is located directly)."""
    return reduces_to_constant(_poly_text(result), Fraction(expected))
