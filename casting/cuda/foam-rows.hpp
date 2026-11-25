#pragma once

#include "lduMatrix.H"

namespace panai::casting {

class FoamProduct {
public:
    static FoamProduct& prepare(const Foam::lduMatrix& matrix,
                                const Foam::lduInterfaceFieldPtrsList& interfaces,
                                const Foam::word& field);
    void smooth(Foam::scalarField& solution, const Foam::scalarField& source, int sweeps);
    void apply(Foam::scalarField& destination, const Foam::scalarField& source);
};

}
