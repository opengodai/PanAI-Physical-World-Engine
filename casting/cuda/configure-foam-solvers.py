"""Generate the fixed-mesh CUDA PCG adapter from the installed OpenFOAM Foundation 13 sources.

The original GPL-3.0-or-later notices are retained. The GPU replaces the LDU
matrix product; OpenFOAM owns the preconditioner, normalization and convergence.
"""
import re
import sys
from pathlib import Path

root, destination = map(Path, sys.argv[1:])
solver = root / "src/OpenFOAM/matrices/lduMatrix/solvers/PCG"
header = (solver / "PCG.H").read_text().replace("PCG", "panaiCudaPCG")
(destination / "panaiCudaPCG.H").write_text(header)
source = (solver / "PCG.C").read_text().replace("PCG", "panaiCudaPCG")
anchor = "    solverPerformance solverPerf"
if source.count(anchor) != 1:
    raise ValueError("Unsupported upstream PCG solver setup")
source = source.replace('#include "panaiCudaPCG.H"', '#include "panaiCudaPCG.H"\n#include "foam-rows.hpp"')
source = source.replace(anchor, "    auto& gpu = panai::casting::FoamProduct::prepare(matrix_, interfaces_, fieldName_);\n" + anchor)
source, count = re.subn(r"matrix_\.Amul\((\w+), (\w+), interfaceBouCoeffs_, interfaces_, cmpt\);",
                        r"gpu.apply(\1, \2);", source)
if count != 2:
    raise ValueError("Unsupported upstream PCG matrix product layout")
(destination / "panaiCudaPCG.C").write_text(source)
