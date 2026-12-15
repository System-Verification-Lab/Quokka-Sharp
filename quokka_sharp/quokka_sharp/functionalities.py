import quokka_sharp as qk
from .utils.utils import validate_basis

class functionalities:
	def eq(qasmfile1, qasmfile2, basis, check, N = 1, epsilon = 0): 
		"""
		Compare two quantum circuits given in QASM format.
		:param qasmfile1: Path to the first QASM file.
		:param qasmfile2: Path to the second QASM file.
		:param basis: The basis to use for the comparison, either "comp" for computational basis or "pauli" for Pauli basis.
		:param check: The type of check to use, either "cyclic", "linear", "cyclic_linear" or "cyclic_noY". Must be "cyclic" if basis is "comp". All of them work in the numeric mode (6) and in both symbolic modes (13 and 3).
		:param N: The number of parallel calles to the WMC, relevant only if check is "linear".
		:return: Boolean indicating whether the two circuits are equivalent.
		"""
		# Parse the circuit
		circuit1 = qk.encoding.QASMparser(qasmfile1)
		# Parse another circuit
		circuit2 = qk.encoding.QASMparser(qasmfile2)      
		# Get (circuit1)^dagger(circuit2)
		circuit2.dagger()
		circuit1.append(circuit2)
		basis = validate_basis(basis)
		# Get CNF for the merged circuit (for computational base instaed of cliffordt, use `computational_basis = True`)
		# ANGLE/PARAM EXTENSION: parametric circuits (QASM3 `input`) are normalised on the miter and need ganak mode 13 (Laurent, z-scheme) or mode 3 (tangent, x-scheme)
		if circuit1.params:
			if basis == "comp":
				raise NotImplementedError("parametric circuits are only supported in the Pauli basis")
			from .encoding.param_normalise import normalise
			circuit1 = normalise(circuit1)
		cnf = qk.encoding.QASM2CNF(circuit1, computational_basis = (basis == "comp"))
		if circuit1.params and not (cnf.ganak and cnf.mode in (3, 13)):
			raise ValueError("parametric circuits need ganak --mode=13 (Laurent) or --mode=3 (tangent) in the solver configuration")
		# TODO: cnf.write_to_file("test.cnf") use this function to export CNF file before run the model counter.
		# "id" or "2n"
		return qk.CheckEquivalence(cnf, check = check, N = N, epsilon = epsilon)
	
	def sim(qasmfile, basis, measurement): 
		"""
		Simulate a quantum circuit given in QASM format.
		:param qasmfile: Path to the QASM file.
		:param basis: The basis to use for the simulation, either "comp" for computational basis or "pauli" for Pauli basis.
		:param measurement: The type of measurement to compute the probability for, either "allzero", "firstzero", or a dictionary with qubit indices and their expected values.
		:return: Simulation result, a float representing the probability of the measurement outcome.
		"""
		# Parse the circuit
		circuit1 = qk.encoding.QASMparser(qasmfile)
		basis = validate_basis(basis)
		# Encode the circuit
		cnf = qk.encoding.QASM2CNF(circuit1, computational_basis = (basis == "comp"))
		cnf.leftProjectAllZero()
		cnf.add_measurement(measurement)
		return qk.Simulate(cnf)
	
	def syn(qasmfile, basis, cyc_lin_encoding=False, fid=1, files_root=None, gate_set={'h', 'cx', 't'}): 
		"""
		Synthesize a quantum circuit given in QASM format.
		:param qasmfile: Path to the QASM file.
		:param basis: The basis to use for the synthesis, either "comp" for computational basis or "pauli" for Pauli basis.
		:param cyc_lin_encoding: Whether to use the cyclic linear encoding, relevant only for the Pauli basis.
		:param fid: Fidelity threshold for the synthesis.
		:param files_root: Root directory for the cnf and MWMC output files.
		:param gate_set: A set of gates to use for the synthesis, relevant only for the Pauli basis. Default is {'h', 'cx', 't'}.
		:return: A tuple with four elements:
			- outcome(str): The outcome of the synthesis, which can be "FOUND", "TIMEOUT", or "CRASH".
			- weight(float): The weight of the best synthesized circuit.
			- qasm(str): A QASM representation of the synthesized circuit.
			- layers(int): The number of layers in the synthesized circuit.
		"""
		circuit = qk.encoding.QASMparser(qasmfile)
		circuit.dagger()
		basis = validate_basis(basis)
		cnf = qk.encoding.QASM2CNF(circuit, computational_basis = (basis == "comp"))

		return qk.Synthesis(cnf, onehot_xz = cyc_lin_encoding, fidelity_threshold = fid, cnf_file_root=files_root, gate_set=gate_set)

	def verify(qasmfile, basis, precons, postcons): 
		"""
		Verify a quantum circuit given in QASM format against preconditions and postconditions.
		:param qasmfile: Path to the QASM file.
		:param basis: The basis to use for the verification, either "comp" for computational basis or "pauli" for Pauli basis.
		:param precons: A dictionary with qubit indices and their expected values describing the preconditions to enforce before the circuit execution.
		:param postcons:A dictionary with qubit indices and their expected values describing the postconditions to check after the circuit execution.
		:return: Verification result, which can be "True", "False", or "TIMEOUT".
		"""

		# Parse the circuit
		circuit = qk.encoding.QASMparser(qasmfile)
		basis = validate_basis(basis)
		
		# Get CNF for the merged circuit (for computational base instaed of cliffordt, use `computational_basis = True`)
		cnf = qk.encoding.QASM2CNF(circuit, computational_basis = (basis == "comp"))
		# "id" or "2n"
		res = qk.Verify(cnf, precons, postcons)
		return res
