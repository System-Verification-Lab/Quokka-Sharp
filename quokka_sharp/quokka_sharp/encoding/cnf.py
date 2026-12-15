import copy
from itertools import product
import numpy as np
from decimal import Decimal

from .qasm_parser import Circuit
from .utils import rlist
from .. import config as qc
from .poly import Poly, weight_to_poly   # ANGLE/PARAM EXTENSION: exact polynomial weights for ganak --mode=13 (Laurent) and --mode=3 (ordinary)

DEBUG           = qc.CONFIG["DEBUG"]

# TODO: all functions that include "*syn*", "measurement", "project*" "precondition", "postcondition"... in their names can be ignored.
# Only work in computational basis branch self.computational_basis = false

class Variables:
    """
    Class to manage the variables of the CNF encoding.
    """
    def __init__(self, cnf: 'CNF', computational_basis=False, unitary_encoding = False, Unitary = None):
        """
        Args:
            cnf (CNF): The CNF object to which the variables belong.
            computational_basis (bool): If True, the variables are in the computational basis, otherwise in the Pauli basis.
            unitary_encoding (bool): If True, the variables are in the unitary encoding.
            Unitary (np.ndarray): The unitary matrix to be encoded.
        """
        self.cnf = cnf
        self.n = cnf.n + cnf.ancillas
        self.i = -1 # HACK: only for unweighted
        self.r = -1 # HACK: only for unweighted
        self.u = -1 # HACK: only for unweighted
        self.Udim = 2 ** self.n
        self.var = 0
        self.XVar = []
        self.ZVar = []
        self.RVar = []
        self.UVar = []
        self.IVar = []
        self.DVar = []
        self.computational_basis = computational_basis
        self.x = []
        if not self.computational_basis:
            self.z = []
        for i in range(self.n):
            xnew = self.add_var()
            self.x.append(xnew)
            self.XVar.append(xnew)
            if not self.computational_basis:
                znew = self.add_var()
                self.z.append(znew)
                self.ZVar.append(znew)
            if i >= cnf.n: # ancilla init I
                cnf.add_clause([-self.x[-1]])
                if not self.computational_basis:
                    cnf.add_clause([-self.z[-1]])
        if unitary_encoding:
            self.Unitaryvar = [[0 for _ in range(self.Udim)] for _ in range(self.Udim)]
            Udim = self.Udim
            for i in range(Udim):
                for j in range(Udim):
                    self.Unitaryvar[i][j] = self.add_var()
                    if Unitary[i][j] == 0:
                        self.cnf.add_clause([-self.Unitaryvar[i][j]])
                    else:
                        if Unitary[i][j].imag == 0:
                            self.cnf.add_weight(self.Unitaryvar[i][j], Unitary[i][j].real, 1)
                        else:
                            self.cnf.add_weight(self.Unitaryvar[i][j], complex(Unitary[i][j].real, Unitary[i][j].imag), 1)
    def copy(self):
        """
        Create a deep copy of the Variables object.
        Returns:
            Variables: A deep copy of the Variables object.
        """
        cnf = self.cnf
        var = self.var
        self.cnf = None
        self_copy = copy.deepcopy(self)
        self.cnf = cnf
        self_copy.cnf = cnf
        self_copy.var = var
        return self_copy

    def add_var(self):
        """
        Add a new variable to the CNF encoding.
        Returns:
            int: The new variable index.
        """
        self.var += 1
        return self.var

    def measurement(self, basis, prepend=False):
        """
        Add a measurement clause to the CNF encoding.
        Args:
            basis (str or dict): The measurement basis. Can be "allzero", "firstzero", or a dictionary specifying the measurement. 
            - "allzero": All qubits are measured in the |0> state.
            - "firstzero": The first qubit is measured in the |0> state, and the rest are measured in the I state.
            - dict: A dictionary specifying the measurement for each qubit e.g. {0: 1, 1: 0} means qubit 0 is measured in the |1> state and qubit 1 in the |0> state.
            prepend (bool): If True, the clause is added at the beginning of the CNF encoding, otherwise at the end.
        """
        n = self.n
        if basis == "allzero":
            for i in range(self.n):
                self.cnf.add_clause([-self.x[i]], prepend)
            if self.computational_basis:
                self.cnf.square_result = True
            else:
                self.normalize(n)
        elif basis == "firstzero":
            self.cnf.add_clause([-self.x[0]], prepend, comment="firstzero mesurment")
            if self.computational_basis:
                circuit_copy = copy.deepcopy(self.cnf.circuit)
                circuit_copy.dagger()
                self.cnf.encode_circuit(circuit_copy)
                self.cnf.add_identity_clauses()
            else:
                for i in range(1, self.n):
                    self.cnf.add_clause([-self.x[i]], prepend)
                    self.cnf.add_clause([-self.z[i]], prepend)
                self.normalize(1)
        elif type(basis) == dict:
            self.projector(basis, var_curr=self.var, prepend=False)
            self.normalize(len(basis))
        else:
            Exception("Please choose firstzero, allzero or a list of qubits measurement")

    def normalize(self, inc):
        """
        Increase CNF normalization factor by inc.
        """
        if self.computational_basis == False:
            self.cnf.power_two_normalisation += inc
            
    def projectAllZero(self, prepend=False):
        """
        Add a clause to project all qubits to the |0> state.
        Args:
            prepend (bool): If True, the clause is added at the beginning of the CNF encoding, otherwise at the end.
        """
        for i in range(self.n):
            self.cnf.add_clause([-self.x[i]], prepend)

    def projectZXi(self, Z_or_X, idx, prepend=False):
        """
        Add a clause to project a specific qubit to the X or Z state and the rest to I state.
        Args:
            Z_or_X (bool): If True, project to Z basis, otherwise to X.
            idx (int): The index of the qubit to project.
            prepend (bool): If True, the clause is added at the beginning of the CNF encoding, otherwise at the end.
        """
        assert(not self.computational_basis)
        if Z_or_X:
            off_var = self.x; on_var = self.z
        else:
            on_var = self.x; off_var = self.z
        for i in range(self.n):
            self.cnf.add_clause([-off_var[i]], prepend)
            if i == idx:
                self.cnf.add_clause([on_var[i]], prepend)
            else:
                self.cnf.add_clause([-on_var[i]], prepend)

    def projectPauli(self, spec, prepend):
        assert(not self.computational_basis)
        x = self.x
        z = self.z
        qubitset = list(spec.keys())
        for i in range(self.n):
            if i in qubitset:
                if spec[i] == "X":
                    self.cnf.add_clause([x[i]], prepend)
                    self.cnf.add_clause([-z[i]], prepend)
                elif spec[i] == "Y":
                    self.cnf.add_clause([x[i]], prepend)
                    self.cnf.add_clause([z[i]], prepend)      
                elif spec[i] == "Z":
                    self.cnf.add_clause([-x[i]], prepend)
                    self.cnf.add_clause([z[i]], prepend)  
                elif spec[i] == "I":
                    self.cnf.add_clause([-x[i]], prepend)
                    self.cnf.add_clause([-z[i]], prepend)   
            else:
                self.cnf.add_clause([-x[i]], prepend)
                self.cnf.add_clause([-z[i]], prepend)
            

    def projector(self, spec, var_curr, prepend):
        """
        Add a projector clause to the CNF encoding.
        Args:
            spec (dict): A dictionary specifying the projector. The keys are qubit indices and the values are 0 or 1.
            prepend (bool): If True, the clause is added at the beginning of the CNF encoding, otherwise at the end.
        """
        x = self.x
        qubitset = list(spec.keys())
        
        var_increase = 0
        
        if self.computational_basis:
            # precondition
            for i in qubitset: 
                if spec[i] == 0: 
                    self.cnf.add_clause([-x[i]], prepend)
                else:
                    self.cnf.add_clause([x[i]], prepend)
            if not prepend:
                circuit_copy = copy.deepcopy(self.cnf.circuit)
                circuit_copy.dagger()
                self.cnf.encode_circuit(circuit_copy)
                self.cnf.add_identity_clauses()
        else:
            z = self.z
            for i in range(self.n):
                self.cnf.add_clause([-x[i]], prepend)
                if i in qubitset:
                    if spec[i] == 1:
                        var_curr += 1
                        var_increase += 1
                        R = var_curr
                            # X2CNF flip 1 to 0
                        self.cnf.add_weight(R, -1, 1)
                        # Equivalent(R, z[k])
                        self.cnf.add_clause([ R, -z[i]], prepend)
                        self.cnf.add_clause([-R,  z[i]], prepend)
                      
                else:
                    self.cnf.add_clause([-z[i]], prepend) 
        return var_increase           
    
    def encode_unitary_static(self, U):
        """
        Encode a unitary matrix into the CNF encoding.
        Args:
            U (np.ndarray): The unitary matrix to be encoded.
        """
        assert self.cnf.unitary_encoding
        assert U.shape[0] == U.shape[1]
        assert U.shape[0] == 2 ** self.n
        # is_unitary, num_qubits = check_unitary_and_qubits(U)           
        Udim = 2 ** self.n
        Uvar = [[0 for _ in range(Udim)] for _ in range(Udim)]
        for i in range(Udim):
            for j in range(Udim):
                Uvar[i][j] = self.add_var()
                if U[i][j] == 0:
                    self.cnf.add_clause([-Uvar[i][j]])
                else:
                    self.cnf.add_weight(Uvar[i][j], U[i][j], 1)
                # add weight Uvar[i][j] --- U[i][j] and not Uvar[i][j] --- 1        
                
class CNF:
    """
    Class to manage the CNF encoding of a quantum circuit.
    """
    def __init__(self, n = 0, ancillas=0, computational_basis=False, ganak = None, unitary_encoding = False, Unitary = None): #PATCH: changed ganak = None
        self.clause = 0
        self.n = n
        self.ancillas = ancillas
        self.circuit = None
        self.locked = False
        self.cons_list = []
        self.weights = rlist(None)
        self.power_two_normalisation = 0
        self.normalisation = 1
        self.computational_basis = computational_basis
        self.square_result = False
        self.syn_gate_layer = 0
        self.syn_gate_picking_vars_by_layer_and_gate = {}
        self.syn_gate_picking_vars = {}
        self.syn_projection_vars = set()
        self.npolyvars = 1   # ANGLE/PARAM EXTENSION: number of polynomial variables z0..z_m for ganak --npolyvars (mode 13)
        #self.ganak = ganak # PATCH - Removed
        self._ganak_override = ganak          # PATCH None = derive from ToolInvocation 

        self.unitary_encoding = unitary_encoding
        self.Unitary = Unitary
        if unitary_encoding:
            try: 
                is_unitary, num_qubits = check_unitary_and_qubits(Unitary)
            except:
                assert "Please give the matrix in np arrays"
            if not is_unitary:
                assert "The matrix is not unitary matrix!"
            else:
                self.n = num_qubits
                dim   = 2 ** num_qubits   
                
                self.vars = Variables(self, computational_basis, unitary_encoding, Unitary) # variables at timestep m (end of circuit)
                self.vars_init = self.vars.copy()     # variables at timestep 0             
                
                xbinary = generate_signed_combinations(self.vars.x)
                X = []
                for i in range(self.n):
                    Xnew = self.add_var()
                    X.append(Xnew)
                Xbinary = generate_signed_combinations(X)
            #   update the variables
                self.vars.x = X
                Ucons = []
                for i in range(dim):
                    for j in range(dim):
                        for var in xbinary[i]:
                            self.add_clause([var, - self.vars.Unitaryvar[i][j]])
                        for var in Xbinary[j]:
                            self.add_clause([var, - self.vars.Unitaryvar[i][j]])
                        Ucons.append(self.vars.Unitaryvar[i][j])
                self.add_clause(Ucons)  
        else:
            self.vars = Variables(self, computational_basis, unitary_encoding, Unitary) # variables at timestep m (end of circuit)
            self.vars_init = self.vars.copy()     # variables at timestep 0

    @property
    def ganak(self):
        if self._ganak_override is not None:
            return self._ganak_override
        return qc.solver_info().ganak

    @ganak.setter
    def ganak(self, value):
        self._ganak_override = value

    @property
    def mode(self):
        return qc.solver_info().mode

    
    @staticmethod
    def _is_zero_imag_part(value):
        if isinstance(value, Decimal):
            return value == 0
        return abs(value) < 1e-15

    def copy(self):
        """
        Create a deep copy of the CNF object.
        Returns:
            CNF: A deep copy of the CNF object.
        """
        assert self.vars.cnf == self
        assert self.vars_init.cnf == self
        self.vars.cnf = None
        self.vars_init.cnf = None
        new = copy.deepcopy(self)
        self.vars.cnf = self
        self.vars_init.cnf = self
        new.vars.cnf = new
        new.vars_init.cnf = new
        
        

    def finalize(self):
        """
        Finalize the CNF encoding by adding the final clauses and locking the object.
        """
        self.locked = True

    def leftProjectAllZero(self):
        """
        Add a clause to project the initial state of all qubits to |0>.
        """
        self.vars_init.projectAllZero(prepend=True)

    def leftProjectZXi(self, Z_or_X, i):
        """
        Add a clause to project the initial state of a specific qubit to X or Z and the rest to I.
        Args:
            Z_or_X (bool): If True, project to Z basis, otherwise to X.
            i (int): The index of the qubit to project.
        """
        assert(not self.computational_basis)
        self.vars_init.projectZXi(Z_or_X, i, prepend=True)

    def rightProjectAllZero(self):
        """
        Add a clause to project the final state (measurement) of all qubits to |0>, and finalize the CNF encoding.
        """
        if not self.locked:
            self.finalize()
        self.vars.projectAllZero()

    def rightProjectZXi(self, Z_or_X, i):
        """
        Add a clause to project the final state of a specific qubit to X or Z and the rest to I, and finalize the CNF encoding.
        Args:
            Z_or_X (bool): If True, project to Z basis, otherwise to X.
            i (int): The index of the qubit to project.
        """
        assert(not self.computational_basis)
        if not self.locked:
            self.finalize()
        self.vars.projectZXi(Z_or_X, i, prepend=True)        

    def precondition(self, spec):
        """
        Add a projector clause to the CNF encoding for the initial state.
        Args:
            spec (dict): A dictionary specifying the projector. The keys are qubit indices and the values are 0 or 1.
        """
        
        vals = set(spec.values())

        kind = (
            "bit"    if vals <= {0, 1} else
            "pauli"  if vals <= {"X", "Y", "Z", "I"} else
            "illegal"
        )
        var_curr = self.vars.var
        # precondition
        if kind == "bit":
            var_increase = self.vars_init.projector(spec, var_curr, prepend=True)
            # update var count incase precondition add var
            self.vars.var += var_increase
        elif kind == "pauli":
            self.vars_init.projectPauli(spec, prepend=True)
        else:
            raise ValueError("The specification is illegal.")
        
        
        
        # normalization
        if self.computational_basis:
            self.power_two_normalisation += self.n - len(spec)
        else:
            if kind == "bit":
                self.power_two_normalisation += len(spec)
            elif kind == "pauli":
                self.normalisation += len(spec)
    
    def postcondition(self, spec):
        """
        Add a projector clause to the CNF encoding for the final state.
        Args:
            spec (dict): A dictionary specifying the projector. The keys are qubit indices and the values are 0 or 1.
        """
        vals = set(spec.values())

        kind = (
            "bit"    if vals <= {0, 1} else
            "pauli"  if vals <= {"X", "Y", "Z", "I"} else
            "illegal"
        )
        var_curr = self.vars.var
        # postcondition
        if kind == "bit":
            var_increase = self.vars.projector(spec, var_curr, prepend=False)
            self.vars.var += var_increase
        elif kind == "pauli":
            self.vars.projectPauli(spec, prepend=False)
        else:
            raise ValueError("The specification is illegal.")    
        # if not self.computational_basis:
        #     self.power_two_normalisation -= len(spec)
        if not self.locked:
            self.finalize()
    def add_identity_clauses(self, constrain_2n = False, constrain_no_Y = False):
        """
        Add clauses dictating that the initial state matches the final state.
        Args:
            constrain_2n (bool): If True, limit the initial states to the 2*n states of single X or single Z.
            constrain_no_Y (bool): If True, limit the initial state to I, X or Z (no Y). 
            # no sense using both
        """
        assert(self.vars.n == self.vars_init.n)
        assert not (constrain_2n and constrain_no_Y)
        for i in range(self.vars.n):
            self.add_clause([ self.vars.x[i], -self.vars_init.x[i]])
            self.add_clause([-self.vars.x[i],  self.vars_init.x[i]])
            if not self.computational_basis:
                self.add_clause([ self.vars.z[i], -self.vars_init.z[i]])
                self.add_clause([-self.vars.z[i],  self.vars_init.z[i]])
        if constrain_2n:
            if not self.computational_basis:
                from .pauli2cnf import pauli2cnf as to_CNF
                to_CNF.AMO(self, self.vars_init.x+self.vars_init.z)
            else: 
                assert False, f"ERROR: identity with constrain_2n for computational_basis not suported"
        if constrain_no_Y:
            if not self.computational_basis:
                for i in range(self.vars.n):
                    self.add_clause([-self.vars_init.x[i], -self.vars_init.z[i]])
            else: 
                assert False, f"ERROR: identity with constrain_no_Y for computational_basis not suported"
        if not self.locked:
            self.finalize() 

    def add_measurement(self, basis):
        """
        Add a measurement clause to the CNF encoding (for the final state).
        Args:
            basis (str or dict): The measurement basis. Can be "allzero", "firstzero", or a dictionary specifying the measurement. 
            - "allzero": All qubits are measured in the |0> state.
            - "firstzero": The first qubit is measured in the |0> state, and the rest are measured in the I state.
            - dict: A dictionary specifying the measurement for each qubit e.g. {0: 1, 1: 0} means qubit 0 is measured in the |1> state and qubit 1 in the |0> state.
        """
        self.vars.measurement(basis, False) 
        if not self.locked:
            self.finalize() 

    def add_normalization(self):
        """
        Increment CNF normalization factor if a measurement is replaced by a controlled gate.
        """
        self.vars.normalize(1)
            
    def add_var(self, syn_gate_pick = False, Name ="UnNamed", bits = None, projection_var = False):
        """
        Add a new variable to the CNF encoding.
        Args:
            syn_gate_pick (bool): If True, the variable is used for gate-selcting in synthesis.
            Name (str): The name of the gate.
            bits (list): The qubit indices for the gate.
            projection_var (bool): If True, the variable is projected out of the CNF.
        Returns:
            int: The new variable index.
        """
        assert not (syn_gate_pick and projection_var)
        var = self.vars.add_var()
        if projection_var:
            self.syn_projection_vars.add(var)
        if syn_gate_pick:
            self.syn_gate_picking_vars[var] = {"Name": Name, "bits": bits, "layer": self.syn_gate_layer}
            if Name not in self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer]:
                self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer][Name] = {}
            if len(bits) == 1:
                self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer][Name][bits[0]] = var
            else:
                if bits[0] not in self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer][Name]:
                    self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer][Name][bits[0]] = {}
                self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer][Name][bits[0]][bits[1]] = var
        return var
    
    def get_syn_var_past_layer(self, Name ="UnNamed", bit = None, past=1):
        """
        Get the variable for a specific gate and qubit index in the past layer.
        Args:
            Name (str): The name of the gate.
            bit (int or list): The qubit index for the gate.
            past (int): The number of layers to look back.
        Returns:
            int: The variable index for the gate and qubit index in the past layer.
                if the variable does not exist, return 0.5, and assume it is false.
        """
        try:
            if type(bit) is int:
                return self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer-past][Name][bit]
            if type(bit) is list:
                return self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer-past][Name][bit[0]][bit[1]]
        except KeyError:
            return 0.5


    def add_clause(self, cons: list, prepend=False, comment=None):   
        """
        Add a clause to the CNF encoding.
        Args:
            cons (list): The clause to be added. Each element is an integer representing a variable.
            prepend (bool): If True, the clause is added at the beginning of the CNF encoding, otherwise at the end.
            comment (str): A comment to be added to the clause for debugging purposes (currently disabled since it causes problems for cnf solvers).
        # 0.5 is assumed to be false
        """
        if -0.5 in cons:
            # -0.5 is true, so the clause is satisfied and does not need to be added
            return
        if 0.5 in cons:
            # 0.5 is false, so the clause is a contradiction!
            raise KeyError("used an invalid past variable, and added its true literal to a clause")
        self.clause += 1
        constr = ''
        for i in range(len(cons)):
            assert type(cons[i]) is int
            constr += str(cons[i]) + " "
        constr = constr + "0"
        # if comment:  disabled since it causes problems with cnf solvers
        #     constr = constr + "\t\t// " +comment
        constr = constr + "\n"
        if prepend:
            self.cons_list.insert(0, constr)
        else:
            self.cons_list.append(constr)

    @staticmethod
    def _normalize_weight_types(weight, neg_weight):
        """
        Normalize weight and neg_weight to have the same type.
        Both must be either Decimal/real or complex.
        
        Args:
            weight: Weight value (int, float, Decimal, or complex)
            neg_weight: Negated weight value (int, float, Decimal, or complex)
            
        Returns:
            tuple: (normalized_weight, normalized_neg_weight) with consistent types
            
        Raises:
            TypeError: If types cannot be made consistent
        """
        if isinstance(weight, complex) and CNF._is_zero_imag_part(weight.imag):
            weight = weight.real
        if isinstance(neg_weight, complex) and CNF._is_zero_imag_part(neg_weight.imag):
            neg_weight = neg_weight.real

        # Convert to more specific types if needed
        is_weight_complex = isinstance(weight, complex)
        is_neg_weight_complex = isinstance(neg_weight, complex)
        
        print(is_weight_complex, is_neg_weight_complex)
        # If either is complex, convert both to complex
        if is_weight_complex or is_neg_weight_complex:
            if not is_weight_complex:
                if isinstance(weight, Decimal):
                    weight = complex(float(weight), 0)
                else:
                    weight = complex(weight, 0)
            if not is_neg_weight_complex:
                if isinstance(neg_weight, Decimal):
                    neg_weight = complex(float(neg_weight), 0)
                else:
                    neg_weight = complex(neg_weight, 0)
        else:
            # Both should be Decimal/real - convert to Decimal for consistency
            if not isinstance(weight, Decimal):
                weight = Decimal(weight)
            if not isinstance(neg_weight, Decimal):
                neg_weight = Decimal(neg_weight)
        
        return weight, neg_weight

    def add_weight(self, var, weight, neg_weight, comment=None):
        """
        Add a weight to a variable in the CNF encoding.
        Args:
            var (int): The variable index.
            weight: The weight to be added. May be Decimal or complex.
            neg_weight: The weight for the negated literal `-var`. May be Decimal or complex.
            comment (str): A comment to be added to the weight for debugging purposes (currently disabled since it causes problems for cnf solvers).
            
        Note:
            weight and neg_weight will be normalized to the same type:
            - Both become complex if either is complex
            - Both become Decimal otherwise
        """      
        # Normalize types to ensure consistency
        # weight, neg_weight = self._normalize_weight_types(weight, neg_weight)
        
        if var < len(self.weights) and self.weights[var] is not None:
            # Multiply existing (weight, neg_weight) tuple by new values
            old_w, old_nw = self.weights[var]
            if DEBUG:
                print(f"MULT ({var}):", old_nw * neg_weight, " ", old_w * weight)
            self.weights[var] = (old_w * weight, old_nw * neg_weight)
        else:
            # Store new (weight, neg_weight) tuple
            if DEBUG:
                print(f"ADD ({var}):", neg_weight, " ",  weight)
            self.weights[var] = (weight, neg_weight)
        # TODO: extend the weights here to symbolic weights

    def _weights_to_string(self, syntesis_fomat=False):
        """
        Serialize stored weights to CNF output lines.
        Args:
            syntesis_fomat (bool): If True, keep "complex" keyword for synthesis output format.
        Returns:
            str: Serialized weight lines.
        """
        lines = []
        for var, entry in enumerate(self.weights):
            if entry is None:
                continue
            weight, neg_weight = entry
            line = self.encode_weight(var, weight)
            lines.append(line)
            line = self.encode_weight(-var, neg_weight)
            lines.append(line)
        return ''.join(lines)

    @staticmethod
    def _ganak6_weight_line(var, weight):   # PATCH
        """Ganak mode 6 wants every weight as 'a + bi' / 'a - bi', also real-only ones."""
        re_part = weight.real if isinstance(weight, complex) else weight
        im_part = weight.imag if isinstance(weight, complex) else 0
        sign = "-" if im_part < 0 else "+"
        return f"c p weight {var} {re_part} {sign} {abs(im_part)}i 0\n"

    # ANGLE/PARAM EXTENSION
    @staticmethod
    def _ganak13_weight_line(var, weight):
        """Ganak mode 13 reads exact rationals / Laurent polynomials only (decimals are rejected by the solver)."""
        if isinstance(weight, complex) and abs(weight.imag) > 1e-15:
            raise NotImplementedError("complex weights (computational basis) are not supported in ganak mode 13")
        return f"c p weight {var} {weight_to_poly(weight).as_str()} 0\n"

    # ANGLE/PARAM EXTENSION
    @staticmethod
    def _ganak3_weight_line(var, weight):
        """Ganak mode 3 reads exact rationals / ordinary polynomials in x0..xm ('^' exponents, no negative exponents)."""
        if isinstance(weight, complex) and abs(weight.imag) > 1e-15:
            raise NotImplementedError("complex weights (computational basis) are not supported in ganak mode 3")
        return f"c p weight {var} {weight_to_poly(weight).as_str(var='x', nonneg=True)} 0\n"

    def encode_weight(self, var, weight):
        # ANGLE/PARAM EXTENSION: symbolic weights only make sense for ganak mode 13 (Laurent, z-scheme) or mode 3 (x-scheme)
        if isinstance(weight, Poly) and not (self.ganak and self.mode in (3, 13)):
            raise ValueError("symbolic weights need ganak --mode=13 (Laurent, z-scheme) or --mode=3 (x-scheme) in the solver configuration")
        # PATCH: ganak mode dispatch; gpmc and unknown solvers fall through unchanged
        if self.ganak:
            if self.mode == 6:
                return self._ganak6_weight_line(var, weight)
            if self.mode == 7 and isinstance(weight, complex) and abs(weight.imag) > 1e-15:
                raise ValueError(
                    "ganak mode 7 supports real weights only (it silently drops imaginary parts); "
                    "this encoding has complex weights (e.g. T/S gates in the computational basis). Use --mode=6.")
            if self.mode == 13:   # ANGLE/PARAM EXTENSION
                return self._ganak13_weight_line(var, weight)
            if self.mode == 3:    # ANGLE/PARAM EXTENSION
                return self._ganak3_weight_line(var, weight)

        # original behaviour (gpmc, ganak mode 7 with real weights, unknown) -- untouched
        is_complex = isinstance(weight, complex)
        weight_kind = "weight"
        real_part = weight.real if isinstance(weight, complex) else weight
        line = f"c p {weight_kind} {var} {real_part}"
        if is_complex:
            if self.ganak:
                line += f" + {weight.imag}i"
            else:
                line += f" {weight.imag}"
        line += " 0\n"
        return line


    def ProjectionSet(self, VarList):
        """
        Convert a list of lists of variables to a string representation for projection.
        Args:
            VarList (list of lists of ints): The variables to be converted.
        Returns:
            str: The string representation of the variables for projection.
        """
        return ' '.join([str(v) for vars in VarList for v in vars])

    def write_to_file(self, cnf_file, syntesis_fomat = False, projectionset = []):
        #qc.debug_solver(self._ganak_override) #PATCH Debug line - Commented
        with open(cnf_file, 'w') as the_file:
            the_file.writelines("p cnf " + str(self.vars.var)+" "+str(self.clause)+"\n")
            if len(projectionset) > 0:
                the_file.writelines("c p show " + self.ProjectionSet(projectionset) + " 0\n")
            if syntesis_fomat:
                the_file.write("c max " +' '.join([str(v) for v in self.syn_gate_picking_vars.keys()]) + " 0\n")
                the_file.write("c ind " +' '.join([str(v) for v in (range(1,self.vars.var+1) - self.syn_gate_picking_vars.keys() - self.syn_projection_vars)]) + " 0\n") 
            weights_str = self._weights_to_string(syntesis_fomat=syntesis_fomat)
            the_file.write(weights_str)
            the_file.write(''.join(self.cons_list))

    def encode_circuit(self, circuit : Circuit):
        """
        Encode a quantum circuit into the CNF encoding.
        Args:
            circuit (Circuit): The quantum circuit to be encoded.
        """
        if not self.circuit:
            self.circuit = copy.deepcopy(circuit)
        else:
            self.circuit.append(copy.deepcopy(circuit))

        if self.computational_basis:
            from .comput2cnf import comput2cnf as to_CNF 
        else:
            from .pauli2cnf import pauli2cnf as to_CNF

        to_CNF.init(self)

        # ANGLE/PARAM EXTENSION: z0 (= e^{i pi/4}) plus one z_j per symbolic parameter of a normalised circuit
        self.npolyvars = max(self.npolyvars, 1 + len(getattr(circuit, 'sym_index', {})))

        for element in circuit.circ:
            if len(element) == 4 and element[3] == 'if':
                self.add_normalization()
            gate = element[0]
            if gate == 'id':
                pass
            elif gate == 'h':
                k = int(element[1])
                to_CNF.H2CNF(self,k)
            elif gate == 'x':
                k = int(element[1])
                to_CNF.X2CNF(self,k)
            elif gate == 'y':
                k = int(element[1])
                to_CNF.Y2CNF(self,k)
            elif gate == 'z':
                k = int(element[1])
                to_CNF.Z2CNF(self,k)           
            elif gate == 's':
                k = int(element[1])
                to_CNF.S2CNF(self,k)
            elif gate == 'sdg':
                k = int(element[1])
                to_CNF.Sdg2CNF(self,k)
            elif gate == 't':
                k = int(element[1])
                to_CNF.T2CNF(self, k)
            elif gate == 'tdg':
                k = int(element[1])
                to_CNF.Tdg2CNF(self,k)
            elif gate == 'cx':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CNOT2CNF(self,j,k)
            elif gate == 'cz':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CZ2CNF(self,j,k)  
            elif gate == 'cy':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CY2CNF(self,j,k)  
            elif gate == 'swap':
                j = int(element[1])
                k = int(element[2])
                to_CNF.SWAP2CNF(self,j,k)  
            elif gate == 'iswap':
                j = int(element[1])
                k = int(element[2])
                to_CNF.SWAP2CNF(self,j,k)
                to_CNF.CZ2CNF(self,j,k)
                to_CNF.S2CNF(self,j)
                to_CNF.S2CNF(self,k) 
            elif gate == 'iswapdg':
                j = int(element[1])
                k = int(element[2])
                to_CNF.Sdg2CNF(self,k) 
                to_CNF.Sdg2CNF(self,j)
                to_CNF.CZ2CNF(self,j,k)
                to_CNF.SWAP2CNF(self,j,k)
            elif gate == 'cs':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CS2CNF(self,j,k)  
            elif gate == 'csdg':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CSdg2CNF(self,j,k) 
            elif gate == 'ct':
                j = int(element[1])
                k = int(element[2])
                to_CNF.RZ2CNF(self,j, np.pi/8)
                to_CNF.RZ2CNF(self,k, np.pi/8)
                to_CNF.CNOT2CNF(self,j,k)
                to_CNF.RZ2CNF(self,k, -np.pi/8)
                to_CNF.CNOT2CNF(self,j,k)
            elif gate == 'ctdg':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CNOT2CNF(self,j,k)
                to_CNF.RZ2CNF(self,k, np.pi/8)
                to_CNF.CNOT2CNF(self,j,k)
                to_CNF.RZ2CNF(self,k, -np.pi/8)
                to_CNF.RZ2CNF(self,j, -np.pi/8)
            elif gate == 'csqrtx':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CSqrtX2CNF(self,j,k)
            elif gate == 'csqrtxdg':
                j = int(element[1])
                k = int(element[2])
                to_CNF.CSqrtXdg2CNF(self,j,k)
            elif gate[0] == 'r':
                angle = element[1]
                k = int(element[2])
                if gate == 'rx':
                    to_CNF.RX2CNF(self,k, angle)
                elif gate == 'rz':
                    to_CNF.RZ2CNF(self,k, angle)
                elif gate == 'ry':
                    to_CNF.Sdg2CNF(self,k)
                    to_CNF.RX2CNF(self,k, angle)
                    to_CNF.S2CNF(self,k)
                elif gate == 'rxdg':
                    to_CNF.RX2CNF(self,k, -angle)
                elif gate == 'rzdg':
                    to_CNF.RZ2CNF(self,k, -angle)
                elif gate == 'rydg':
                    to_CNF.Sdg2CNF(self,k)
                    to_CNF.RX2CNF(self,k, -angle)
                    to_CNF.S2CNF(self,k)
                else:
                    raise Exception(str(gate) + " undefined."+ str(element))
            elif gate == "ccx":
                qubitc1 = int(element[1])
                qubitc2 = int(element[2])
                qubitr  = int(element[3])
                to_CNF.CCX2CNF(self, qubitc1, qubitc2, qubitr)
            elif gate == 'measure':
                qubit = int(element[1])
                self.add_measurement({qubit: 0})
            else:
                raise Exception(str(gate) + " undefined."+ str(element))
            
    def encode_composition(self, composition_dictionary):
        """
        Encode a PauliStrings composition into the CNF encoding.
        Args:
            composition_dictionary (dict): The PauliStrings composition to be encoded.
        """
        from .pauli2cnf import pauli2cnf as to_CNF
        to_CNF.Composition2CNF(self, composition_dictionary)

    def add_syn_layer(self, gate_set, n=1, limit_gates=False, h_layer=False):
        """
        Add a layer of gates to the CNF encoding for synthesis.
        Args:
            n (int): The number of gates to be added.
            limit_gates (bool): If True, limit the number of gates in the layer.
            h_layer (bool): Relevent only if limit_gates. If True, only allow Hadamard layer, else allow any gate but Hadamard.
        """
        if self.computational_basis:
            from .comput2cnf import comput2cnf as to_CNF 
        else:
            from .pauli2cnf import pauli2cnf as to_CNF
        
        for _ in range(n):
            self.syn_gate_layer += 1
            self.syn_gate_picking_vars_by_layer_and_gate[self.syn_gate_layer] = {}
            if self.computational_basis:
                to_CNF.SynLayer2CNF(self, gate_set=gate_set)
            else:
                to_CNF.SynLayer2CNF(self, gate_set=gate_set, limit_gates=limit_gates, h_layer=h_layer)

    def get_syn_circuit(self, assignment) -> Circuit:
        """
        Convert an assignment for the syn variable to a corresponding Circuit object.
        Args:
            assignment (list): The assignment of variables.
        Returns:
            Circuit: The corresponding Circuit object.
        """
        circuit = Circuit()
        circuit.n = self.n
        for v in assignment:
            if int(v) > 0:
                gate = self.syn_gate_picking_vars[int(v)]
                if gate['Name'] == "id":
                    continue
                if len(gate['bits'])==1:
                    circuit.add_single(gate['Name'], gate['bits'][0])
                elif len(gate['bits'])==2:
                    circuit.add_double(gate['Name'], gate['bits'][0], gate['bits'][1])
                else:
                    assert False
        return circuit

    # def get_syn_qasm(self, assignment) -> str:
    #     """
    #     Convert an assignment for the syn variable to a corresponding QASM string.
    #     Args:
    #         assignment (list): The assignment of variables.
    #     Returns:
    #         str: The corresponding QASM string.
    #     """
    #     s = "OPENQASM 2.0;\n"
    #     s += "include \"qelib1.inc\";\n"
    #     s += f"qreg q[{self.n + + self.ancillas}];\n"
    #     for v in assignment:
    #         if int(v) > 0:
    #             gate = self.syn_gate_picking_vars[int(v)]
    #             if gate['Name'] == "id":
    #                 continue
    #             s += f"{gate['Name']}"
    #             for b in gate['bits']:
    #                 s += f" q[{b}]"
    #             s += f" ;\n"
    #     return s     



    def get_syn_qasm(self, assignment) -> str:
        """
        Convert an assignment for the syn variable to a corresponding QASM string.
        Args:
            assignment (list): The assignment of variables.
        Returns:
            str: The corresponding QASM string.
        """
        s = "OPENQASM 2.0;\n"
        s += 'include "qelib1.inc";\n'
        s += f"qreg q[{self.n + self.ancillas}];\n"
    
        for v in assignment:
            if int(v) > 0:
                gate = self.syn_gate_picking_vars[int(v)]
    
                if gate["Name"] == "id":
                    continue
    
                args = ",".join(f"q[{b}]" for b in gate["bits"])
                s += f"{gate['Name']} {args};\n"
    
        return s
        
def generate_signed_combinations(lst):
    """
    Generate all signed combinations of a list of numbers.
    Args:
        lst (list): The list of numbers to generate signed combinations for.
    Returns:
        dict: A dictionary mapping each combination to its signed version.
    """
    n = len(lst)
    result = {}
    
    for signs in product([0, 1], repeat=n):
        signed_list = [num if sign else -num for num, sign in zip(lst, signs)]
        signs = signs[::-1]
        binary_code = ''.join(map(str,signs))
        result[int(binary_code,2)] = signed_list
    return result

def check_unitary_and_qubits(U, tol=1e-12):
    """
    Check if a matrix is unitary and determine the number of qubits.
    Args:
        U (np.ndarray): The matrix to be checked.
        tol (float): The tolerance for numerical comparison.
    Returns:
        tuple: A tuple containing a boolean indicating if the matrix is unitary and the number of qubits.
    """
    # Check if U is square
    if U.shape[0] != U.shape[1]:
        return False, None
    
    # Check if U is unitary
    U_dagger = np.conjugate(U).T
    identity = np.eye(U.shape[0])
    
    is_unitary = np.allclose(U_dagger @ U, identity, atol=tol) and np.allclose(U @ U_dagger, identity, atol=tol)
    
    # Determine the number of qubits
    size = U.shape[0]
    num_qubits = None
    if (size & (size - 1)) == 0:  # Check if size is a power of 2
        num_qubits = int(np.log2(size))
    
    return is_unitary, num_qubits


def QASM2CNF(circuit: Circuit, computational_basis = False, ancillas = 0, ganak = None) -> CNF: #Patch - changed ganak default to None
    """
    Construct a CNF object for a given quantum circuit.
    Args:
        circuit (Circuit): The quantum circuit to be encoded.
        computational_basis (bool): If True, the variables are in the computational basis, otherwise in the Pauli basis.
        ancillas (int): The number of ancilla qubits.
        ganak (bool|None): If True, use Ganak encoding. None derives it from ToolInvocation. #PATCH
    Returns:
        CNF: The CNF object representing the quantum circuit.
    """
    cnf = CNF(circuit.n, ancillas = circuit.ancillas + ancillas, computational_basis = computational_basis, ganak = ganak)
    cnf.encode_circuit(circuit)
    return cnf 


def Composition2CNF(composition_dictionary, ancillas = 0) -> CNF:
    """
    Construct a CNF object for a given PauliStrings composition.
    Args:
        composition_dictionary (dict): The PauliStrings composition to be encoded.
        ancillas (int): The number of ancilla qubits.
    Returns:
        CNF: The CNF object representing the PauliStrings composition.
    """
    cnf = CNF(composition_dictionary["qubits"], computational_basis = False, ancillas=ancillas)
    cnf.encode_composition(composition_dictionary)
    return cnf
