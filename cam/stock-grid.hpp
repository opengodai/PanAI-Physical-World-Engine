#pragma once

#include "motion-csv.hpp"

#include <algorithm>

namespace panai::cam {
inline constexpr std::size_t maxStockColumns = 1'000'000;
inline constexpr char stockHeightHeader[] = "x_mm,y_mm,height_z_mm";
inline constexpr char stockGridHeader[] = "schema,status,x_min_mm,x_max_mm,y_min_mm,y_max_mm,z_bottom_mm,z_top_mm,nx,ny";
inline constexpr char stockGridSchema[] = "panai.mill-stock-grid.v1";

struct GridAxis {
    double lower, upper, step;
    std::size_t count;

    double center(std::size_t i) const { return lower + (i + 0.5) * step; }
    std::size_t index(double position) const {
        return static_cast<std::size_t>(std::clamp(std::floor((position - lower) / step), 0., double(count)));
    }
};

inline GridAxis stockAxis(double lower, double upper, std::size_t count) {
    if (upper - lower < 0.001 || !count || count > maxStockColumns)
        throw std::invalid_argument("Expected increasing stock limits and a supported column count");
    return {lower, upper, (upper - lower) / count, count};
}

struct StockGrid {
    GridAxis x, y;
    double bottom, top;

    std::size_t columns() const { return x.count * y.count; }
    double area() const { return x.step * y.step; }
    double blankVolume() const { return (x.upper - x.lower) * (y.upper - y.lower) * (top - bottom); }

    void validate() const {
        if (top <= bottom || x.count > maxStockColumns / y.count)
            throw std::invalid_argument("Invalid stock height limits or column budget");
    }
};

inline StockGrid loadCompletedGrid(const std::filesystem::path& stock) {
    auto meta = openCsv(stock / "stock-grid.csv", stockGridHeader, 4096);
    std::string line;
    if (!readLine(meta, line)) throw std::invalid_argument("Missing stock grid metadata");
    const auto row = fields<10>(line);
    if (row[0] != stockGridSchema || row[1] != "completed" || readLine(meta, line))
        throw std::invalid_argument("Expected a completed milling stock grid");
    const auto coordinate = [&](std::size_t i) { return boundedNumber(row[i], -1e6, 1e6); };
    const StockGrid grid{stockAxis(coordinate(2), coordinate(3), positiveIndex(row[8])),
                         stockAxis(coordinate(4), coordinate(5), positiveIndex(row[9])), coordinate(6), coordinate(7)};
    grid.validate();
    return grid;
}

class StockHeightReader {
public:
    StockHeightReader(const std::filesystem::path& stock, const StockGrid& grid)
        : input(openCsv(stock / "stock-height.csv", stockHeightHeader, 96'000'000)), grid(grid) {}

    double next() {
        if (index >= grid.columns() || !readLine(input, line)) throw std::invalid_argument("Incomplete stock grid");
        const auto row = fields<3>(line);
        const auto ix = index % grid.x.count, iy = index / grid.x.count;
        if (boundedNumber(row[0], grid.x.lower, grid.x.upper) != grid.x.center(ix) ||
            boundedNumber(row[1], grid.y.lower, grid.y.upper) != grid.y.center(iy))
            throw std::invalid_argument("Stock height coordinates do not match the ordered grid");
        ++index;
        return boundedNumber(row[2], grid.bottom, grid.top);
    }

    void finish() {
        if (index != grid.columns()) throw std::invalid_argument("Incomplete stock grid");
        if (readLine(input, line)) throw std::invalid_argument("Extra stock grid rows");
    }

private:
    std::ifstream input;
    const StockGrid grid;
    std::size_t index = 0;
    std::string line;
};
}
