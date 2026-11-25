#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <locale>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace bim {
constexpr std::size_t vertex_limit = 2'000'000;
constexpr std::size_t index_limit = 6'000'000;
using Point = std::array<float, 3>;

inline void word(std::ostream& out, std::uint32_t n) {
    for (unsigned shift = 0; shift < 32; shift += 8) out.put(static_cast<char>(n >> shift));
}

inline void glb(const char* path, const char* engine, const std::vector<Point>& points,
                const std::vector<std::uint32_t>& indices = {}, const std::vector<Point>& colors = {}) {
    if (points.empty() || points.size() > vertex_limit || indices.size() > index_limit ||
        indices.size() % 3 || (!colors.empty() && colors.size() != points.size())) {
        throw std::runtime_error("几何为空、无效或超出预览范围");
    }
    const bool mesh = !indices.empty();
    Point low = points.front(), high = points.front();
    for (const auto& point : points) {
        for (std::size_t axis = 0; axis < 3; ++axis) {
            if (!std::isfinite(point[axis])) throw std::runtime_error("几何含无效坐标");
            low[axis] = std::min(low[axis], point[axis]);
            high[axis] = std::max(high[axis], point[axis]);
        }
    }
    if (std::any_of(indices.begin(), indices.end(), [&](auto n) { return n >= points.size(); }))
        throw std::runtime_error("网格索引无效");
    const auto point_bytes = points.size() * sizeof(Point);
    const auto color_bytes = colors.size() * sizeof(Point);
    const auto index_bytes = indices.size() * sizeof(std::uint32_t);
    const auto binary_bytes = point_bytes + color_bytes + index_bytes;
    std::ostringstream json;
    json.imbue(std::locale::classic());
    json.precision(std::numeric_limits<float>::max_digits10);
    json << R"({"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0}],"meshes":[{"primitives":[{"attributes":{"POSITION":0)";
    if (!colors.empty()) json << R"(,"COLOR_0":1)";
    json << "},\"mode\":" << (mesh ? 4 : 0);
    if (mesh) json << ",\"indices\":" << (colors.empty() ? 1 : 2);
    json << "}]}],\"buffers\":[{\"byteLength\":" << binary_bytes << "}],\"bufferViews\":[{\"buffer\":0,\"byteLength\":" << point_bytes << '}';
    if (!colors.empty()) json << ",{\"buffer\":0,\"byteOffset\":" << point_bytes << ",\"byteLength\":" << color_bytes << '}';
    if (mesh) json << ",{\"buffer\":0,\"byteOffset\":" << point_bytes + color_bytes << ",\"byteLength\":" << index_bytes << '}';
    json << "],\"accessors\":[{\"bufferView\":0,\"componentType\":5126,\"type\":\"VEC3\",\"count\":" << points.size()
         << ",\"min\":[" << low[0] << ',' << low[1] << ',' << low[2] << "],\"max\":[" << high[0] << ',' << high[1] << ',' << high[2] << "]}";
    if (!colors.empty()) json << ",{\"bufferView\":1,\"componentType\":5126,\"type\":\"VEC3\",\"count\":" << colors.size() << '}';
    if (mesh) json << ",{\"bufferView\":" << (colors.empty() ? 1 : 2) << ",\"componentType\":5125,\"type\":\"SCALAR\",\"count\":" << indices.size() << '}';
    json << "]}";
    auto header = json.str();
    while (header.size() % 4) header.push_back(' ');
    const auto total = 28 + header.size() + binary_bytes;
    std::ofstream out(path, std::ios::binary);
    word(out, 0x46546c67); word(out, 2); word(out, total);
    word(out, header.size()); word(out, 0x4e4f534a); out << header;
    word(out, binary_bytes); word(out, 0x004e4942);
    out.write(reinterpret_cast<const char*>(points.data()), point_bytes);
    if (color_bytes) out.write(reinterpret_cast<const char*>(colors.data()), color_bytes);
    for (auto index : indices) word(out, index);
    out.close();
    if (!out) throw std::runtime_error("写入预览失败");
    std::cout << "{\"engine\":\"" << engine << "\",\"implementation\":\"cpp\",\"bytes\":" << total
              << ",\"vertices\":" << points.size() << ",\"triangles\":" << indices.size() / 3 << "}\n";
}
}
