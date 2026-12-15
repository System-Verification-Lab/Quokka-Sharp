import copy
import os
import random
import tempfile
from subprocess import PIPE, Popen
import traceback
import time, signal
from .encoding.cnf import CNF
from .encoding import laurent   # ANGLE/PARAM EXTENSION: exact Laurent-polynomial results (ganak mode 13)
from .encoding import poly, tangent   # ANGLE/PARAM EXTENSION: exact polynomial results (ganak mode 3, tangent scheme)
from .utils.utils import parse_wmc_result
from .utils.timeout import timeout, TimeoutException
from . import config as qc

from decimal import Decimal, getcontext



procdict = {}

# define Python user-defined exceptions
class InvalidProcessNumException(Exception):
    "Raised when the process number is invalid"
    pass


def get_result(result, expected_prob, sqaure, epsilon):

    """
    Analyse the weighted model counting result to decide the circuits are equivalent or not:
    if the result matches the expected probablity then the circuits are equivalent otherwise they are not.
    Args:
        result                :  the output of the weighted model counter
        expected_prob         :  the expected probablity before normalization, where the probability P = 2^n in computational basis and P = 4^n in Pauli basis
        sqaure                :  if it is true, we take square o the absolute value of the probablity, and if it is false, we take the absolute value of the original value.
    Returns:
        True if the circuits are equivalent otherwise False
    """

    # Global constants from config
    DEBUG           = qc.CONFIG["DEBUG"]
    FPE             = qc.CONFIG["FPE"]
    precision       = qc.CONFIG["Precision"]

    getcontext().prec = precision
    prob = parse_wmc_result(result, sqaure)
    if DEBUG: print("probability:", prob)
    if abs(prob - expected_prob) < (expected_prob * (Decimal(FPE) + Decimal(epsilon))):
        return True
    else:
        return False

def get_result_tangent(result, cnf, expected):
    """
    ANGLE/PARAM EXTENSION (ganak mode 3, tangent scheme): exact decision for the symbolic checks.
    The solver returns the numerator N(x) of the miter's count; the circuits are equivalent for all parameter
    values iff N = c * prod_j (1 + x_j^2)^M_j, where M_j is the number of rotation gates with symbol j and c is the
    constant the numeric flow expects for the same check (4^n cyclic, 2n cyclic_linear, 3^n cyclic_noY, 1 per file for linear).
    Args:
        result    :  the output of ganak --mode=3 (bytes or str)
        cnf       :  the encoded CNF object (gives n and the normalised miter circuit)
        expected  :  the constant c (expected_prob of CheckEquivalence)
    Returns:
        True if the circuits are equivalent for all parameter values otherwise False
    """
    reduced = poly.reduce_stream(poly.poly_text(result, poly.MARKER_POLY), "x")
    counts = tangent.count_sym_gates(cnf.circuit.circ)
    if qc.CONFIG["DEBUG"]: print("mode 3: terms =", len(reduced), " M_j =", counts, " c =", expected)
    return tangent.decide_tangent(reduced, counts, cnf.n, scale=int(expected))

def basis(i, Z_or_X, cnf:'CNF', cnf_file_root):
    """
    Create cnf file for each of the basis in the linear check
    Args:
        i         :  the index of the qubit
        Z_or_X    :  True if in Z basis otherwise in X basis
        cnf       :  the encoded CNF object of a circuit
        cnf_file_root : the path where the current cnf file will be stored.
    Returns:
        cnf_file  :  the path of the generated cnf file
    """
    cnf_temp = copy.deepcopy(cnf)
    cnf_temp.rightProjectZXi(Z_or_X, i)
    cnf_temp.leftProjectZXi(Z_or_X, i)

    cnf_file = os.path.join(cnf_file_root, "quokka_eq_check_"+ ("Z" if Z_or_X else "X") + str(i) + ".cnf")
    cnf_temp.write_to_file(cnf_file)
    return cnf_file

def identity_check(cnf:'CNF', cnf_file_root, constrain_2n = False, constrain_no_Y = False):
    """
    Add idenity clauses to the encoding
    Args:
        cnf       :  the encoded CNF object of a circuit
        cnf_file_root : the path where the current cnf file will be stored.
        constrain_2n: True if the user is performing linear check otherwise false
        constrain_no_Y: True if omit Pauli strings containing Y  otherwise False
    Returns:
        cnf_file  :  the path of the generated cnf file
    """
    cnf_temp = copy.deepcopy(cnf)
    cnf_temp.add_identity_clauses(constrain_2n = constrain_2n, constrain_no_Y = constrain_no_Y)

    cnf_file = os.path.join(cnf_file_root, f"quokka_eq_check_identity_{random.random()}.cnf")
    cnf_temp.write_to_file(cnf_file)
    return cnf_file

def CheckEquivalence(cnf: 'CNF', cnf_file_root = tempfile.gettempdir(), check = "cyclic", N=16, epsilon = 0):
    """
    Check if the given circuit is equivalent to the identity
    Args:
        cnf             : the encoded cnf of the given circuit
        cnf_file_root   : the path where the all cnf files are stored.
        check           : types of equivalence checking encoding: either cyclic or linear
        N               : the number of threads running in parral (only useful when checking type is linear)
    Returns:
        True if the circuits are equivalent otherwise False
    """
    global procdict  # make sure handler sees this

    # Global constants from config
    DEBUG           = qc.CONFIG["DEBUG"]
    TIMEOUT         = qc.CONFIG["TIMEOUT"]
    tool_invocation = qc.CONFIG["ToolInvocation"]
    precision       = qc.CONFIG["Precision"]

    getcontext().prec = precision

    # ANGLE/PARAM EXTENSION: the tangent scheme (ganak --mode=3) decides N = c * D exactly for every check type
    # (c = 4^n cyclic, 2n cyclic_linear, 3^n cyclic_noY, 1 per file for linear); it works on the Pauli basis only
    if cnf.ganak and cnf.mode == 3 and cnf.computational_basis:
        raise ValueError("ganak --mode=3 (symbolic, tangent scheme) supports the Pauli basis only")

    def kill_all_groups(procdict, sig):
        for p in list(procdict.values()):
            try:
                os.killpg(p.pid, sig)
            except Exception:
                pass

    def reap_all(procdict):
        for p in list(procdict.values()):
            try:
                p.communicate(timeout=0.2)
            except Exception:
                pass


    if DEBUG: print()
    if DEBUG: print(f"comp: {cnf.computational_basis}, check: {check}")

    try:
        cnf_file_list = []
        procdict = {}

        deadline = time.monotonic() + TIMEOUT

        def cleanup():
            """
            Cleanup handler invoked on timeout or early termination.

            Terminates all remaining subprocesses by killing their
            entire process groups, then reaps them.
            """
            kill_all_groups(procdict, signal.SIGTERM)
            time.sleep(0.2)
            kill_all_groups(procdict, signal.SIGKILL)
            reap_all(procdict)
            procdict.clear()

        with timeout(TIMEOUT, on_timeout=cleanup):
            if check == "cyclic":
                if N > 1:
                    raise InvalidProcessNumException
                cnf_file_list.append(identity_check(cnf, cnf_file_root, constrain_2n = False))
                if cnf.computational_basis:
                    expected_prob = Decimal(2**cnf.n)
                    expected_abs_value = False
                else:
                    expected_prob = Decimal(4**cnf.n)
                    expected_abs_value = False
            elif check == "cyclic_linear":
                if N > 1:
                    raise InvalidProcessNumException
                cnf_file_list.append(identity_check(cnf, cnf_file_root, constrain_2n = True))
                expected_prob = Decimal(2*cnf.n)
                expected_abs_value = False
            elif check == "cyclic_noY":
                if N > 1:
                    raise InvalidProcessNumException
                cnf_file_list.append(identity_check(cnf, cnf_file_root, constrain_no_Y = True))
                expected_prob = Decimal(3**cnf.n)
                expected_abs_value = False
            elif check == "linear":
                if cnf.computational_basis:
                    assert False, "2n check is not supported for computational basis"
                else:
                    for i in range(cnf.n):
                        cnf_file_list.append(basis(i, True, cnf, cnf_file_root))
                        cnf_file_list.append(basis(i, False, cnf, cnf_file_root))
                    expected_prob = 1
                    expected_abs_value = False
            else:
                raise ValueError(f"Invalid check type {check}")
            if DEBUG: print(f"expected: {expected_prob}")

            result = True
            tool_command = tool_invocation.split(' ')
            # parallel processes
            # N = 16
            while True:
                procdict = {}
                outfiles = {}   # ANGLE/PARAM EXTENSION
                length = len(cnf_file_list)
                for i in range(min(N, length)):
                    cnf_file = cnf_file_list[i]
                    # ANGLE/PARAM EXTENSION: ganak modes 13 (z0..z_m) and 3 (x0..x_m) need the number of polynomial variables
                    extra_args = ["--npolyvars", str(cnf.npolyvars)] if (cnf.ganak and cnf.mode in (3, 13)) else []
                    tool_file_command = tool_command + extra_args + [cnf_file]

                    if DEBUG: 
                        print(" ".join(tool_file_command))

                    # ANGLE/PARAM EXTENSION: collect solver output in temp files instead of pipes. A pipe holds only ~64 KB; a
                    # larger result (e.g. a big Laurent polynomial) blocks the solver on write while this loop merely polls
                    # waitpid, so the run looked like a timeout.
                    out_f, err_f = tempfile.TemporaryFile(), tempfile.TemporaryFile()
                    p = Popen(tool_file_command, stdout=out_f, stderr=err_f, start_new_session=True)
                    procdict[p.pid] = p
                    outfiles[p.pid] = (out_f, err_f)

                if len(procdict) == 0:
                    break

                while procdict:
                    # Enforce a single shared timeout for all subprocesses
                    if time.monotonic() > deadline:
                        cleanup()
                        return "TIMEOUT"

                    #  Non-blocking wait: allows periodic timeout checks
                    pid, _ = os.waitpid(-1, os.WNOHANG)
                    if pid == 0:
                        # No subprocess has exited yet
                        time.sleep(0.05)
                        continue
                    p = procdict.get(pid)

                    if p is None:
                        # Reaped an unrelated child process
                        continue

                    out_f, err_f = outfiles.pop(pid)   # ANGLE/PARAM EXTENSION: read the solver output back from the temp files
                    out_f.seek(0); err_f.seek(0)
                    out, err = out_f.read(), err_f.read()
                    out_f.close(); err_f.close()
                    if cnf.ganak and cnf.mode == 13:
                        # ANGLE/PARAM EXTENSION: exact comparison of the polynomial (mod z0^4 + 1) with the expected constant
                        result = laurent.get_result_laurent(out, expected_prob, qc.CONFIG["GetResult"])
                    elif cnf.ganak and cnf.mode == 3:
                        # ANGLE/PARAM EXTENSION: exact comparison of the numerator polynomial with c * prod (1 + x_j^2)^M_j
                        result = get_result_tangent(out, cnf, expected_prob)
                    else:
                        result = get_result(out, expected_prob, expected_abs_value, epsilon)

                    if result != True:
                        # Early termination: kill all remaining subprocesses
                        cleanup()
                        return result

                    procdict.pop(pid, None)

                if length > N:
                    cnf_file_list = cnf_file_list[N: length]
                else:
                    break
            return result
    except TimeoutException:
        return "TIMEOUT"
    except InvalidProcessNumException:
        return "ERROR - bad process number"
    except Exception as e:
        print(e)
        return "ERROR - unknown error"
    finally:
        # Final safety net: ensure no subprocess survives this function.
        try:
            kill_all_groups(procdict, signal.SIGKILL)
            reap_all(procdict)
        except Exception:
            pass
        procdict = {}
