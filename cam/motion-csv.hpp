#pragma once

#include <array>
#include <charconv>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>

namespace panai::cam {
using Point = std::array<double, 3>;
inline constexpr char motionHeader[] =
    "move,segment,phase,start_s,end_s,from_x_mm,from_y_mm,from_z_mm,to_x_mm,to_y_mm,to_z_mm,"
    "peak_mm_s,accel_mm_s2,ramp_s,cruise_s";

inline double boundedNumber(const std::string& text, double low, double high) {
    std::size_t consumed = 0;
    const double value = std::stod(text, &consumed);
    if (consumed != text.size() || !std::isfinite(value) || value < low || value > high)
        throw std::invalid_argument("Numeric value is outside the supported range: " + text);
    return value;
}

inline std::size_t positiveIndex(const std::string& text) {
    std::size_t value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc() || result.ptr != text.data() + text.size() || value == 0)
        throw std::invalid_argument("Expected a positive integer index");
    return value;
}

inline bool readLine(std::istream& input, std::string& line, std::size_t maxBytes = 256) {
    if (!std::getline(input, line)) {
        if (!input.eof()) throw std::runtime_error("Failed to read CSV input");
        return false;
    }
    if (line.size() > maxBytes) throw std::invalid_argument("CSV row is too long");
    if (!line.empty() && line.back() == '\r') line.pop_back();
    return true;
}

template<std::size_t N>
std::array<std::string, N> fields(const std::string& line) {
    std::array<std::string, N> values;
    std::size_t start = 0;
    for (std::size_t field = 0; field < N; ++field) {
        const auto end = line.find(',', start);
        if ((end == std::string::npos) != (field == N - 1) || end == start || start == line.size())
            throw std::invalid_argument("Expected complete unquoted CSV rows");
        values[field] = line.substr(start, end == std::string::npos ? end : end - start);
        if (end != std::string::npos) start = end + 1;
    }
    return values;
}

inline std::ifstream openCsv(const std::filesystem::path& path, const std::string& header, std::uintmax_t maxBytes) {
    if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > maxBytes)
        throw std::invalid_argument("Expected a bounded regular CSV file");
    std::ifstream input(path);
    std::string line;
    if (!readLine(input, line) || line != header) throw std::invalid_argument("Unexpected CSV header");
    return input;
}
}
