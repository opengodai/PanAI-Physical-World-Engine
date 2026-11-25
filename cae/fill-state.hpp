#pragma once
#include <mfem.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

namespace panai::casting {
struct CellState {
    double metal, kelvin, solid; // Both volume fractions are relative to the entire cell.
};

inline std::vector<CellState> readFill(const std::string& path, mfem::Mesh& mesh,
                                       double assumedK, double assumedLiquid) {
    std::ifstream in(path);
    std::string schema, mode;
    int count;
    if (!(in >> schema >> mode >> count) || schema != "PANAI_FILL_V1" ||
        (mode != "thermal" && mode != "isothermal") || count != mesh.GetNE())
        throw std::invalid_argument("Fill state and cooling mesh have incompatible headers");
    std::vector<std::array<double,3>> centers(count);
    std::vector<double> volumes(count);
    std::multimap<double,int> available;
    mfem::Vector pt(3);
    for (int e = 0; e < count; ++e) {
        if (mesh.GetElementBaseGeometry(e) != mfem::Geometry::TETRAHEDRON)
            throw std::invalid_argument("Fill transfer needs a linear tetrahedral mesh");
        mesh.GetElementCenter(e, pt);
        centers[e] = {pt[0], pt[1], pt[2]};
        volumes[e] = mesh.GetElementVolume(e);
        available.emplace(pt[0], e);
    }
    std::vector<CellState> result(count);
    for (int i = 0; i < count; ++i) {
        double x, y, z, v;
        CellState s{};
        if (!(in >> x >> y >> z >> v >> s.metal) ||
            !std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) ||
            !std::isfinite(v) || v <= 0 || !(0 <= s.metal && s.metal <= 1))
            throw std::invalid_argument("Invalid fill cell geometry or occupancy");
        s.kelvin = assumedK;
        s.solid = s.metal * (1 - assumedLiquid);
        if (mode == "thermal" && (!(in >> s.kelvin >> s.solid) || !std::isfinite(s.kelvin) ||
            s.kelvin <= 0 || !(0 <= s.solid && s.solid <= s.metal)))
            throw std::invalid_argument("Invalid incoming temperature or solid fraction");
        const double tol = 2e-9 * std::max({std::cbrt(v), std::abs(x), std::abs(y), std::abs(z)});
        auto found = available.end();
        for (auto j = available.lower_bound(x-tol); j != available.end() && j->first <= x+tol; ++j) {
            const int e = j->second;
            if (std::abs(centers[e][1]-y) > tol || std::abs(centers[e][2]-z) > tol ||
                std::abs(volumes[e]-v) > 2e-7*v) continue;
            if (found != available.end()) throw std::invalid_argument("Ambiguous fill cell geometry");
            found = j;
        }
        if (found == available.end()) throw std::invalid_argument("Fill cell does not match the cooling mesh");
        result[found->second] = s;
        available.erase(found);
    }
    in >> std::ws;
    if (!in.eof()) throw std::invalid_argument("Extra fill state data");
    return result;
}

class OccupiedCoefficient : public mfem::Coefficient {
public:
    OccupiedCoefficient(const std::vector<CellState>& cells, double scale, mfem::Mesh* boundary = nullptr)
        : cells_(cells), scale_(scale), boundary_(boundary) {}
    double Eval(mfem::ElementTransformation& transform, const mfem::IntegrationPoint&) override {
        if (cells_.empty()) return scale_;
        int element = transform.ElementNo, info = 0;
        if (boundary_) boundary_->GetBdrElementAdjacentElement(transform.ElementNo, element, info);
        return scale_ * cells_.at(element).metal;
    }
private:
    const std::vector<CellState>& cells_;
    double scale_;
    mfem::Mesh* boundary_;
};
}
