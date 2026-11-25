#include "exact.hpp"
#include <BRepBndLib.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <Bnd_Box.hxx>
#include <Standard_Failure.hxx>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <vector>
#ifdef __linux__
#include <cerrno>
#include <cstdlib>
#include <fcntl.h>
#include <linux/fs.h>
#include <sys/syscall.h>
#include <system_error>
#include <unistd.h>
#endif

namespace cad = panai::cad;

namespace {
double number(const std::string& input) {
    std::size_t end = 0;
    const double value = std::stod(input, &end);
    if (end != input.size() || !std::isfinite(value))
        throw std::invalid_argument("Expected a finite dimension in millimeters");
    return value;
}

double solidVolume(const TopoDS_Shape& shape) {
    const auto measured = cad::measure(shape);
    if (measured.solids != 1 || measured.solidVolume <= 0)
        throw std::invalid_argument("Expected one valid solid with positive volume");
    return measured.solidVolume;
}

bool equalVolume(double expected, double actual) {
    return std::abs(expected - actual) <= std::max(1e-6, std::abs(expected) * 1e-7);
}

struct Stock {
    gp_Pnt low;
    gp_Pnt high;
    double split;

    TopoDS_Shape shape(std::string_view half = {}) const {
        auto a = low, b = high;
        if (half == "lower") b.SetZ(split);
        if (half == "upper") a.SetZ(split);
        return BRepPrimAPI_MakeBox(a, b).Shape();
    }
};

Stock makeStock(const TopoDS_Shape& part, double split, double margin) {
    if (margin <= 0) throw std::invalid_argument("Expected a positive mold stock margin");
    Bnd_Box bounds;
    BRepBndLib::AddOptimal(part, bounds, false, false);
    if (bounds.IsVoid() || bounds.IsOpen()) throw std::invalid_argument("Casting needs finite bounds");
    double x0, y0, z0, x1, y1, z1;
    bounds.Get(x0, y0, z0, x1, y1, z1);
    if (!(z0 < split && split < z1))
        throw std::invalid_argument("The split plane must be inside the casting Z bounds");
    const gp_Pnt low(x0 - margin, y0 - margin, z0 - margin), high(x1 + margin, y1 + margin, z1 + margin);
    for (double value : {low.X(), low.Y(), low.Z(), high.X(), high.Y(), high.Z()})
        if (!std::isfinite(value)) throw std::invalid_argument("Mold stock bounds overflow");
    return {low, high, split};
}

struct Mold {
    TopoDS_Shape shape;
    double stockVolume;
    double cavityVolume;
    double moldVolume;
};

Mold subtractCavity(const TopoDS_Shape& stock, const TopoDS_Shape& cavity) {
    const double stockVolume = solidVolume(stock);
    const auto recess = cad::measure(cad::booleanShape(cad::Operation::intersect, stock, cavity));
    const auto mold = cad::booleanShape(cad::Operation::subtract, stock, cavity);
    const double moldVolume = solidVolume(mold);
    if (recess.solidVolume <= 0.0 || !equalVolume(stockVolume, moldVolume + recess.solidVolume))
        throw std::runtime_error("Mold half failed the solid and volume checks");
    return {mold, stockVolume, recess.solidVolume, moldVolume};
}

#ifdef __linux__
namespace fs = std::filesystem;

// Stage every solid and its receipt before publishing the complete directory.
class KitOutput {
public:
    explicit KitOutput(const fs::path& output) : target_(fs::absolute(output)) {
        auto pattern = (target_.parent_path() / ".panai-mold-XXXXXX").string();
        if (!::mkdtemp(pattern.data()))
            throw std::system_error(errno, std::generic_category(), "Stage mold kit");
        staged_ = pattern;
    }
    KitOutput(const KitOutput&) = delete;
    ~KitOutput() {
        if (!staged_.empty()) {
            std::error_code ignored;
            fs::remove_all(staged_, ignored);
        }
    }
    fs::path file(std::string_view name) const { return staged_ / name; }
    void publish() {
        if (::syscall(SYS_renameat2, AT_FDCWD, staged_.c_str(), AT_FDCWD, target_.c_str(), RENAME_NOREPLACE) != 0)
            throw std::system_error(errno, std::generic_category(), "Publish new mold kit");
        staged_.clear();
    }
private:
    fs::path target_, staged_;
};

struct Insert {
    std::string name;
    TopoDS_Shape shape;
};

int kit(int argc, char** argv) {
    const auto part = cad::readShape(argv[2]);
    const auto partVolume = solidVolume(part);
    const auto layout = makeStock(part, number(argv[3]), number(argv[4]));
    auto envelope = part;
    std::vector<Insert> cores, feeds;
    for (int i = 6; i < argc; i += 2) {
        const std::string_view role(argv[i]);
        if (role != "--core" && role != "--gate" && role != "--riser")
            throw std::invalid_argument("Expected --core, --gate or --riser followed by a solid file");
        auto shape = cad::readShape(argv[i + 1]);
        solidVolume(shape);
        if (role == "--core") {
            cores.push_back({"core-" + std::to_string(cores.size() + 1) + ".step", std::move(shape)});
        } else {
            auto connected = cad::booleanShape(cad::Operation::unite, envelope, shape);
            if (cad::measure(connected).solids != 1)
                throw std::invalid_argument("Feed solid must connect to the casting or a preceding feed solid");
            envelope = std::move(connected);
            feeds.push_back({std::string(role.substr(2)) + "-" + std::to_string(feeds.size() + 1) + ".step",
                             std::move(shape)});
        }
    }
    const auto lower = subtractCavity(layout.shape("lower"), envelope);
    const auto upper = subtractCavity(layout.shape("upper"), envelope);
    // The stock boundary trims feed channels whose inlet opens to the exterior.
    auto metal = cad::booleanShape(cad::Operation::intersect, layout.shape(), envelope);
    const double voidVolume = solidVolume(metal);
    if (!equalVolume(voidVolume, lower.cavityVolume + upper.cavityVolume))
        throw std::runtime_error("Cavity volume changed across the split");
    auto castingMetal = part;
    double coreVolume = 0;
    for (const auto& core : cores) {
        const double volume = solidVolume(core.shape);
        const auto overlap = cad::booleanShape(cad::Operation::intersect, castingMetal, core.shape);
        if (!equalVolume(volume, cad::measure(overlap).solidVolume))
            throw std::invalid_argument("Core is outside the casting envelope or overlaps another core");
        castingMetal = cad::booleanShape(cad::Operation::subtract, castingMetal, core.shape);
        metal = cad::booleanShape(cad::Operation::subtract, metal, core.shape);
        coreVolume += volume;
    }
    const double metalVolume = solidVolume(metal);
    if (!equalVolume(voidVolume, metalVolume + coreVolume))
        throw std::runtime_error("Metal and core volumes do not balance");
    KitOutput output(argv[5]);
    cad::writeShape(lower.shape, output.file("lower.step"));
    cad::writeShape(upper.shape, output.file("upper.step"));
    cad::writeShape(metal, output.file("metal.step"));
    for (const auto& component : cores) cad::writeShape(component.shape, output.file(component.name));
    for (const auto& component : feeds) cad::writeShape(component.shape, output.file(component.name));
    std::ostringstream receipt;
    receipt << std::setprecision(17) << "{\"splitZMm\":" << layout.split << ",\"grossCastingVolumeMm3\":"
            << partVolume << ",\"cavityVolumeMm3\":" << voidVolume << ",\"coreVolumeMm3\":" << coreVolume
            << ",\"metalVolumeMm3\":" << metalVolume << ",\"lowerMoldVolumeMm3\":" << lower.moldVolume
            << ",\"upperMoldVolumeMm3\":" << upper.moldVolume << ",\"components\":[";
    const char* separator = "";
    for (const auto* group : {&cores, &feeds})
        for (const auto& component : *group) {
            receipt << separator << '"' << component.name << '"';
            separator = ",";
        }
    receipt << "]}\n";
    std::ofstream manifest(output.file("result.json"));
    manifest.exceptions(std::ios::badbit | std::ios::failbit);
    manifest << receipt.str();
    manifest.close();
    output.publish();
    std::cout << receipt.str();
    return 0;
}
#endif
}

int main(int argc, char** argv) {
    const std::string_view action = argc > 1 ? argv[1] : "";
    try {
#ifdef __linux__
        if (action == "mold-kit" && argc >= 6 && (argc - 6) % 2 == 0) return kit(argc, argv);
#endif
        if (argc != 7 || action != "mold-half") {
            std::cerr << "Usage: casting mold-half PART SPLIT_Z_MM MARGIN_MM lower|upper FILE\n"
                         "       casting mold-kit GROSS_PART SPLIT_Z_MM MARGIN_MM NEW_DIR [--core FILE | --gate FILE | --riser FILE]...\n";
            return 64;
        }
        const double split = number(argv[3]);
        const double margin = number(argv[4]);
        const std::string_view half(argv[5]);
        if (half != "lower" && half != "upper") throw std::invalid_argument("Expected lower or upper half");
        const auto part = cad::readShape(argv[2]);
        solidVolume(part);
        const auto mold = subtractCavity(makeStock(part, split, margin).shape(half), part);
        cad::writeShape(mold.shape, argv[6]);
        std::cout << std::setprecision(17) << "{\"half\":\"" << half << "\",\"splitZMm\":" << split
                  << ",\"stockVolumeMm3\":" << mold.stockVolume << ",\"cavityVolumeMm3\":" << mold.cavityVolume
                  << ",\"moldVolumeMm3\":" << mold.moldVolume << "}\n";
        return 0;
    } catch (const Standard_Failure& error) {
        std::cerr << error.GetMessageString() << '\n';
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
    }
    return 65;
}
