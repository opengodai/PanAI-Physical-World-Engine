#include "exact.hpp"
#include "stock-grid.hpp"
#include <panai/staged-directory.hpp>

#include <BRepBndLib.hxx>
#include <BRepClass3d_SolidClassifier.hxx>
#include <BRepGProp.hxx>
#include <Bnd_Box.hxx>
#include <GProp_GProps.hxx>
#include <IntCurvesFace_ShapeIntersector.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <gp_Lin.hxx>

#include <iomanip>
#include <iostream>
#include <string_view>
#include <vector>

namespace {
using namespace panai::cam;
constexpr double geometryTol = 1e-6;
constexpr std::size_t maxFaceColumnPairs = 20'000'000;

struct Column {
    double nominal = 0., common = 0.;
    bool resolved = true;
};

class Design {
public:
    Design(const std::filesystem::path& path, const StockGrid& grid) {
        if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > 64 * 1024 * 1024)
            throw std::invalid_argument("Expected a CAD file up to 64 MiB");
        const auto shape = panai::cad::readShape(path);
        TopExp_Explorer solids(shape, TopAbs_SOLID);
        if (!solids.More()) throw std::invalid_argument("Target CAD needs one design solid");
        const auto solid = solids.Current();
        solids.Next();
        if (solids.More()) throw std::invalid_argument("Target CAD needs one design solid");
        std::size_t faces = 0;
        for (TopExp_Explorer iter(solid, TopAbs_FACE); iter.More(); iter.Next()) ++faces;
        if (!faces || faces > maxFaceColumnPairs / grid.columns())
            throw std::invalid_argument("Design face and grid column count exceed the inspection budget");

        Bnd_Box box;
        BRepBndLib::AddOptimal(solid, box, false, false);
        if (box.IsVoid() || box.IsOpen()) throw std::invalid_argument("Target CAD requires finite solid bounds");
        double xmin, ymin, zmin, xmax, ymax, zmax;
        box.Get(xmin, ymin, zmin, xmax, ymax, zmax);
        if (xmin < grid.x.lower - geometryTol || xmax > grid.x.upper + geometryTol ||
            ymin < grid.y.lower - geometryTol || ymax > grid.y.upper + geometryTol)
            throw std::invalid_argument("Stock XY grid must cover the entire target CAD footprint");
        if (!std::isfinite(zmin) || !std::isfinite(zmax) || zmin < -1e6 || zmax > 1e6)
            throw std::invalid_argument("Target CAD exceeds supported Z bounds");
        minZ = zmin - 1.;
        maxZ = zmax + 1.;
        GProp_GProps properties;
        BRepGProp::VolumeProperties(solid, properties);
        volume = properties.Mass();
        if (!std::isfinite(volume) || volume <= 0.) throw std::invalid_argument("Target CAD volume must be positive");
        hits.Load(solid, geometryTol);
        classifier.Load(solid);
    }

    Column compare(double x, double y, double bottom, double actualTop) {
        hits.Perform(gp_Lin(gp_Pnt(x, y, 0.), gp_Dir(0., 0., 1.)), minZ, maxZ);
        if (!hits.IsDone()) return {0., 0., false};
        z.clear();
        for (int i = 1; i <= hits.NbPnt(); ++i) {
            const double hit = hits.WParameter(i);
            if (!std::isfinite(hit)) return {0., 0., false};
            z.push_back(hit);
        }
        std::sort(z.begin(), z.end());
        z.erase(std::unique(z.begin(), z.end(), [](double a, double b) { return b - a <= geometryTol; }), z.end());
        Column result;
        for (std::size_t i = 1; i < z.size(); ++i) {
            const double low = z[i - 1], high = z[i];
            // A section can cross voids or multiple parts of the same solid.
            classifier.Perform(gp_Pnt(x, y, (low + high) / 2), geometryTol);
            switch (classifier.State()) {
            case TopAbs_IN:
                result.nominal += high - low;
                result.common += std::max(0., std::min(high, actualTop) - std::max(low, bottom));
                break;
            case TopAbs_OUT:
                break;
            default:
                return {0., 0., false};
            }
        }
        // A single transverse hit cannot bound a solid interval. Tangency has zero thickness.
        if (z.size() == 1) {
            for (int i = 1; i <= hits.NbPnt(); ++i)
                if (hits.Transition(i) != IntCurveSurface_Tangent) return {0., 0., false};
        }
        return result;
    }

    double exactVolume() const { return volume; }

private:
    IntCurvesFace_ShapeIntersector hits;
    BRepClass3d_SolidClassifier classifier;
    std::vector<double> z;
    double minZ = 0., maxZ = 0., volume = 0.;
};

int compare(StockHeightReader& heights, Design& design, const StockGrid& grid, double excessTolerance,
            double missingTolerance, panai::StagedDirectory& output) {
    std::ofstream detail(output.file("inspection-columns.csv"));
    detail.exceptions(std::ios::badbit | std::ios::failbit);
    detail << std::setprecision(17)
           << "x_mm,y_mm,stock_z_mm,nominal_material_mm,overlap_mm,excess_mm,missing_mm,status\n";
    long double actual = 0., nominal = 0., common = 0., excess = 0., missing = 0.;
    double peakExcess = 0., peakMissing = 0.;
    std::size_t unclear = 0, failedExcess = 0, failedMissing = 0, failed = 0;
    for (std::size_t iy = 0; iy < grid.y.count; ++iy) {
        const double y = grid.y.center(iy);
        for (std::size_t ix = 0; ix < grid.x.count; ++ix) {
            const double x = grid.x.center(ix);
            const double top = heights.next();
            detail << x << ',' << y << ',' << top;
            const auto column = design.compare(x, y, grid.bottom, top);
            if (!column.resolved) {
                ++unclear;
                detail << ",,,,,unresolved\n";
                continue;
            }
            const double extra = std::max(0., top - grid.bottom - column.common);
            const double absent = std::max(0., column.nominal - column.common);
            const bool extraFailed = extra > excessTolerance + geometryTol;
            const bool absentFailed = absent > missingTolerance + geometryTol;
            failedExcess += extraFailed;
            failedMissing += absentFailed;
            failed += extraFailed || absentFailed;
            peakExcess = std::max(peakExcess, extra);
            peakMissing = std::max(peakMissing, absent);
            actual += top - grid.bottom;
            nominal += column.nominal;
            common += column.common;
            excess += extra;
            missing += absent;
            detail << ',' << column.nominal << ',' << column.common << ',' << extra << ',' << absent
                   << ',' << (extraFailed || absentFailed ? "out-of-tolerance" : "within-tolerance") << '\n';
        }
    }
    heights.finish();
    detail.close();

    const std::string_view status = unclear ? "unresolved" : failed ? "out-of-tolerance" : "passed";
    std::ofstream summary(output.file("result.json"));
    summary.exceptions(std::ios::badbit | std::ios::failbit);
    const long double area = grid.area();
    summary << std::setprecision(17) << "{\"schema\":\"panai.mill-inspect.v1\",\"status\":\"" << status
            << "\",\"backend\":\"occt\",\"columns\":" << grid.columns()
            << ",\"resolvedColumns\":" << grid.columns() - unclear << ",\"unresolvedColumns\":" << unclear
            << ",\"cellSizeXMm\":" << grid.x.step << ",\"cellSizeYMm\":" << grid.y.step
            << ",\"exactDesignVolumeMm3\":" << design.exactVolume()
            << ",\"sampledDesignVolumeMm3\":" << nominal * area << ",\"sampledStockVolumeMm3\":" << actual * area
            << ",\"sampledOverlapVolumeMm3\":" << common * area << ",\"excessVolumeMm3\":" << excess * area
            << ",\"missingVolumeMm3\":" << missing * area << ",\"maxExcessMm\":" << peakExcess
            << ",\"maxMissingMm\":" << peakMissing << ",\"excessToleranceMm\":" << excessTolerance
            << ",\"missingToleranceMm\":" << missingTolerance << ",\"excessFailedColumns\":" << failedExcess
            << ",\"missingFailedColumns\":" << failedMissing << ",\"failedColumns\":" << failed << "}\n";
    summary.close();
    output.publish();
    std::cout << "{\"schema\":\"panai.mill-inspect.v1\",\"status\":\"" << status << "\"}\n";
    return unclear || failed ? 5 : 0;
}
}

int main(int argc, char** argv) {
    if (argc != 6) {
        std::cerr << "Usage: panai-mill-inspect DESIGN_CAD STOCK_DIR EXCESS_TOL_MM MISSING_TOL_MM NEW_OUTPUT_DIR\n";
        return 64;
    }
    try {
        const std::filesystem::path input(argv[2]);
        const auto grid = loadCompletedGrid(input);
        StockHeightReader heights(input, grid);
        const double excess = boundedNumber(argv[3], 0., 1e6), missing = boundedNumber(argv[4], 0., 1e6);
        Design design(argv[1], grid);
        panai::StagedDirectory output(argv[5]);
        return compare(heights, design, grid, excess, missing, output);
    } catch (const Standard_Failure& error) {
        std::cerr << error.what() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
    }
    return 65;
}
