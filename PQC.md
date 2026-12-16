# PQC branch: equivalence checking of parameterised circuits

This branch extends Quokka-Sharp so that two **parameterised** circuits can be checked for equivalence **for all parameter values at once**, with exact arithmetic, using Ganak's polynomial modes. The numeric flow (every angle a number) is unchanged.

There are three ways to run the equivalence checker. They are selected **only** by the `ToolInvocation` of the solver configuration; the Python call is always `qk.functionalities.eq(...)`.

| | **mode 6** | **mode 13** | **mode 3** |
|---|---|---|---|
| Ganak counts with | complex floating point | multivariate **Laurent** polynomials over $\mathbb{Q}$ | multivariate **ordinary** polynomials over $\mathbb{Q}$ |
| Circuits | numeric angles | parametric (QASM3 `input`) | parametric (QASM3 `input`) |
| Variables | none | $z_0=e^{i\pi/4}$, $z_j=e^{i\beta_j}$ | $x_0=e^{i\pi/4}$, $x_j=\tan(\beta_j/2)$ |
| Weights | complex decimals | $\cos\beta=\frac{z+z^{-1}}{2}$, $\sin\beta=\frac{-i}{2}(z-z^{-1})$, $\frac1{\sqrt2}=\frac{z_0+z_0^{-1}}{2}$ | $\cos\beta=\frac{1-x^2}{1+x^2}$, $\sin\beta=\frac{2x}{1+x^2}$ (common denominator), $\frac1{\sqrt2}=\frac{x_0-x_0^3}{2}$ |
| Result line | `c s exact quadruple float` | `c s exact laurent` | `c s exact poly` |
| `--npolyvars` | no | yes, added automatically | yes, added automatically |
| Verdict | $\lvert\text{count}-c\rvert<$ tolerance | polynomial reduced mod $z_0^4+1$ equals the constant $c$, **exactly** | polynomial reduced mod $x_0^4+1$ equals $c\prod_j(1+x_j^2)^{M_j}$, **exactly** |
| Check types | `cyclic`, `cyclic_linear`, `cyclic_noY`, `linear` | all four | all four |
| Basis | Pauli and computational | Pauli | Pauli |

The constant $c$ is the value the numeric flow expects for the same check: $4^n$ (`cyclic`), $2n$ (`cyclic_linear`), $3^n$ (`cyclic_noY`), and $1$ for each of the $2n$ files of `linear`. $M_j$ is the number of rotation gates with parameter $j$ in the miter $C_1\cdot C_2^\dagger$.

Modes 13 and 3 give the same verdicts. Mode 3 is the more compact one: for an equivalent pair it returns exactly $\prod_j(M_j+1)$ terms after reduction (and already in the raw output when there are no T gates), which is the size of the answer itself.

---

## 1. Setup

You need **Ganak v2.10.1** (the version modes 3 and 13 were developed and tested on) and the Python package. Everything below uses one JSON file per mode. Point `QUOKKA_CONFIG` at the file you want before importing the package, or switch at run time:

```python
import os
os.environ["QUOKKA_CONFIG"] = "/path/to/config_m3.json"
import quokka_sharp as qk
import quokka_sharp.config as qc
qc.reload_config()            # re-read the file after changing QUOKKA_CONFIG
```

**Mode 6** (numeric):
```json
{
  "DEBUG": false,
  "TIMEOUT": 60,
  "ToolInvocation": "/path/to/ganak --mode=6 --verb=0",
  "GetResult": "c s exact quadruple float (.+?)\\\\nc",
  "FPE": 1e-06
}
```

**Mode 13** (Laurent polynomials, z-scheme):
```json
{
  "DEBUG": false,
  "TIMEOUT": 300,
  "ToolInvocation": "/path/to/ganak --mode=13 --verb=0",
  "GetResult": "c s exact laurent (.+?)\\\\nc",
  "FPE": 1e-06
}
```

**Mode 3** (ordinary polynomials, tangent scheme):
```json
{
  "DEBUG": false,
  "TIMEOUT": 300,
  "ToolInvocation": "/path/to/ganak --mode=3 --verb=0",
  "GetResult": "c s exact poly (.+?)\\\\nc",
  "FPE": 1e-06
}
```

Notes:

* **Do not** put `--npolyvars` into `ToolInvocation`: `eq.py` appends `--npolyvars N` (N = 1 + number of parameters) for every CNF it writes.
* `GetResult` is only used by the numeric flow. The symbolic modes locate the result line themselves; the entry is kept so the three files look alike.
* `config.py` accepts the Ganak modes `3, 6, 7, 13`; any other mode raises `ValueError: Unsupported ganak mode`.
* `TIMEOUT` is the time budget of one `eq(...)` call (seconds). A call that exceeds it returns the string `"TIMEOUT"` and leaves no solver process behind.

---

## 2. Writing parametric circuits

Parameters are QASM3 `input` declarations; only `rx`, `ry` and `rz` take angles.

```
OPENQASM 3.0;
include "stdgates.inc";
input float[64] _t_0_;
input float[64] _t_1_;
qubit[2] q;
ry(_t_0_) q[0];
rz(_t_1_/2) q[1];
cx q[0], q[1];
rz(_t_0_ + pi/4) q[1];
```

* An angle is an **exact affine expression**: rational multiples of declared parameters, plus a rational multiple of $\pi$, plus a constant. Examples: `_t_0_`, `-_t_0_`, `_t_0_/2`, `2*_t_0_ - _t_1_/2`, `(_t_0_ + pi/4)/2`.
* The constant part must be a multiple of $\pi/4$: it is turned into Clifford+T gates (`rz(t + pi/4)` gets a `t`). Anything else raises `NormaliseError`; nothing is approximated silently.
* **Parameters are matched by name** across the two circuits. A copy of a circuit with renamed parameters is a different function of different variables, and the check answers `False`.
* A circuit without `input` lines goes through the unchanged numeric code path, with float angles. Float angles are **not** allowed in modes 13 and 3 (they cannot be exact weights); `eq()` prints the reason and returns `"ERROR - unknown error"`.
* Everything except `rx`/`ry`/`rz` is parsed as before; only these three rotations carry (possibly symbolic) angles.

---

## 3. Running the checks

The call is the same in every mode:

```python
import os
os.environ["QUOKKA_CONFIG"] = "config_m3.json"        # or config_m13.json / config.json
import quokka_sharp as qk

res = qk.functionalities.eq("A.qasm", "B.qasm", basis="pauli", check="cyclic", N=1)
# True, False, "TIMEOUT", "ERROR - ..." (solver-side failures; the reason is printed)
```

Check types (all four work in all three modes; `basis="pauli"`):

| `check` | what is summed | numeric expected value $c$ | mode 13: reduced result must be | mode 3: reduced numerator must be |
|---|---|---|---|---|
| `cyclic` | all $4^n$ Pauli strings (one file) | $4^n$ | $4^n$ | $4^n\,D$ |
| `cyclic_linear` | the $2n$ generators $X_i,Z_i$ (one file) | $2n$ | $2n$ | $2n\,D$ |
| `cyclic_noY` | strings without $Y$ (one file) | $3^n$ | $3^n$ | $3^n\,D$ |
| `linear` | one generator per file, $2n$ files, `N` of them in parallel | $1$ per file | $1$ | $D$ per file |

with $D=\prod_j(1+x_j^2)^{M_j}$. The computational basis (`basis="comp"`) works in the numeric mode only; parametric circuits are Pauli-basis only.

**Numeric mode (mode 6):** bind every angle to a number and write ordinary QASM; the verdict is within the tolerance `FPE`.

**Reading a negative answer (mode 3):** for an inequivalent pair $N-c\,D\neq 0$. The helper
`quokka_sharp.encoding.tangent.identity_residual(reduced, counts, n, scale)` returns that difference as a certificate.

---

## 4. How it works

1. **Parse.** `QASMparser` reads `input` parameters and angles into exact `Angle` objects (`param_angle.py`). `dagger()` and `append()` build the miter $C_1\cdot C_2^\dagger$ and merge the parameter lists.
2. **Normalise** (`param_normalise.py`, shared by modes 13 and 3). One registry over both circuits (parameter $j\ge1$; index 0 is reserved for $e^{i\pi/4}$); denominators are cleared across both circuits (`t/2` in either circuit makes $\beta=\theta/2$ for every gate using `t`); each unit rotation becomes a `Sym(index, sign)`; multiples of $\pi/4$ become Clifford+T gates.
3. **Encode** (`pauli2cnf.py`, generated by `pauli2cnf_py_codegen.py`). Rotations add the weighted $\cos/\sin$ variables of the Pauli-basis encoding. The weights depend on the solver mode:
   * mode 13: $\cos=\frac{z+z^{-1}}{2}$, $\sin=\frac{-i}{2}(z-z^{-1})$ (sign from `Sym`), T weight $\frac{z_0+z_0^{-1}}{2}$.
   * mode 3: for a rotation about axis $Q$ and a Pauli string $P$: commute $\to 1+x^2$, anticommute and stay $\to 1-x^2$, anticommute and flip $\to \pm 2x$; T weight $\frac{x_0-x_0^3}{2}$. The $1+x^2$ of the commuting branch sits on the **negative literal of the existing state variable** (`x[k]=0` for `rz`, `z[k]=0` for `rx`), so the CNF has **exactly the same variables and clauses** as in mode 13. Every history passes every rotation once, so all histories share the denominator $D$ and Ganak only counts numerators.
4. **Solve.** `eq.py` writes the identity-check CNF(s), runs `ToolInvocation --npolyvars N file`, and collects the solver output in temporary files (not pipes).
5. **Decide.** Mode 13: reduce mod $z_0^4+1$ and compare with $c$. Mode 3: reduce mod $x_0^4+1$ and compare with $c\,D$ in one pass over the terms (`tangent.decide_tangent`; $D$ is never expanded). Both comparisons are exact; there is no tolerance.

Why mode 3 is sound: $x=\tan(\beta/2)$ misses only $\beta=\pi$, and a polynomial identity that holds on a dense set holds everywhere. The sum over histories ending where they started equals $\lvert\mathrm{tr}\,U\rvert^2\cdot D$, which is $4^nD$ exactly when the miter $U$ is the identity up to a phase.

---

## 5. File map

| file | role |
|---|---|
| `quokka_sharp/encoding/poly.py` | exact sparse polynomials (`Fraction` coefficients), the writer for Ganak's syntax, readers for the solver output (one pass, chunked for large files) |
| `quokka_sharp/encoding/laurent.py` | z-scheme building blocks ($\cos,\sin,1/\sqrt2$, `get_result_laurent`); re-exports `poly.py` for backwards compatibility |
| `quokka_sharp/encoding/tangent.py` | x-scheme: `rot_weights`, `T_WEIGHT`, `count_sym_gates`, `denominator`, `decide_tangent(reduced, counts, n, scale)`, `identity_residual` |
| `quokka_sharp/encoding/param_angle.py`, `param_normalise.py` | exact angles and the normaliser (shared by modes 13 and 3) |
| `quokka_sharp/encoding/pauli2cnf_py_codegen.py` | **generator** of `pauli2cnf.py` (edit this, then regenerate) |
| `quokka_sharp/encoding/pauli2cnf.py` | generated Pauli-basis encoder with the mode-aware weights |
| `quokka_sharp/encoding/cnf.py` | CNF object and the weight writers for modes 6, 13 and 3 |
| `quokka_sharp/eq.py` | solver call, output collection, verdicts for all three modes and all check types |
| `quokka_sharp/functionalities.py` | public `eq`, `sim`, `syn`, `verify`; parametric circuits are normalised on the miter |
| `quokka_sharp/config.py` | configuration; `GANAK_MODES = {3, 6, 7, 13}` |

Regenerate the encoder after editing the generator (needs `sympy`):

```bash
cd quokka_sharp/encoding
python pauli2cnf_py_codegen.py > pauli2cnf.py
```

---

## 6. Limits and messages

* Parametric circuits: Pauli basis only; only `rx`/`ry`/`rz` take angles; angles must be exact affine expressions; constants must be multiples of $\pi/4$.
* Modes 13 and 3: no float angles; mode 3 does not support the computational basis.
* `eq()` returns `"TIMEOUT"` when `TIMEOUT` is exceeded. Failures inside the solver run (for example a float angle in a symbolic mode) are printed and returned as `"ERROR - unknown error"`.
* Guards that raise: parametric circuit with `basis="comp"` (`NotImplementedError`); parametric circuit with a solver mode other than 3 or 13 (`ValueError`); computational basis in mode 3 (`ValueError`); `NormaliseError` for constants that are not multiples of $\pi/4$; `ParamAngleError` for non-affine or undeclared angles.
* GPMC has not been tested with this branch.

---

## 7. Costs (trends)

The cost is dominated by the **size of the polynomial Ganak prints**, not by the CNF, whose size is identical in modes 13 and 3. Timings depend on the machine and on the Ganak build; what holds in general:

* **Depth (more parameters, or more uses of a parameter).** The output of both symbolic modes grows exponentially with the number of parameters. For an equivalent pair mode 3 grows by a fixed factor per parameter, because its answer has exactly $\prod_j(M_j+1)$ terms; mode 13 prints noticeably more terms for the same circuits and its growth per extra parameter keeps increasing. Consequently mode 13 reaches the time limit at smaller circuits than mode 3, and its output files and memory use grow much faster.
* **Width.** Adding qubits that are only touched by Clifford gates does not change the polynomial and has almost no effect on the run time.
* **T gates.** They add powers of $x_0$ (or $z_0$) that appear as separate raw terms and merge after the reduction. The more T gates a circuit has, the smaller mode 3's advantage over mode 13 becomes.
* **Inequivalent pairs** cost about the same as equivalent ones: the solver always counts the full polynomial. Only the verdict differs.
* **Memory** follows the size of the solver output; very large symbolic runs need a lot of it.

Reducing the number of rotation gates per parameter before encoding (for example by merging adjacent rotations) would shrink the output in both symbolic modes.

---

## 8. Reference material

A reference notebook that walks through all three modes exists; it is not part of the package and is not needed to use it. To run it, keep it in a directory that contains your three configuration files (`config.json`, `config_m13.json`, `config_m3.json`).

---

## 9. Troubleshooting

| symptom | cause and fix |
|---|---|
| `ValueError: Unsupported ganak mode ...` | the mode in `ToolInvocation` is not in `GANAK_MODES` (`{3, 6, 7, 13}`) |
| `"ERROR - unknown error"` for a parametric circuit | read the line printed above it: float angle, or a weight that is not an exact rational |
| `symbolic weights need ganak --mode=13 ... or --mode=3` | a parametric circuit was run with a numeric configuration; switch `QUOKKA_CONFIG` and call `qc.reload_config()` |
| `MCError: Model counter produced no parseable result` (mode 6) | the `GetResult` regex does not match; it needs four backslashes in JSON, see the main README |
| a run reports `TIMEOUT` although the solver is fast | old pipe-based output handling; this branch collects the output in temporary files, make sure you run this version of `eq.py` |
| very large outputs / memory | use mode 3 (it prints fewer terms for the same circuits), or reduce the number of rotation gates per parameter before encoding |
