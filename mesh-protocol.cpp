#include "mesh-protocol.hpp"
#include <algorithm>

#include <cmath>
#include <iomanip>
#include <iostream>
#include <locale>
#include <stdexcept>
#include <string_view>

namespace {
constexpr std::size_t maxItems = 300000;

panai::Mesh readMesh() {
    std::size_t positions = 0, indices = 0;
    if (!(std::cin >> positions >> indices) || positions > maxItems || indices > maxItems ||
        positions < 12 || indices < 12 || positions % 3 || indices % 3)
        throw std::invalid_argument("invalid input mesh counts");
    panai::Mesh mesh;
    mesh.positions.resize(positions);
    mesh.indices.resize(indices);
    for (auto& value : mesh.positions)
        if (!(std::cin >> value) || !std::isfinite(value) || std::abs(value) > 1.e7)
            throw std::invalid_argument("invalid vertex");
    for (auto& index : mesh.indices)
        if (!(std::cin >> index) || index >= positions / 3)
            throw std::invalid_argument("invalid triangle index");
    return mesh;
}

template<class T>
void writeArray(const std::vector<T>& values) {
    std::cout << '[';
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i) std::cout << ',';
        std::cout << values[i];
    }
    std::cout << ']';
}
}

int panai::cli::meshBoolean(const Engine& engine, std::string_view operation) {
    panai::BooleanOperation method;
    if (operation == "union") method = panai::BooleanOperation::unite;
    else if (operation == "intersection") method = panai::BooleanOperation::intersect;
    else if (operation == "subtract") method = panai::BooleanOperation::subtract;
    else return 64;
    std::cin.imbue(std::locale::classic());
    std::cout.imbue(std::locale::classic());
    const auto a = readMesh(), b = readMesh();
    std::cin >> std::ws;
    if (!std::cin.eof()) return 65;
    const auto result = engine.meshBoolean(method, a, b);
    if (result.mesh.positions.size() > maxItems || result.mesh.indices.size() > maxItems ||
        !std::isfinite(result.volume) ||
        !std::all_of(result.mesh.positions.begin(), result.mesh.positions.end(),
                     [](double value) { return std::isfinite(value); }))
        return 65;
    std::cout << std::setprecision(17)
              << "{\"engine\":\"" << panai::engineName << "\",\"version\":\"" << panai::engineVersion
              << "\",\"backend\":\"cpu\",\"volume\":" << result.volume << ",\"genus\":" << result.genus
              << ",\"mesh\":{\"positions\":";
    writeArray(result.mesh.positions);
    std::cout << ",\"indices\":";
    writeArray(result.mesh.indices);
    std::cout << "}}\n";
    return 0;
}
