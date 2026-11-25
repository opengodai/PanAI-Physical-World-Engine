// OpenFOAM Foundation 13 runtime adapter. The native smoothSolver retains its
// residual/convergence test; only the forward and backward LDU sweeps run on CUDA.
#include "foam-rows.hpp"
namespace Foam {
class panaiCudaSymGaussSeidel final : public lduMatrix::smoother {
    panai::casting::FoamProduct& gpu_;
public:
    TypeName("panaiCudaSymGaussSeidel");
    panaiCudaSymGaussSeidel(const word& field, const lduMatrix& matrix,
                            const FieldField<Field, scalar>& boundaryCoefficients,
                            const FieldField<Field, scalar>& internalCoefficients,
                            const lduInterfaceFieldPtrsList& interfaces)
        : lduMatrix::smoother(field, matrix, boundaryCoefficients, internalCoefficients, interfaces),
          gpu_(panai::casting::FoamProduct::prepare(matrix, interfaces, field)) {}
    void smooth(scalarField& solution, const scalarField& source,
                const direction, const label count) const override {
        gpu_.smooth(solution,source,count);
    }
};
defineTypeNameAndDebug(panaiCudaSymGaussSeidel,0);
lduMatrix::smoother::addsymMatrixConstructorToTable<panaiCudaSymGaussSeidel> panaiGpuSymmetric;
lduMatrix::smoother::addasymMatrixConstructorToTable<panaiCudaSymGaussSeidel> panaiGpuAsymmetric;
}
