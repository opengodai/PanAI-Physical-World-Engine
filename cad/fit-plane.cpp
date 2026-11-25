#include <CGAL/Exact_predicates_inexact_constructions_kernel.h>
#include <CGAL/IO/read_points.h>
#include <CGAL/convex_hull_2.h>
#include <CGAL/linear_least_squares_fitting_3.h>
#include <CGAL/squared_distance_3.h>
#include "exact.hpp"
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <Standard_Failure.hxx>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <vector>

using Kernel = CGAL::Exact_predicates_inexact_constructions_kernel;
int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: panai-fit-plane PLANAR_PATCH.xyz MAX_DEVIATION_MM NEW_FACE.step\n";
        return 64;
    }
    try {
        std::size_t consumed = 0;
        const std::string argument(argv[2]);
        const double tolerance = std::stod(argument, &consumed);
        if (consumed != argument.size() || !std::isfinite(tolerance) || tolerance < 0)
            throw std::invalid_argument("Expected non-negative deviation in millimeters");
        std::vector<Kernel::Point_3> samples;
        if (!CGAL::IO::read_points(argv[1], std::back_inserter(samples)) || samples.size() < 3)
            throw std::runtime_error("Expected at least three points in a supported point file");
        for (const auto& p : samples)
            if (!std::isfinite(p.x()) || !std::isfinite(p.y()) || !std::isfinite(p.z()))
                throw std::runtime_error("Non-finite input point");

        Kernel::Plane_3 plane;
        CGAL::linear_least_squares_fitting_3(samples.begin(), samples.end(), plane, CGAL::Dimension_tag<0>());
        if (plane.is_degenerate()) throw std::runtime_error("Could not fit a plane");
        std::vector<Kernel::Point_2> projected, boundary;
        projected.reserve(samples.size());
        double squaredSum = 0, maximum = 0;
        for (const auto& sample : samples) {
            const double errorSquared = CGAL::to_double(CGAL::squared_distance(sample, plane));
            if (!std::isfinite(errorSquared)) throw std::runtime_error("Non-finite plane residual");
            squaredSum += errorSquared;
            maximum = std::max(maximum, std::sqrt(errorSquared));
            projected.push_back(plane.to_2d(plane.projection(sample)));
        }
        if (maximum > tolerance) throw std::runtime_error("Patch exceeds the requested planarity tolerance");
        CGAL::convex_hull_2(projected.begin(), projected.end(), std::back_inserter(boundary));
        if (boundary.size() < 3) throw std::runtime_error("Selected points are collinear");
        BRepBuilderAPI_MakePolygon outline;
        for (const auto& p : boundary) {
            const auto q = plane.to_3d(p);
            outline.Add(gp_Pnt(q.x(), q.y(), q.z()));
        }
        outline.Close();
        if (!outline.IsDone()) throw std::runtime_error("Could not create the fitted outline");
        BRepBuilderAPI_MakeFace face(outline.Wire(), true);
        if (!face.IsDone()) throw std::runtime_error("Could not create the planar face");
        panai::cad::writeShape(face.Shape(), argv[3]);
        std::cout << std::setprecision(17) << "{\"backend\":\"cpu\",\"samples\":" << samples.size()
                  << ",\"boundaryVertices\":" << boundary.size() << ",\"maxDeviationMm\":" << maximum
                  << ",\"rmsDeviationMm\":" << std::sqrt(squaredSum / samples.size()) << "}\n";
        return 0;
    } catch (const Standard_Failure& e) { std::cerr << e.what() << '\n'; }
    catch (const std::exception& e) { std::cerr << e.what() << '\n'; }
    return 65;
}
