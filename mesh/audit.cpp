#include <panai/staged-file.hpp>
#include <CGAL/Exact_predicates_inexact_constructions_kernel.h>
#include <CGAL/IO/polygon_mesh_io.h>
#include <CGAL/Polygon_mesh_processing/connected_components.h>
#include <CGAL/Polygon_mesh_processing/measure.h>
#include <CGAL/Polygon_mesh_processing/orientation.h>
#include <CGAL/Polygon_mesh_processing/shape_predicates.h>
#include <CGAL/Polygon_mesh_processing/self_intersections.h>
#include <CGAL/Polygon_mesh_processing/triangulate_faces.h>
#include <CGAL/Surface_mesh.h>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <optional>
#include <stdexcept>

namespace PMP = CGAL::Polygon_mesh_processing;
using Kernel = CGAL::Exact_predicates_inexact_constructions_kernel;
using Mesh = CGAL::Surface_mesh<Kernel::Point_3>;
namespace fs = std::filesystem;

namespace {
Mesh readMesh(const fs::path& path) {
    Mesh mesh;
    if (!CGAL::IO::read_polygon_mesh(path.string(), mesh) || num_faces(mesh) == 0 ||
        !CGAL::is_valid_polygon_mesh(mesh))
        throw std::runtime_error("Could not read a valid polygon mesh");
    for (const auto vertex : mesh.vertices()) {
        const auto& point = mesh.point(vertex);
        if (!std::isfinite(point.x()) || !std::isfinite(point.y()) || !std::isfinite(point.z()))
            throw std::runtime_error("Mesh contains non-finite coordinates");
    }
    return mesh;
}

struct Report {
    std::size_t vertices, triangles, components;
    bool closed, selfIntersection;
    double area;
    std::optional<double> volume;
};

Report analyze(Mesh& mesh) {
    for (const auto face : mesh.faces())
        if (PMP::is_degenerate_triangle_face(face, mesh))
            throw std::invalid_argument("Mesh contains a degenerate triangle");
    const bool closed = CGAL::is_closed(mesh);
    const bool intersects = PMP::does_self_intersect(mesh);
    auto labels = mesh.add_property_map<Mesh::Face_index, std::size_t>("f:panai-component", 0).first;
    const auto components = PMP::connected_components(mesh, labels);
    mesh.remove_property_map(labels);
    const double area = CGAL::to_double(PMP::area(mesh));
    if (!std::isfinite(area)) throw std::runtime_error("Non-finite mesh area");
    Report report{num_vertices(mesh), num_faces(mesh), components, closed, intersects, area, std::nullopt};
    if (closed && !intersects && PMP::does_bound_a_volume(mesh)) {
        const double volume = CGAL::to_double(PMP::volume(mesh));
        if (!std::isfinite(volume)) throw std::runtime_error("Non-finite mesh volume");
        report.volume = std::abs(volume);
    }
    return report;
}

bool near(double a, double b) {
    return std::abs(a-b) <= 1e-10 * std::max(1.0, std::abs(a));
}

void write(const Mesh& mesh, const Report& expected, const fs::path& target) {
    panai::StagedFile staged(target);
    if (!CGAL::IO::write_polygon_mesh(staged.path().string(), mesh,
                                      CGAL::parameters::stream_precision(17)))
        throw std::runtime_error("Could not write the triangulated mesh");
    auto reopened = readMesh(staged.path());
    if (!CGAL::is_triangle_mesh(reopened)) throw std::runtime_error("Reopened mesh contains nontriangle faces");
    const auto actual = analyze(reopened);
    if (actual.triangles != expected.triangles || actual.components != expected.components ||
        actual.closed != expected.closed || actual.selfIntersection != expected.selfIntersection ||
        !near(actual.area, expected.area) || actual.volume.has_value() != expected.volume.has_value() ||
        (actual.volume && !near(*actual.volume, *expected.volume)))
        throw std::runtime_error("Mesh export failed topology or geometry readback");
    staged.publish();
}
}

int main(int argc, char** argv) {
    try {
        const std::string command = argc > 1 ? argv[1] : "";
        if (!((command == "inspect" && argc == 3) || (command == "triangulate" && argc == 4))) {
            std::cerr << "Usage: panai-mesh-audit inspect INPUT | triangulate INPUT OUTPUT\n";
            return 64;
        }
        auto mesh = readMesh(argv[2]);
        const auto originalFaces = num_faces(mesh);
        if (!CGAL::is_triangle_mesh(mesh) && !PMP::triangulate_faces(mesh))
            throw std::runtime_error("CGAL could not triangulate the input faces");
        const auto report = analyze(mesh);
        if (command == "triangulate") write(mesh, report, argv[3]);
        std::cout << std::boolalpha << std::setprecision(17)
                  << "{\"backend\":\"cpu\",\"vertices\":" << report.vertices
                  << ",\"inputFaces\":" << originalFaces << ",\"triangles\":" << report.triangles
                  << ",\"components\":" << report.components << ",\"closed\":" << report.closed
                  << ",\"selfIntersection\":" << report.selfIntersection << ",\"area\":" << report.area
                  << ",\"volume\":";
        if (report.volume) std::cout << *report.volume; else std::cout << "null";
        std::cout << "}\n";
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 65; }
}
