# PQC: equivalence checking of parametric circuits (Quokka-Sharp, branch `PQC`)

A short user guide for the parametric extension. It assumes you have read the main `README.md` (installation of the library, solvers, `QUOKKA_CONFIG`). This page only covers what is new.

**What it does.** `functionalities.eq` can now decide whether two circuits that contain *symbolic* rotation angles are equivalent **for all parameter values at once**, using Ganak's mode 13 (multivariate Laurent polynomials over the rationals). The numeric flow (Ganak mode 6) is unchanged.

**What it does not do (yet).** Pauli basis only; only `rx`, `ry`, `rz` can be parametric; angle constants must be multiples of $\pi/4$; no float rotation angles in mode 13; `cyclic` is the only check type tested for parametric circuits; GPMC has not been tested with this extension.

---

## 1. Requirements

| Need | Notes |
|---|---|
| Quokka-Sharp from the `PQC` branch | reinstall after pulling: `pip install ./quokka_sharp --force-reinstall` |
| A Ganak build with `--mode=13` and `--npolyvars` | tested with Ganak v2.10.1; check with `ganak --help`. The 2.4.4 release linked in the main README was not tested with this extension |
| `numpy` | only for the oracle in the example notebook |
| `qiskit` | optional (one cross-check cell in the notebook) |
| `sympy` | only if you regenerate `pauli2cnf.py` (see section 8) |

## 2. Two configuration files

The solver mode is chosen **purely by the config file**. Keep one file per mode and point `QUOKKA_CONFIG` at the one you want.

`config.json` (numeric, mode 6):

```json
{
  "DEBUG": false,
  "TIMEOUT": 60,
  "ToolInvocation": "/path/to/ganak --mode=6 --verb=0",
  "GetResult": "c s exact quadruple float (.+?)\\\\nc",
  "FPE": 1e-06
}
```

`config_m13.json` (parametric, mode 13):

```json
{
  "DEBUG": false,
  "TIMEOUT": 120,
  "ToolInvocation": "/path/to/ganak --mode=13 --verb=0",
  "GetResult": "c s exact laurent (.+?)\\\\nc",
  "FPE": 1e-06
}
```

* `--verb=0` is important: it keeps Ganak's output small. Do **not** add `--npolyvars` to the file; `eq.py` appends `--npolyvars N` itself (`N = 1 + number of parameters`).
* In mode 13 the `GetResult` regex is not used any more (the result line is located directly); the key is kept for compatibility. The JSON escaping note in the main README still applies to mode 6 (four backslashes).
* `TIMEOUT` is in seconds and covers CNF writing plus the solver. Large parametric miters need more than the default (see section 6).

Select a configuration **before** importing `quokka_sharp`:

```bash
export QUOKKA_CONFIG=/path/to/config_m13.json
```

Inside a notebook you can also switch at run time:

```python
import os, quokka_sharp.config as qc
os.environ["QUOKKA_CONFIG"] = "/path/to/config_m13.json"
qc.reload_config()
print(qc.CONFIG["ToolInvocation"], qc.solver_info().mode)   # should say mode 13
```

## 3. Writing parametric circuits

Parameters are declared as QASM3 `input` variables and used in `rx`/`ry`/`rz` angles:

```qasm
OPENQASM 3.0;
include "stdgates.inc";
input float[64] _t_0_;
input float[64] _t_1_;
qubit[2] q;
ry(_t_0_) q[0];
rz(2*_t_1_ - _t_0_/2 + pi/4) q[1];
cx q[0], q[1];
```

Rules:

* **Parameters are matched by name** across the two circuits. The same function written with different names (`_t_0_` vs `_u_0_`) is treated as a different function of different variables, and the check answers `False`.
* Angles are **exact affine expressions**: integer or rational multiples of parameters, plus a rational multiple of `pi`, plus constants. Parentheses and division by numbers are fine (`(_t_0_ + pi/4)/2`); products of parameters are not.
* A constant must be a multiple of $\pi/4$ (it becomes T/S/Z gates). Anything else, e.g. `pi/8`, raises `NormaliseError`; nothing is approximated.
* Every parameter used in an angle must be declared. Files without `input` lines are ordinary numeric circuits.
* Non-parametric Clifford+T circuits also work in mode 13 (exact weights). A numeric rotation like `rz(0.3)` does not (use mode 6 for those).

## 4. Running an equivalence check

```python
from quokka_sharp.functionalities import functionalities

res = functionalities.eq("circuit1.qasm", "circuit2.qasm",
                         basis="pauli",     # parametric circuits: Pauli basis only
                         check="cyclic",    # the tested check type for parametric circuits
                         N=1)
# True  -> equivalent for ALL parameter values
# False -> not equivalent (for some parameter values)
# "TIMEOUT" | "MEMOUT" | "ERROR - ..." (see section 7)
```

The equivalence criterion is exact: Ganak returns a polynomial; after the reduction $z_0^4=-1$ it must equal the constant $4^n$. There is no tolerance (`FPE` is not used in mode 13).

## 5. What happens inside (one paragraph per step)

| Step | Where | What |
|---|---|---|
| parse | `encoding/qasm_parser.py`, `param_angle.py` | reads `input` declarations; angles become exact `Angle` objects |
| miter | `functionalities.py` | $C_1\,C_2^\dagger$; both circuits' parameter lists are merged |
| normalise | `encoding/param_normalise.py` | one 1-based registry over both circuits (index 0 is reserved for $z_0=e^{i\pi/4}$), denominators cleared across both circuits, $\pi/4$ constants turned into Clifford+T gates, rotations turned into `Sym` gates |
| encode | `encoding/cnf.py`, `pauli2cnf.py` | $\cos\beta=(z+z^{-1})/2$, $\sin\beta=-\tfrac{i}{2}(z-z^{-1})$, $1/\sqrt2=(z_0+z_0^{-1})/2$ as Laurent-polynomial weights; both literal polarities are always written |
| solve | `eq.py` | runs Ganak with `--npolyvars N`; output is collected through files, not pipes |
| decide | `encoding/laurent.py` | one-pass reduction modulo $z_0^4+1$ and exact comparison with $4^n$ |

## 6. Expectations: how big can it get?

The cost is driven by the **number of symbolic parameters $m$**, not by qubits or T gates. Ganak's raw polynomial is not reduced modulo $z_0^4+1$, and it grows roughly $3\times$ per extra parameter. Measured on a laptop for a 2-qubit EfficientSU2 miter (your numbers will differ):

| Parameters | Circuit vs itself | Circuit vs itself + 1 T gate |
|---|---|---|
| 8 | 0.3 s (1.8 MB of solver output) | 0.4 s |
| 10 | 1.8 s | 5 s (86 MB) |
| 11 | 6 s (103 MB, 1.8M terms) | 15 s (231 MB, 4M terms, about 1 GB RAM) |

Width and T-count are comparatively cheap: 10 qubits with 20 T gates per circuit and 2 parameters took about 8 s. Rules of thumb: up to about 10 parameters is comfortable; 11 to 12 needs a larger `TIMEOUT` and memory; beyond that the output explodes. Set `TIMEOUT` accordingly in `config_m13.json`.

## 7. Messages you may see

| Message | Meaning / fix |
|---|---|
| `NormaliseError: constant part of ... is not a multiple of pi/4` | use $\pi/4$ multiples only |
| `ParamAngleError: non-affine product ...` / `undeclared parameter ...` | angles must be affine in the declared parameters |
| `NotImplementedError: parametric circuits are only supported in the Pauli basis` | use `basis="pauli"` |
| `ValueError: parametric circuits need ganak --mode=13 ...` | the active config is not a mode 13 config (check `QUOKKA_CONFIG`) |
| `mode 13 weight coefficient ... looks like a float approximation` then `ERROR - unknown error` | a numeric rotation angle (e.g. `rz(0.3)`) was used in mode 13 |
| `TIMEOUT` | raise `TIMEOUT`, or reduce the number of parameters |
| `Model counter produced no parseable result` | Ganak printed no result line: check the binary path and that your build supports `--mode=13` / `--npolyvars` |
| Ganak error "variable ... out of range" | `--npolyvars` too small; do not override it in the config |

## 8. For developers

* `encoding/pauli2cnf.py` is generated. Edit `pauli2cnf_py_codegen.py` and regenerate with `python3 pauli2cnf_py_codegen.py > pauli2cnf.py`. The generator emits the symbolic-weight helpers; regenerating reproduces the committed file exactly.
* The solver output is read through temporary files (a pipe holds only about 64 KB and used to cause false `TIMEOUT`s for large results); this applies to all solver modes.
* After changing core files, reinstall: `pip install ./quokka_sharp --force-reinstall`.

## 9. Try it

The notebook `quokka_mode6_mode13_tour.ipynb` walks through everything above: both configs, the numeric flow, each pipeline step on a 2-qubit EfficientSU2 and an equivalent and two inequivalent variants, and stress tests. Put `config.json` and `config_m13.json` next to it. `QUICK = True` in its first cell gives a fast first run.

## 10. Planned

A real (tangent half-angle) substitution that removes $z_0$ and most of the post-processing, and integer-coefficient weights.
