#include <gmsh.h>
#include <panai/staged-file.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <vector>

namespace fs = std::filesystem;

namespace {
double millimeters(const std::string& input) {
    std::size_t end = 0;
    const double value = std::stod(input, &end);
    if (end != input.size() || !std::isfinite(value))
        throw std::invalid_argument("Expected a finite value in millimeters");
    return value;
}

struct Plane {
    std::size_t axis;
    double distance;
    Plane(std::string_view direction, const std::string& coordinate) : axis(std::string_view("XYZ").find(direction)),
        distance(millimeters(coordinate) * 0.001) {
        if (direction.size() != 1 || axis >= 3) throw std::invalid_argument("Expected plane axis X, Y or Z");
    }
};

struct Session {
    Session() { gmsh::initialize(0, nullptr, false); }
    ~Session() {
        try { gmsh::finalize(); } catch (...) {}
    }
};

std::vector<std::size_t> tetrahedra() {
    std::vector<int> types;
    std::vector<std::vector<std::size_t>> tags, connectivity;
    gmsh::model::mesh::getElements(types, tags, connectivity, 3);
    if (types.size() != 1 || types.front() != 4 || tags.front().empty())
        throw std::runtime_error("Expected a nonempty first-order tetrahedral metal mesh");
    return std::move(tags.front());
}

// OCC expands bounding boxes by its geometric tolerance. Plane classification
// requires both limits of the face to be within the same tolerance band.
bool matches(const Plane& plane, const double* low, const double* high, double tolerance) {
    return std::abs(low[plane.axis] - plane.distance) <= tolerance &&
           std::abs(high[plane.axis] - plane.distance) <= tolerance;
}
}

int main(int argc, char** argv) {
    if (argc != 6 && (argc != 9 || std::string_view(argv[6]) != "--vent")) {
        std::cerr << "Usage: casting-mesh METAL.step ELEMENT_MM INLET_AXIS INLET_MM OUTPUT.msh "
                     "[--vent AXIS MM]\n";
        return 64;
    }
    try {
        const auto source = fs::canonical(argv[1]);
        const fs::path output(argv[5]);
        const double size = millimeters(argv[2]) * 0.001;
        if (!fs::is_regular_file(source) || output.extension() != ".msh" || size <= 0.0)
            throw std::invalid_argument("Expected a STEP solid, positive element size and .msh output");
        const Plane inlet(argv[3], argv[4]);
        std::optional<Plane> vent;
        if (argc == 9) vent.emplace(argv[7], argv[8]);
        Session session;
        gmsh::option::setNumber("General.Terminal", 0);
        gmsh::model::add("casting-metal");
        gmsh::vectorpair volumes;
        gmsh::model::occ::importShapes(source.string(), volumes, true, "step");
        if (volumes.size() != 1 || volumes.front().first != 3)
            throw std::invalid_argument("Expected one connected STEP metal volume");
        // PanAI CAD exports in millimeters. Write all mesh coordinates in SI units.
        gmsh::model::occ::dilate(volumes, 0, 0, 0, .001, .001, .001);
        gmsh::model::occ::synchronize();
        gmsh::vectorpair boundary;
        gmsh::model::getBoundary(volumes, boundary, true, false, false);
        std::vector<int> inlets, vents, walls;
        for (const auto& [dimension, tag] : boundary) {
            if (dimension != 2) throw std::runtime_error("Unexpected metal boundary dimension");
            double lo[3], hi[3];
            gmsh::model::getBoundingBox(dimension, tag, lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]);
            const bool entry = matches(inlet, lo, hi, 1e-6);
            const bool exhaust = vent && matches(*vent, lo, hi, 1e-6);
            if (entry && exhaust) throw std::invalid_argument("Inlet and vent cannot select the same face");
            (entry ? inlets : exhaust ? vents : walls).push_back(tag);
        }
        if (inlets.empty() || walls.empty() || (vent && vents.empty()))
            throw std::invalid_argument("The specified planes must select inlet and vent faces and leave walls");
        gmsh::model::addPhysicalGroup(3, {volumes.front().second}, 1, "metal");
        gmsh::model::addPhysicalGroup(2, inlets, 2, "inlet");
        gmsh::model::addPhysicalGroup(2, walls, 3, "mold-wall");
        if (vent) gmsh::model::addPhysicalGroup(2, vents, 4, "vent");
        gmsh::option::setNumber("Mesh.MeshSizeMax", size);
        gmsh::option::setNumber("Mesh.ElementOrder", 1);
        gmsh::option::setNumber("Mesh.MshFileVersion", 2.2);
        gmsh::option::setNumber("Mesh.Binary", 0);
        gmsh::model::mesh::generate(3);
        const auto tags = tetrahedra();
        std::vector<double> quality;
        gmsh::model::mesh::getElementQualities(tags, quality, "minSICN");
        if (quality.size() != tags.size() || std::any_of(quality.begin(), quality.end(), [](double q) {
                return !std::isfinite(q) || q <= 0.;
            }))
            throw std::runtime_error("Metal mesh contains invalid or inverted tetrahedra");
        panai::StagedFile artifact(output);
        gmsh::write(artifact.path().string());
        gmsh::clear();
        gmsh::open(artifact.path().string());
        std::string name;
        for (const auto& [dimension, tag, expected] : std::vector<std::tuple<int, int, const char*>>{
                 {3, 1, "metal"}, {2, 2, "inlet"}, {2, 3, "mold-wall"}}) {
            gmsh::model::getPhysicalName(dimension, tag, name);
            if (name != expected) throw std::runtime_error("Permanent mesh lost a boundary group");
        }
        if (vent) {
            gmsh::model::getPhysicalName(2, 4, name);
            if (name != "vent") throw std::runtime_error("Permanent mesh lost the vent group");
        }
        if (tetrahedra().size() != tags.size()) throw std::runtime_error("Tetrahedra changed after reopening");
        artifact.publish();
        std::cout << std::setprecision(17) << "{\"unit\":\"m\",\"tetrahedra\":" << tags.size()
                  << ",\"minSICN\":" << *std::min_element(quality.begin(), quality.end()) << "}\n";
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; }
    catch (...) { std::cerr << "Gmsh failed while generating the casting mesh\n"; }
    return 65;
}
