#include <opencamlib/ballcutter.hpp>
#include <opencamlib/batchdropcutter.hpp>
#include <opencamlib/stlsurf.hpp>
#include "exact.hpp"
#include <panai/staged-file.hpp>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRep_Tool.hxx>
#include <Poly_Triangulation.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace {
double positive(const std::string& text) {
    std::size_t consumed;
    const double value = std::stod(text, &consumed);
    if (consumed != text.size() || !std::isfinite(value) || value <= 0.)
        throw std::invalid_argument("Tool and sampling parameters must be finite and positive");
    return value;
}

void surfaceOf(const TopoDS_Shape& shape, double tolerance, ocl::STLSurf& surface) {
    BRepMesh_IncrementalMesh faceting(shape, tolerance, false, 0.3);
    if (!faceting.IsDone()) throw std::runtime_error("Cannot facet CAD surface at the requested deflection");
    for (TopExp_Explorer faces(shape, TopAbs_FACE); faces.More(); faces.Next()) {
        const auto& face = TopoDS::Face(faces.Current());
        TopLoc_Location placement;
        const auto& tri = BRep_Tool::Triangulation(face, placement);
        if (tri.IsNull()) throw std::runtime_error("Part has a face without triangulation");
        auto point = [&](int i) {
            const auto p = tri->Node(i).Transformed(placement.Transformation());
            return ocl::Point(p.X(), p.Y(), p.Z());
        };
        for (int i = 1; i <= tri->NbTriangles(); ++i) {
            int a,b,c;
            tri->Triangle(i).Get(a,b,c);
            if (face.Orientation() == TopAbs_REVERSED) std::swap(b,c);
            const auto p = point(a), q = point(b), s = point(c);
            // OCCT can emit zero-area triangles at collapsed poles.
            if ((q-p).cross(s-p).norm() > 0.) surface.addTriangle(ocl::Triangle(p,q,s));
        }
    }
    if (!surface.size()) throw std::runtime_error("No machining triangles found");
}
}

int main(int argc, char** argv) {
    if (argc != 7) {
        std::cerr << "Usage: panai-drop-cutter CAD_FILE BALL_DIAMETER_MM LENGTH_MM "
                     "GRID_STEP_MM CHORD_ERROR_MM NEW_CL.csv\n";
        return 64;
    }
    try {
        const double diameter = positive(argv[2]), length = positive(argv[3]);
        const double spacing = positive(argv[4]), tolerance = positive(argv[5]);
        if (length < diameter/2) throw std::invalid_argument("Ball end tool length is less than its radius");
        const auto part = panai::cad::readShape(argv[1]);
        ocl::STLSurf surface;
        surfaceOf(part, tolerance, surface);
        const auto& b = surface.bb;
        auto intervals = [&](double span) -> std::size_t {
            const double count = std::ceil(span / spacing);
            if (!std::isfinite(count) || count > 1'000'000.)
                throw std::invalid_argument("Raster exceeds the supported sample budget");
            return std::size_t(count);
        };
        const std::size_t nx = intervals(b[1]-b[0]), ny = intervals(b[3]-b[2]);
        const std::size_t columns = nx+1, rows = ny+1;
        if (columns > 1'000'000 / rows) throw std::invalid_argument("Raster exceeds one million tool locations");
        const double startZ = b[4] - diameter - length;
        ocl::BallCutter tool(diameter, length);
        ocl::BatchDropCutter solver;
        solver.setSTL(surface);
        solver.setCutter(&tool);
        for (std::size_t j = 0; j < rows; ++j) {
            const double y = ny ? b[2] + (b[3]-b[2])*double(j)/double(ny) : b[2];
            for (std::size_t k = 0; k < columns; ++k) {
                const std::size_t i = j % 2 ? nx-k : k;
                const double x = nx ? b[0] + (b[1]-b[0])*double(i)/double(nx) : b[0];
                ocl::CLPoint p(x, y, startZ);
                solver.appendPoint(p);
            }
        }
        solver.run();
        auto points = solver.getCLPoints();
        if (points.size() != rows * columns) throw std::runtime_error("Tool location count mismatch");
        panai::StagedFile file(argv[6]);
        std::ofstream out(file.path());
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out << std::setprecision(17) << "segment,x_mm,y_mm,z_mm\n";
        std::size_t segment = 0, contacts = 0;
        bool newSegment = true;
        for (std::size_t i = 0; i < points.size(); ++i) {
            auto& p = points[i];
            if (i % columns == 0) newSegment = true;
            if (p.getCC().type == ocl::NONE) {
                newSegment = true;
                continue;
            }
            if (!std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z))
                throw std::runtime_error("Non-finite cutter location");
            if (newSegment) ++segment;
            out << segment << ',' << p.x << ',' << p.y << ',' << p.z << '\n';
            newSegment = false;
            ++contacts;
        }
        if (!contacts) throw std::runtime_error("No tool contact on selected surface");
        out.close();
        file.publish();
        std::cout << "{\"backend\":\"cpu\",\"segments\":" << segment << ",\"contactPoints\":" << contacts << "}\n";
        return 0;
    } catch (const Standard_Failure& e) { std::cerr << e.what() << '\n'; }
    catch (const std::exception& e) { std::cerr << e.what() << '\n'; }
    return 65;
}
