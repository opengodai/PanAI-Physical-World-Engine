#include "foam-rows.hpp"
#include "casting-cuda.hpp"
#include "Pstream.H"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <vector>

namespace panai::casting {
namespace {

static_assert(std::is_same_v<Foam::scalar, double> && std::is_same_v<Foam::label, int>,
              "The CUDA/OpenFOAM adapter requires a DP/Int32 build");

struct FieldWork {
    std::uint64_t systems = 0;
    std::uint64_t products = 0;
    std::uint64_t sweeps = 0;
};

struct LduWork {
    std::vector<int> owner, neighbour, diagSlot, upperSlot, lowerSlot;
    std::vector<double> coefficients;
    std::unique_ptr<CudaRows> gpu;
    std::map<std::string, FieldWork> fields;
    FieldWork* current = nullptr;

    void topology(const Foam::lduMatrix& matrix) {
        const auto& lower = matrix.lduAddr().lowerAddr();
        const auto& upper = matrix.lduAddr().upperAddr();
        const int cells = matrix.diag().size();
        const int faces = lower.size();
        if (cells <= 0 || upper.size() != faces || faces > (std::numeric_limits<int>::max()-cells)/2)
            throw std::invalid_argument("Unsupported LDU dimensions");
        if (gpu) {
            if (static_cast<size_t>(cells) != diagSlot.size() || static_cast<size_t>(faces) != owner.size() ||
                !std::equal(owner.begin(), owner.end(), lower.begin()) ||
                !std::equal(neighbour.begin(), neighbour.end(), upper.begin()))
                throw std::invalid_argument("CUDA casting requires a fixed physical mesh");
            return;
        }

        const char* selection = std::getenv("PANAI_CASTING_CUDA_DEVICES");
        if (!selection) throw std::invalid_argument("Missing explicit casting CUDA device selection");
        owner.assign(lower.begin(), lower.end());
        neighbour.assign(upper.begin(), upper.end());
        std::vector<int> rows(cells+1, 1);
        rows[0] = 0;
        for (int face=0; face<faces; ++face) {
            if (lower[face]<0 || lower[face]>=cells || upper[face]<0 || upper[face]>=cells)
                throw std::invalid_argument("Invalid LDU face");
            ++rows[lower[face]+1];
            ++rows[upper[face]+1];
        }
        for (int i=0; i<cells; ++i) rows[i+1] += rows[i];

        auto cursor = rows;
        std::vector<int> columns(rows.back());
        coefficients.resize(rows.back());
        diagSlot.resize(cells);
        upperSlot.resize(faces);
        lowerSlot.resize(faces);
        for (int i=0; i<cells; ++i) {
            diagSlot[i] = cursor[i]++;
            columns[diagSlot[i]] = i;
        }
        // Diagonal first, then the exact face order of Foundation 13 lduMatrix::Amul.
        for (int face=0; face<faces; ++face) {
            upperSlot[face] = cursor[lower[face]]++;
            columns[upperSlot[face]] = upper[face];
            lowerSlot[face] = cursor[upper[face]]++;
            columns[lowerSlot[face]] = lower[face];
        }
        gpu = std::make_unique<CudaRows>(CudaRows::parseDevices(selection), cells,
                                         rows.data(), columns.data(), true);
    }

    void load(const Foam::lduMatrix& matrix, const Foam::lduInterfaceFieldPtrsList& interfaces,
              const Foam::word& name) {
        if (Foam::Pstream::parRun())
            throw std::invalid_argument("Use one OpenFOAM process for this multi-device solver");
        for (Foam::label patch=0; patch<interfaces.size(); ++patch)
            if (interfaces.set(patch))
                throw std::invalid_argument("CUDA casting requires uncoupled boundary patches");

        topology(matrix);
        const auto& diagonal = matrix.diag();
        const auto& upper = matrix.upper();
        const auto& lower = matrix.lower();
        for (int i=0; i<diagonal.size(); ++i) coefficients[diagSlot[i]] = diagonal[i];
        for (int face=0; face<upper.size(); ++face) {
            coefficients[upperSlot[face]] = upper[face];
            coefficients[lowerSlot[face]] = lower[face];
        }
        gpu->coefficients(coefficients.data());
        current = &fields[name.c_str()];
        ++current->systems;
    }

    ~LduWork() {
        if (!gpu) return;
        // casting-fill uses a fresh private case and checks this receipt after foamRun exits.
        std::ofstream out("panai-cuda-linear.partial.json");
        out << "{\"backend\":\"cuda\",\"fixedMeshRows\":" << diagSlot.size() << ",\"fields\":{";
        bool first = true;
        for (const auto& entry : fields) {
            if (!first) out << ',';
            first = false;
            out << std::quoted(entry.first) << ":{\"linearSystems\":" << entry.second.systems
                << ",\"matrixProducts\":" << entry.second.products
                << ",\"symmetricSweeps\":" << entry.second.sweeps << '}';
        }
        out << "},\"devices\":" << gpu->evidence() << "}\n";
        out.close();
        if (out) std::rename("panai-cuda-linear.partial.json", "panai-cuda-linear.json");
    }
};

LduWork& work() {
    static LduWork state;
    return state;
}
}

FoamProduct& FoamProduct::prepare(const Foam::lduMatrix& matrix,
                                  const Foam::lduInterfaceFieldPtrsList& interfaces,
                                  const Foam::word& field) {
    static FoamProduct adapter;
    work().load(matrix, interfaces, field);
    return adapter;
}

void FoamProduct::smooth(Foam::scalarField& solution, const Foam::scalarField& source, int sweeps) {
    auto& state = work();
    state.gpu->symmetricSweeps(solution.begin(), source.begin(), sweeps);
    state.current->sweeps += sweeps;
}

void FoamProduct::apply(Foam::scalarField& destination, const Foam::scalarField& source) {
    auto& state = work();
    state.gpu->multiply(source.begin(), destination.begin());
    ++state.current->products;
}
}
