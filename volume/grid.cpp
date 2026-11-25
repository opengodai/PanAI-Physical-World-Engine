#include <panai/staged-file.hpp>
#include <openvdb/openvdb.h>
#include <openvdb/io/File.h>
#include <openvdb/tools/LevelSetSphere.h>
#include <nanovdb/io/IO.h>
#include <nanovdb/tools/CreateNanoGrid.h>
#include <nanovdb/tools/NanoToOpenVDB.h>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace fs = std::filesystem;
namespace {
using Vdb = openvdb::FloatGrid;
using Nano = nanovdb::NanoGrid<float>;
Vdb::Ptr loadVdb(const fs::path& path, const std::string& name) {
    openvdb::io::File file(path.string());
    file.open();
    if (!file.hasGrid(name)) throw std::invalid_argument("Grid name is missing from VDB");
    auto grid = openvdb::gridPtrCast<Vdb>(file.readGrid(name));
    if (!grid) throw std::invalid_argument("Expected a float grid");
    return grid;
}

void verify(const Vdb& grid, const Nano& nano) {
    if (grid.getName() != nano.gridName() || grid.activeVoxelCount() != nano.activeVoxelCount() ||
        grid.background() != nano.tree().background() ||
        (grid.getGridClass() == openvdb::GRID_LEVEL_SET) != nano.isLevelSet() ||
        (grid.getGridClass() == openvdb::GRID_FOG_VOLUME) != nano.isFogVolume())
        throw std::runtime_error("Grid name, type, active voxel count or background changed");
    for (const auto& p : {openvdb::Vec3d(0.), openvdb::Vec3d(1.,0.,0.), openvdb::Vec3d(0.,1.,0.),
                          openvdb::Vec3d(0.,0.,1.)}) {
        const auto a = grid.transform().indexToWorld(p);
        const auto b = nano.indexToWorld(nanovdb::Vec3d(p[0], p[1], p[2]));
        for (int axis=0; axis<3; ++axis)
            if (std::abs(a[axis]-b[axis]) > std::max(1e-9, std::abs(a[axis])*1e-12))
                throw std::runtime_error("Grid index-to-world transform changed");
    }
    auto accessor = nano.getAccessor();
    for (auto it=grid.cbeginValueAll(); it; ++it) {
        const auto c = it.getCoord();
        const nanovdb::Coord at(c.x(), c.y(), c.z());
        if (accessor.getValue(at) != *it || accessor.isActive(at) != it.isValueOn())
            throw std::runtime_error("Grid field or active mask changed");
    }
}

void storeVdb(const Vdb::Ptr& grid, const fs::path& target) {
    openvdb::io::File file(target.string());
    file.write(openvdb::GridPtrVec{grid});
    file.close();
}

double positive(const std::string& value) {
    std::size_t end;
    const double number = std::stod(value, &end);
    if (end != value.size() || !std::isfinite(number) || number <= 0.)
        throw std::invalid_argument("Expected a finite positive length");
    return number;
}
}

int main(int argc, char** argv) {
    try {
        openvdb::initialize();
        const std::string action = argc > 1 ? argv[1] : "";
        if (action == "sphere" && argc == 6) {
            const double radius = positive(argv[2]), voxel = positive(argv[3]);
            auto grid = openvdb::tools::createLevelSetSphere<Vdb>(radius, openvdb::Vec3f(0.), voxel);
            if (!grid || !grid->activeVoxelCount()) throw std::runtime_error("Sphere too small for the voxel size");
            grid->setName(argv[4]);
            panai::StagedFile target(argv[5]);
            storeVdb(grid, target.path());
            const auto reopened = loadVdb(target.path(), argv[4]);
            if (reopened->activeVoxelCount() != grid->activeVoxelCount()) throw std::runtime_error("Invalid saved SDF");
            target.publish();
        } else if (action == "info" && argc == 4) {
            const auto grid = loadVdb(argv[2], argv[3]);
            const auto v = grid->voxelSize();
            std::cout << std::setprecision(17) << "{\"activeVoxels\":" << grid->activeVoxelCount()
                << ",\"background\":" << grid->background() << ",\"voxelSize\":[" << v[0] << ',' << v[1] << ',' << v[2]
                << "],\"levelSet\":" << std::boolalpha << (grid->getGridClass() == openvdb::GRID_LEVEL_SET) << "}\n";
        } else if (action == "to-nano" && argc == 5) {
            const auto grid = loadVdb(argv[2], argv[3]);
            if (!grid->transform().isLinear()) throw std::invalid_argument("NanoVDB conversion requires an affine transform");
            auto handle = nanovdb::tools::createNanoGrid(*grid);
            panai::StagedFile target(argv[4]);
            nanovdb::io::writeGrid(target.path().string(), handle);
            auto reopened = nanovdb::io::readGrid(target.path().string(), std::string(argv[3]));
            const auto* result = reopened.grid<float>();
            if (!result) throw std::runtime_error("Cannot reopen the saved NanoVDB float grid");
            verify(*grid, *result);
            target.publish();
        } else if (action == "from-nano" && argc == 5) {
            auto handle = nanovdb::io::readGrid(std::string(argv[2]), std::string(argv[3]));
            const auto* nano = handle.grid<float>();
            if (!nano) throw std::invalid_argument("Expected a named NanoVDB float grid");
            auto grid = nanovdb::tools::nanoToOpenVDB(*nano);
            panai::StagedFile target(argv[4]);
            storeVdb(grid, target.path());
            verify(*loadVdb(target.path(), argv[3]), *nano);
            target.publish();
        } else {
            std::cerr << "Usage: panai-vdb sphere RADIUS VOXEL_SIZE NAME OUT.vdb | info INPUT.vdb NAME | "
                         "to-nano INPUT.vdb NAME OUT.nvdb | from-nano INPUT.nvdb NAME OUT.vdb\n";
            return 64;
        }
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 65; }
}
