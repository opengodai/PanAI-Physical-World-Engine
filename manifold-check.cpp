#include "panai-engine.hpp"
#include <manifold/manifold.h>
#include <cmath>
#include <iostream>

int main() {
    using manifold::Manifold;
    const auto body = Manifold::Cube({2, 2, 2});
    const auto tool = Manifold::Cube({1, 1, 4}).Translate({0.5, 0.5, -1});
    const panai::Engine engine;
    if (engine.backendFor(bim::Job::meshBoolean) != bim::Backend::cpu) return 1;
    const auto a = body.GetMeshGL64(), b = tool.GetMeshGL64();
    const auto cut = engine.meshBoolean(panai::BooleanOperation::subtract, {a.vertProperties, a.triVerts},
                                        {b.vertProperties, b.triVerts});
    manifold::MeshGL64 mesh;
    mesh.numProp = 3;
    mesh.vertProperties = cut.mesh.positions;
    mesh.triVerts = cut.mesh.indices;
    const Manifold reopened(mesh);
    if (reopened.Status() != Manifold::Error::NoError || reopened.IsEmpty() ||
        std::abs(reopened.Volume() - 6.0) > 1.e-6 || reopened.Genus() != 1) {
        std::cerr << "Manifold mesh Boolean roundtrip failed\n";
        return 1;
    }
    std::cout << "{\"engine\":\"Manifold\",\"backend\":\"cpu\",\"volume\":" << reopened.Volume()
              << ",\"genus\":" << reopened.Genus() << ",\"triangles\":" << reopened.NumTri() << "}\n";
}
