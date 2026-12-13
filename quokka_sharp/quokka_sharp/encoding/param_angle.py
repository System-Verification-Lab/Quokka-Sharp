
import re, math
from fractions import Fraction

class ParamAngleError(Exception):
    pass

class Angle:
    """Exact affine angle: sum(coef[name]*name) + pi_mult*pi + const (all rational)."""
    __slots__ = ("terms", "pi", "const")

    def __init__(self, terms=None, pi=0, const=0):
        self.terms = {k: Fraction(v) for k, v in (terms or {}).items() if Fraction(v) != 0}
        self.pi = Fraction(pi)
        self.const = Fraction(const)

    # constructors
    @staticmethod
    def number(x):  return Angle(const=Fraction(x))
    @staticmethod
    def pi_(): return Angle(pi=1)
    @staticmethod
    def symbol(name): return Angle(terms={name: 1})

    # predicates
    def is_pure_number(self):   return not self.terms and self.pi == 0
    def is_numeric(self):       return not self.terms
    def names(self):            return sorted(self.terms)

    # algebra
    def __neg__(self):
        return Angle({k: -v for k, v in self.terms.items()}, -self.pi, -self.const)
    def __add__(self, o):
        t = dict(self.terms)
        for k, v in o.terms.items():
            t[k] = t.get(k, 0) + v
        return Angle(t, self.pi + o.pi, self.const + o.const)
    def __sub__(self, o):
        return self + (-o)
    def scale(self, c):
        c = Fraction(c)
        return Angle({k: v * c for k, v in self.terms.items()}, self.pi * c, self.const * c)

    # evaluation
    def value(self, binding=None):
        binding = binding or {}
        try:
            v = sum(float(c) * binding[k] for k, c in self.terms.items())
        except KeyError as e:
            raise ParamAngleError(f"unbound parameter {e.args[0]}") from None
        return v + float(self.pi) * math.pi + float(self.const)
    def __float__(self):
        if self.terms:
            raise ParamAngleError(f"angle {self} is symbolic")
        return self.value()

    # identity
    def _key(self):
        return (tuple(sorted(self.terms.items())), self.pi, self.const)
    def __eq__(self, o):  return isinstance(o, Angle) and self._key() == o._key()
    def __hash__(self):   return hash(self._key())

    def __repr__(self):
        return f"Angle({self})"
    def __str__(self):
        parts = []
        def fmt(c, sym):
            p, q = c.numerator, c.denominator
            body = sym if abs(p) == 1 else f"{abs(p)}*{sym}"
            if q != 1: body += f"/{q}"
            return ("-" if p < 0 else "") + body
        for k in sorted(self.terms): parts.append(fmt(self.terms[k], k))
        if self.pi != 0: parts.append(fmt(self.pi, "pi"))
        if self.const != 0: parts.append(repr(float(self.const)))
        if not parts: return "0"
        out = parts[0]
        for p in parts[1:]:
            out += (" - " + p[1:]) if p.startswith("-") else (" + " + p)
        return out

_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|(?P<name>[^\W\d]\w*)|(?P<op>[-+*/()]))")

def _tokenize(s):
    pos, out = 0, []
    s = s.rstrip()
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m:
            raise ParamAngleError(f"cannot parse angle {s!r} at position {pos}")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out

def get_param_arg(raw, params=None):
    """Parse an affine angle expression into an exact Angle.
    params: optional collection of declared parameter names (unknown names -> error)."""
    toks = _tokenize(raw)
    if not toks:
        raise ParamAngleError("empty angle expression")
    declared = None if params is None else set(params)
    i = 0

    def peek():  return toks[i] if i < len(toks) else (None, None)
    def take():
        nonlocal i
        t = toks[i]; i += 1; return t

    def atom():
        k, v = peek()
        if k is None: raise ParamAngleError(f"unexpected end of {raw!r}")
        if k == "num":
            take(); return Angle.number(Fraction(v))
        if k == "name":
            take()
            if v == "pi": return Angle.pi_()
            if declared is not None and v not in declared:
                raise ParamAngleError(f"undeclared parameter {v!r} in {raw!r}")
            return Angle.symbol(v)
        if (k, v) == ("op", "("):
            take(); a = expr()
            if peek() != ("op", ")"): raise ParamAngleError(f"missing ')' in {raw!r}")
            take(); return a
        raise ParamAngleError(f"unexpected token {v!r} in {raw!r}")

    def unary():
        k, v = peek()
        if (k, v) == ("op", "-"): take(); return -unary()
        if (k, v) == ("op", "+"): take(); return unary()
        return atom()

    def term():
        a = unary()
        while peek() in (("op", "*"), ("op", "/")):
            _, op = take(); b = unary()
            if op == "*":
                if b.is_pure_number():   a = a.scale(b.const)
                elif a.is_pure_number(): a = b.scale(a.const)
                else: raise ParamAngleError(f"non-affine product in {raw!r}")
            else:
                if not b.is_pure_number() or b.const == 0:
                    raise ParamAngleError(f"division must be by a nonzero number in {raw!r}")
                a = a.scale(1 / b.const)
        return a

    def expr():
        a = term()
        while peek() in (("op", "+"), ("op", "-")):
            _, op = take(); b = term()
            a = a + b if op == "+" else a - b
        return a

    res = expr()
    if i != len(toks):
        raise ParamAngleError(f"trailing input in {raw!r}")
    return res
