"""
ANGLE/PARAM EXTENSION: exact polynomials shared by the symbolic solver modes.

One data structure (`Poly`, sparse, exact `Fraction` coefficients, integer exponents) and one set of readers for the
solver output, parametrised by

  var      the variable letter: "z"  -> ganak --mode=13 (Laurent polynomials; z0 = exp(i*pi/4), z_j = exp(i*beta_j))
                                "x"  -> ganak --mode=3  (ordinary polynomials; x0 = exp(i*pi/4), x_j = tan(beta_j/2))
  marker   the prefix of the solver's result line (see RESULT_MARKER)

Variable 0 is always the symbol for exp(i*pi/4), so x0^4 = z0^4 = -1 is the only reduction rule ever applied.
Only exact rationals are used: neither mode can read decimals.
The scheme-specific weights live in laurent.py (z-scheme) and tangent.py (x-scheme).
"""
import re
from decimal import Decimal
from fractions import Fraction

MAX_WRITE_DENOMINATOR = 10**9   # larger denominators come from float/Decimal approximations, never from exact weights

# first characters of the solver's result line, per ganak mode (probed on ganak v2.10.1)
RESULT_MARKER = {13: "c s exact laurent ", 3: "c s exact poly "}
MARKER_LAURENT = RESULT_MARKER[13]
MARKER_POLY = RESULT_MARKER[3]


class Poly:
    """Polynomial {monomial: Fraction}; monomial = tuple of (variable index, exponent), sorted, exponent != 0.
    Negative exponents are allowed (Laurent); `as_str(nonneg=True)` refuses to write them."""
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

    def __pow__(self, n):
        if not isinstance(n, int) or n < 0:
            raise ValueError("Poly ** n needs an integer n >= 0")
        out = Poly.const(1)
        for _ in range(n):
            out = out * self
        return out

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

    def min_exp(self):
        """smallest exponent that occurs (a variable that does not occur counts as exponent 0), so the result is
        >= 0 exactly when the polynomial is an ordinary polynomial and < 0 when it is a genuine Laurent polynomial"""
        return min([0] + [e for k in self.t for _, e in k])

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
        """exact reduction modulo v0^4 + 1:  v0^e = (-1)^q v0^r  with e = 4q + r   (v0 = z0 or x0)"""
        t = {}
        for k, c in self.t.items():
            e0 = next((e for i, e in k if i == 0), 0)
            q, r = divmod(e0, 4)
            rest = tuple(p for p in k if p[0] != 0)
            key = ((0, r),) + rest if r else rest
            t[key] = t.get(key, 0) + (-c if q % 2 else c)
        return Poly(t)

    # solver syntax
    def as_str(self, var="z", nonneg=False):
        """weight text for ganak, exact rationals only.
        var="z", nonneg=False (mode 13):  1/2*z0^1-1/2*z0^-1
        var="x", nonneg=True  (mode 3):   1/2*x0-1/2*x0^3        (exponent 1 is omitted; negative exponents raise)"""
        if not self.t:
            return "0"
        label = "mode 13" if var == "z" else "mode 3"
        out = []
        for k in sorted(self.t):
            c = self.t[k]
            if c.denominator > MAX_WRITE_DENOMINATOR:
                raise ValueError(f"{label} weight coefficient {c} looks like a float approximation; use exact rationals / Laurent weights")
            coef = str(c.numerator) if c.denominator == 1 else f"{c.numerator}/{c.denominator}"
            parts = []
            for i, e in k:
                if nonneg:
                    if e < 0:
                        raise ValueError(f"{label} cannot read negative exponents ({var}{i}^{e})")
                    parts.append(f"{var}{i}" if e == 1 else f"{var}{i}^{e}")
                else:
                    parts.append(f"{var}{i}^{e}")
            mono = "*".join(parts)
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
            raise TypeError("complex weights are not supported in the symbolic modes")
        x = x.real
    return Poly.const(_frac(x))


def _mono_mul(a, b):
    d = dict(a)
    for i, e in b:
        d[i] = d.get(i, 0) + e
    return tuple(sorted((i, e) for i, e in d.items() if e != 0))


def weight_to_poly(w):
    """accept int / Fraction / Decimal / Poly (and real complex); reject float approximations"""
    return _poly(w)


# ---- reading solver output (general, small results) ----
_split_cache = {}


def _term_split(var):
    # a sign that follows a digit or the variable letter starts a new term ('^-1' does not)
    if var not in _split_cache:
        _split_cache[var] = re.compile(rf"(?<=[0-9{var}])(?=[+-])")
    return _split_cache[var]


def parse_poly(s, var="z"):
    """parse a polynomial: solver output ('3/4*z0^2*z1 - 3/4*z0', '0', '8', 'x0^2 - 3*x0 - 4') or our own weight syntax
    ('1/2*z0^1+1/2*z0^-1'); spaces are ignored"""
    s = s.replace(" ", "")
    t = {}
    for term in _term_split(var).split(s):
        sign = 1
        if term.startswith("-"):
            sign, term = -1, term[1:]
        elif term.startswith("+"):
            term = term[1:]
        coef, exps = Fraction(1), {}
        for part in term.split("*"):
            if part[0] == var:
                name, _, e = part.partition("^")
                i = int(name[1:]); exps[i] = exps.get(i, 0) + (int(e) if e else 1)
            else:
                coef *= Fraction(part)
        key = tuple(sorted((i, e) for i, e in exps.items() if e != 0))
        t[key] = t.get(key, 0) + sign * coef
    return Poly(t)


def parse_rest(rest, var="z"):
    """exponents of a monomial text as printed in the `rest` key of reduce_stream: 'x1^2*x3' -> {1: 2, 3: 1}; '' -> {}"""
    out = {}
    for part in filter(None, rest.split("*")):
        name, _, e = part.partition("^")
        if name[0] != var:
            raise ValueError(f"unexpected factor {part!r} in monomial {rest!r}")
        i = int(name[1:]); out[i] = out.get(i, 0) + (int(e) if e else 1)
    return out


# ---- reading solver output (fast path for large results) ----
# One pass, no intermediate Poly: v0^e is folded into (-1)^q v0^r (e = 4q + r) while reading, and the rest of the
# monomial is kept as text (the solver prints monomials in a fixed order, variable 0 first).
# Result: {(r, "z1^2*z3^-1"): coeff}.
_term_cache = {}


def _term_re(var):
    if var not in _term_cache:
        _term_cache[var] = re.compile(rf"(?:(\d+)(?:/(\d+))?(?:\*|$))?({var}0(?:\^(-?\d+))?(?:\*|$))?(.*)")
    return _term_cache[var]


def _fold(text, acc, var="z"):
    """add the terms of `text` ('t1 + t2 - t3', optionally starting with a sign token '+ ' / '- ') to acc"""
    text = text.replace(" - ", " + -")
    if text.startswith("+ "):
        text = text[2:]
    elif text.startswith("- "):
        text = "-" + text[2:]
    rx = _term_re(var)
    for term in text.split(" + "):
        neg = term[0] == "-"
        if neg:
            term = term[1:]
        num, den, v0, e0, rest = rx.match(term).groups()
        if f"{var}0" in rest:
            raise ValueError(f"{var}0 is not the leading variable in term {term!r}")
        q, r = divmod(0 if v0 is None else (int(e0) if e0 else 1), 4)
        c = 1 if num is None else int(num)
        if den is not None:
            c = Fraction(c, int(den))
        if neg ^ (q & 1):
            c = -c
        key = (r, rest)
        acc[key] = acc.get(key, 0) + c


def reduce_stream(s, var="z"):
    """reduce the polynomial text modulo v0^4 + 1 in one pass; returns {(v0 exponent 0..3, rest of monomial): coefficient}"""
    acc = {}
    _fold(s.strip(), acc, var)
    return {k: v for k, v in acc.items() if v}


def reduces_to_constant(s, value, var="z"):
    return reduce_stream(s, var) == ({(0, ""): value} if value else {})


def reduce_result_file(path, chunk=1 << 24, marker=MARKER_LAURENT, var="z"):
    """same as reduce_stream, but reads the solver's output file in chunks (memory stays small for 100s of MB);
    returns None if the file has no result line starting with `marker`"""
    acc, buf, started = {}, "", False
    with open(path, "r") as f:
        while True:
            ch = f.read(chunk)
            if not ch:
                break
            buf += ch
            if not started:
                i = buf.find(marker)
                if i < 0:
                    buf = buf[-len(marker):]
                    continue
                buf, started = buf[i + len(marker):], True
            j = buf.find("\n")
            if j >= 0:
                _fold(buf[:j].strip(), acc, var)
                return {k: v for k, v in acc.items() if v}
            cut = max(buf.rfind(" + "), buf.rfind(" - "))
            if cut > 0:
                _fold(buf[:cut], acc, var)
                buf = buf[cut + 1:]
    if not started:
        return None
    _fold(buf.strip(), acc, var)
    return {k: v for k, v in acc.items() if v}


def poly_text(result, marker=MARKER_LAURENT):
    """the polynomial after `marker` in the solver output (bytes or str)"""
    b = bytes(result) if isinstance(result, (bytes, bytearray)) else str(result).encode()
    i = b.find(marker.encode())
    if i < 0:
        raise ValueError(f"Model counter produced no parseable result\n  output = {result!r:.500}")
    j = b.find(b"\n", i)
    return b[i + len(marker): j if j >= 0 else len(b)].decode().strip()
