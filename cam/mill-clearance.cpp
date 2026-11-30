#include "exact.hpp"
#include "motion-replay.hpp"
#include <panai/staged-file.hpp>

#include <BRepBndLib.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <Bnd_Box.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <gp_Ax2.hxx>
#include <gp_Trsf.hxx>

#include <iomanip>
#include <iostream>
#include <optional>
#include <string_view>

namespace {
using namespace panai::cam;
constexpr double kernelGuard = 1e-6;
constexpr std::size_t maxDistanceQueries = 100'000;
constexpr double halfPi = 1.57079632679489661923;

struct Part {
    std::string_view name;
    TopoDS_Shape shape;
    Bnd_Box box;
};

Bnd_Box bounds(const TopoDS_Shape& shape) {
    Bnd_Box box;
    BRepBndLib::AddOptimal(shape, box, false, true);
    if (box.IsVoid() || box.IsOpen()) throw std::invalid_argument("Fixture and tool need finite solid geometry");
    return box;
}

TopoDS_Shape loadFixture(const std::filesystem::path& path) {
    if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > 64 * 1024 * 1024)
        throw std::invalid_argument("Fixture requires a STEP or BREP file up to 64 MiB");
    const auto fixture = panai::cad::readShape(path);
    if (!TopExp_Explorer(fixture, TopAbs_SOLID).More() || !BRepCheck_Analyzer(fixture).IsValid())
        throw std::invalid_argument("Fixture CAD must contain valid solid geometry");
    return fixture;
}

std::array<Part, 3> toolAssembly(double cutterRadius, double holderRadius, double offset, double length) {
    auto cylinder = [](double start, double height, double radius) {
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, start), gp_Dir(0, 0, 1)), radius, height).Shape();
    };
    const auto nose = BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, cutterRadius), cutterRadius, -halfPi, 0.).Shape();
    const auto stem = cylinder(cutterRadius, offset - cutterRadius, cutterRadius);
    const auto holder = cylinder(offset, length, holderRadius);
    return {{{"ball", nose, bounds(nose)}, {"stem", stem, bounds(stem)}, {"holder", holder, bounds(holder)}}};
}

Point position(const Move& move, double fraction) {
    return {move.from[0] + fraction * (move.to[0] - move.from[0]),
            move.from[1] + fraction * (move.to[1] - move.from[1]),
            move.from[2] + fraction * (move.to[2] - move.from[2])};
}

TopLoc_Location placement(const Point& point) {
    gp_Trsf transform;
    transform.SetTranslation(gp_Vec(point[0], point[1], point[2]));
    return TopLoc_Location(transform);
}

struct Sample {
    double fraction, distance;
    std::string_view component;
};
struct Interval {
    double from, to;
    Sample near;
};
struct Inspection {
    std::optional<Interval> earliest;
    std::optional<Sample> witness;
};

class Checker {
public:
    Checker(TopoDS_Shape fixture, std::array<Part, 3> tool, double clearance, double resolution)
        : fixture(std::move(fixture)), tool(std::move(tool)), fixtureBox(bounds(this->fixture)),
          clearance(clearance), resolution(resolution) {}

    Inspection inspect(const Move& move) {
        if (sweptBoxClears(move)) {
            ++broadClearMoves;
            return {};
        }
        const auto initial = sample(move, 0);
        if (initial.distance <= clearance + kernelGuard)
            return {Interval{0, 0, initial}, initial};
        Inspection result;
        visit(move, 0, 1, result);
        return result;
    }

    std::size_t queries = 0, broadClearMoves = 0;

private:
    const TopoDS_Shape fixture;
    const std::array<Part, 3> tool;
    const Bnd_Box fixtureBox;
    const double clearance, resolution;

    bool sweptBoxClears(const Move& move) const {
        const auto a = placement(move.from), b = placement(move.to);
        for (const auto& part : tool) {
            auto swept = part.box.Transformed(a.Transformation());
            swept.Add(part.box.Transformed(b.Transformation()));
            if (swept.Distance(fixtureBox) <= clearance + kernelGuard) return false;
        }
        return true;
    }

    Sample sample(const Move& move, double at) {
        const auto location = placement(position(move, at));
        Sample closest{at, std::numeric_limits<double>::infinity(), {}};
        for (const auto& part : tool) {
            if (part.box.Transformed(location.Transformation()).Distance(fixtureBox) > closest.distance + kernelGuard)
                continue;
            if (++queries > maxDistanceQueries)
                throw std::runtime_error("Fixture distance query budget exceeded");
            BRepExtrema_DistShapeShape distance;
            distance.LoadS1(part.shape.Moved(location));
            distance.LoadS2(fixture);
            distance.SetDeflection(kernelGuard / 10);
            if (!distance.Perform() || !distance.IsDone())
                throw std::runtime_error("OCCT fixture distance did not converge");
            const double gap = distance.InnerSolution() ? 0. : distance.Value();
            if (!std::isfinite(gap) || gap < 0) throw std::runtime_error("OCCT returned invalid clearance");
            if (gap < closest.distance) closest = {at, gap, part.name};
            if (gap == 0) break;
        }
        return closest;
    }

    void visit(const Move& move, double left, double right, Inspection& result) {
        const double middle = (left + right) / 2;
        const auto center = sample(move, middle);
        const double span = (right - left) * move.length;
        // The distance to stationary geometry can fall by at most the translation distance.
        if (center.distance > clearance + kernelGuard + span / 2) return;
        if (span <= resolution) {
            Sample nearest = center;
            for (const auto fraction : {left, right}) {
                const auto endpoint = sample(move, fraction);
                if (endpoint.distance < nearest.distance) nearest = endpoint;
            }
            if (!result.earliest) result.earliest = Interval{left, right, nearest};
            if (nearest.distance <= clearance + kernelGuard) result.witness = nearest;
            return;
        }
        visit(move, left, middle, result);
        if (!result.witness) visit(move, middle, right, result);
    }
};

void writeSample(std::ostream& out, const Move& move, const Sample& sample) {
    const auto point = position(move, sample.fraction);
    out << "{\"component\":\"" << sample.component << "\",\"distanceMm\":" << sample.distance
        << ",\"pathFraction\":" << sample.fraction << ",\"timeSeconds\":" << move.timeAt(sample.fraction)
        << ",\"tipMm\":[" << point[0] << ',' << point[1] << ',' << point[2] << "]}";
}
}

int main(int argc, char** argv) {
    if (argc != 10) {
        std::cerr << "Usage: panai-mill-clearance MOTION.csv FIXTURE_CAD BALL_DIAMETER_MM HOLDER_DIAMETER_MM HOLDER_OFFSET_MM "
                     "HOLDER_LENGTH_MM CLEARANCE_MM LOCALIZATION_MM NEW_REPORT.json\n";
        return 64;
    }
    try {
        MotionReader input(argv[1]);
        const double radius = boundedNumber(argv[3], 0.002, 20000) / 2;
        const double holderRadius = boundedNumber(argv[4], 0.002, 20000) / 2;
        const double offset = boundedNumber(argv[5], radius + 0.001, 20000);
        const double length = boundedNumber(argv[6], 0.001, 20000);
        const double clearance = boundedNumber(argv[7], 0, 10000);
        const double resolution = boundedNumber(argv[8], 0.001, 10);
        Checker checker(loadFixture(argv[2]), toolAssembly(radius, holderRadius, offset, length), clearance, resolution);
        Move move, blocked;
        Inspection result;
        std::size_t count = 0;
        while (input.next(move)) {
            count = move.id;
            if (result.earliest) continue;
            result = checker.inspect(move);
            if (result.earliest) blocked = move;
        }
        if (!count) throw std::invalid_argument("Motion file contains no moves");
        const std::string_view status = result.witness ? "clearance-violation" :
            result.earliest ? "clearance-unresolved" : "completed";
        panai::StagedFile output(argv[9]);
        std::ofstream report(output.path());
        report.exceptions(std::ios::badbit | std::ios::failbit);
        report << std::setprecision(17) << "{\"schema\":\"panai.mill-clearance.v1\",\"status\":\""
               << status << "\",\"backend\":\"occt\",\"inputMoves\":" << count
               << ",\"clearedMoves\":" << (result.earliest ? blocked.id - 1 : count)
               << ",\"clearanceMm\":" << clearance << ",\"localizationMm\":" << resolution
               << ",\"kernelGuardMm\":" << kernelGuard << ",\"ballDiameterMm\":" << radius * 2
               << ",\"holderDiameterMm\":" << holderRadius * 2 << ",\"holderOffsetMm\":" << offset
               << ",\"holderLengthMm\":" << length << ",\"broadClearMoves\":" << checker.broadClearMoves
               << ",\"distanceQueries\":" << checker.queries << ",\"issue\":";
        if (result.earliest) {
            const auto& interval = *result.earliest;
            report << "{\"move\":" << blocked.id << ",\"segment\":" << blocked.segment
                   << ",\"phase\":\"" << blocked.phase << "\",\"uncheckedPathFraction\":["
                   << interval.from << ',' << interval.to << "],\"uncheckedSeconds\":["
                   << blocked.timeAt(interval.from) << ',' << blocked.timeAt(interval.to)
                   << "],\"earliestIntervalSample\":";
            writeSample(report, blocked, interval.near);
            report << ",\"violationSample\":";
            if (result.witness) writeSample(report, blocked, *result.witness);
            else report << "null";
            report << '}';
        } else report << "null";
        report << "}\n";
        report.close();
        output.publish();
        std::cout << "{\"schema\":\"panai.mill-clearance.v1\",\"status\":\"" << status << "\"}\n";
        return result.earliest ? 5 : 0;
    } catch (const Standard_Failure& error) {
        std::cerr << error.what() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
    }
    return 65;
}
