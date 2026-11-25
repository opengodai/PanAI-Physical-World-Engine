#include "panai-engine.hpp"
#include <nanovdb/io/IO.h>
#include <nanovdb/tools/CreatePrimitives.h>
#include <cmath>
#include <iostream>
#include <stdexcept>

int main() {
    try {
        const panai::Engine engine;
        if (engine.backendFor(bim::Job::sparseVolumeQuery) != bim::Backend::cuda)
            throw std::runtime_error("expected a CUDA backend");
        const auto sphere = nanovdb::tools::createLevelSetSphere<float>(32.);
        const std::string path = "panai-sphere-test.nvdb";
        nanovdb::io::writeGrid(path, sphere);
        std::vector<panai::Voxel> coordinates;
        for (int x = 24; x <= 40; ++x) coordinates.push_back({x, 0, 0});
        const auto values = engine.sampleNanoVdb(path, coordinates);
        auto reference = sphere.grid<float>()->getAccessor();
        for (std::size_t i = 0; i < coordinates.size(); ++i)
            if (std::abs(values.at(i) - reference.getValue(nanovdb::Coord(coordinates[i][0], 0, 0))) > 1.e-6f)
                throw std::runtime_error("CUDA and CPU sampling disagree");
        if (!(values.front() < 0 && values.back() > 0) || std::abs(values.at(8)) > 1.e-6f)
            throw std::runtime_error("sphere samples have the wrong signed distance");
        std::cout << "{\"engine\":\"" << panai::engineName << "\",\"backend\":\"cuda\",\"samplesChecked\":"
                  << values.size() << "}\n";
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
