#include "motion-replay.hpp"
#include "stock-grid.hpp"
#include <panai/staged-directory.hpp>

#include <algorithm>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string_view>
#include <vector>

namespace {
using namespace panai::cam;
constexpr std::size_t maxCandidateVisits = 150'000'000;

GridAxis gridAxis(double lower, double upper, double pitch) {
    const double width = upper - lower;
    if (width < 0.001) throw std::invalid_argument("Stock axes need increasing limits at least one micrometre apart");
    const double count = std::ceil(width / pitch);
    if (count > maxStockColumns) throw std::invalid_argument("Stock grid exceeds one million columns");
    return stockAxis(lower, upper, static_cast<std::size_t>(count));
}

class BallSweep {
public:
    BallSweep(const Point& from, const Point& to, double radius)
        : a(from), b(to), radius(radius), dx(b[0] - a[0]), dy(b[1] - a[1]), dz(b[2] - a[2]),
          length(std::hypot(dx, dy)), ux(length == 0 ? 0 : dx / length), uy(length == 0 ? 0 : dy / length),
          slopeRatio(length == 0 ? 0 : dz / std::hypot(length, dz)) {}

    double floorAt(double x, double y) const {
        const double rx = x - a[0], ry = y - a[1];
        const double miss = length == 0 ? std::hypot(rx, ry) : std::abs(rx * uy - ry * ux);
        if (miss > radius) return std::numeric_limits<double>::infinity();
        const double sectionSquared = (radius + miss) * (radius - miss);
        if (length == 0) return std::min(a[2], b[2]) + radius - std::sqrt(sectionSquared);

        const double reach = std::sqrt(sectionSquared);
        const double along = rx * ux + ry * uy;
        const double low = std::max(0., along - reach), high = std::min(length, along + reach);
        if (high < low) return std::numeric_limits<double>::infinity();
        // Minimize the lower spherical surface over the part of the segment within reach of this column.
        const double s = std::clamp(along - reach * slopeRatio, low, high);
        const double relative = s - along;
        return a[2] + dz * (s / length) + radius -
            std::sqrt(std::max(0., sectionSquared - relative * relative));
    }

private:
    const Point a, b;
    const double radius, dx, dy, dz, length, ux, uy, slopeRatio;
};

struct Stock : StockGrid {
    double radius;
    std::vector<double> heights;
    bool resumed;
    std::size_t candidateVisits = 0;

    long double startingVolume() const {
        if (!resumed) return blankVolume();
        long double thickness = 0.;
        for (const auto height : heights) thickness += height - bottom;
        return thickness * area();
    }

    double sweep(const Point& from, const Point& to, bool remove) {
        if (std::min(from[2], to[2]) >= top) return 0.;
        const auto xmin = x.index(std::min(from[0], to[0]) - radius);
        const auto xmax = std::min(x.count, x.index(std::max(from[0], to[0]) + radius) + 1);
        const auto ymin = y.index(std::min(from[1], to[1]) - radius);
        const auto ymax = std::min(y.count, y.index(std::max(from[1], to[1]) + radius) + 1);
        candidateVisits += (xmax - xmin) * (ymax - ymin);
        if (candidateVisits > maxCandidateVisits) throw std::invalid_argument("Tool sweep exceeds the stock replay budget");
        const BallSweep tool(from, to, radius);
        long double sum = 0.;
        for (auto iy = ymin; iy < ymax; ++iy) {
            const auto cy = y.center(iy);
            for (auto ix = xmin; ix < xmax; ++ix) {
                auto& old = heights[iy * x.count + ix];
                const double floor = std::max(bottom, tool.floorAt(x.center(ix), cy));
                const double roundoff = 32 * std::numeric_limits<double>::epsilon() * std::max(1., std::abs(old));
                if (floor < old - roundoff) {
                    sum += old - floor;
                    if (remove) old = floor;
                }
            }
        }
        return static_cast<double>(sum * area());
    }
};

Stock makeStock(char** argv) {
    const double pitch = boundedNumber(argv[9], 0.001, 1e6);
    auto bound = [&](int i) { return boundedNumber(argv[i], -1e6, 1e6); };
    const StockGrid grid{gridAxis(bound(2), bound(3), pitch), gridAxis(bound(4), bound(5), pitch), bound(6), bound(7)};
    grid.validate();
    const double radius = boundedNumber(argv[8], 0.002, 2e6) / 2;
    return {grid, radius, std::vector<double>(grid.columns(), grid.top), false};
}

Stock resumeStock(const std::filesystem::path& source, double radius) {
    const auto grid = loadCompletedGrid(source);
    StockHeightReader reader(source, grid);
    Stock stock{grid, radius, {}, true};
    stock.heights.reserve(grid.columns());
    for (std::size_t i = 0; i < grid.columns(); ++i)
        stock.heights.push_back(reader.next());
    reader.finish();
    return stock;
}

std::ofstream openOutput(const panai::StagedDirectory& output, std::string_view name) {
    std::ofstream stream(output.file(name));
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream << std::setprecision(17);
    return stream;
}

int replay(MotionReader& input, Stock& stock, panai::StagedDirectory& output) {
    const auto initial = stock.startingVolume();
    auto events = openOutput(output, "stock-removal.csv");
    events << "move,segment,phase,start_s,end_s,removed_mm3,cumulative_removed_mm3,average_removal_mm3_s,interference_mm3\n";
    Move move;
    std::size_t count = 0, blockedMove = 0, airMoves = 0;
    double stop = 0., interference = 0.;
    long double volume = 0.;
    std::string_view status = "completed";
    while (input.next(move)) {
        count = move.id;
        if (blockedMove) continue;
        if (count == 1) {
            interference = stock.sweep(move.from, move.from, false);
            if (interference > 0) status = "initial-interference";
        }
        double removed = 0.;
        if (interference == 0) {
            const double change = stock.sweep(move.from, move.to, move.feeds());
            if (move.feeds()) {
                removed = change;
                if (removed == 0) ++airMoves;
            } else if (change > 0) {
                interference = change;
                status = "rapid-interference";
            }
        }
        if (interference > 0) blockedMove = count;
        else stop = move.end;
        volume += removed;
        events << move.id << ',' << move.segment << ',' << move.phase << ',' << move.start << ',' << move.end
               << ',' << removed << ',' << volume << ',' << removed / (move.end - move.start) << ',' << interference << '\n';
    }
    if (!count) throw std::invalid_argument("Motion file contains no moves");
    events.close();

    auto heights = openOutput(output, "stock-height.csv");
    heights << stockHeightHeader << '\n';
    long double remainingHeight = 0.;
    for (std::size_t iy = 0; iy < stock.y.count; ++iy) {
        for (std::size_t ix = 0; ix < stock.x.count; ++ix) {
            const double height = stock.heights[iy * stock.x.count + ix];
            remainingHeight += height - stock.bottom;
            heights << stock.x.center(ix) << ',' << stock.y.center(iy) << ',' << height << '\n';
        }
    }
    heights.close();
    auto grid = openOutput(output, "stock-grid.csv");
    grid << stockGridHeader << '\n' << stockGridSchema << ',' << status << ','
         << stock.x.lower << ',' << stock.x.upper << ',' << stock.y.lower << ',' << stock.y.upper << ','
         << stock.bottom << ',' << stock.top << ',' << stock.x.count << ',' << stock.y.count << '\n';
    grid.close();
    const auto remaining = stock.area() * remainingHeight;
    auto report = openOutput(output, "result.json");
    report << "{\"schema\":\"panai.mill-stock.v1\",\"status\":\"" << status << "\",\"inputMoves\":" << count
           << ",\"completedMoves\":" << (blockedMove ? blockedMove - 1 : count)
           << ",\"blockedMove\":" << (blockedMove ? std::to_string(blockedMove) : "null")
           << ",\"completedThroughSeconds\":" << stop << ",\"airFeedMoves\":" << airMoves
           << ",\"ballDiameterMm\":" << 2 * stock.radius << ",\"stockBottomMm\":" << stock.bottom
           << ",\"stockTopMm\":" << stock.top << ",\"xMinMm\":" << stock.x.lower
           << ",\"xMaxMm\":" << stock.x.upper << ",\"yMinMm\":" << stock.y.lower
           << ",\"yMaxMm\":" << stock.y.upper << ",\"columnsX\":" << stock.x.count
           << ",\"columnsY\":" << stock.y.count << ",\"cellSizeXMm\":" << stock.x.step
           << ",\"cellSizeYMm\":" << stock.y.step << ",\"initialVolumeMm3\":" << initial
           << ",\"remainingVolumeMm3\":" << remaining << ",\"removedVolumeMm3\":" << volume
           << ",\"resumed\":" << (stock.resumed ? "true" : "false")
           << ",\"blankVolumeMm3\":" << stock.blankVolume()
           << ",\"totalRemovedVolumeMm3\":" << std::max(0.L, stock.blankVolume() - remaining)
           << ",\"volumeBalanceResidualMm3\":" << initial - remaining - volume
           << ",\"interferenceVolumeMm3\":" << interference << "}\n";
    report.close();
    output.publish();
    std::cout << "{\"schema\":\"panai.mill-stock.v1\",\"status\":\"" << status
              << "\",\"removedVolumeMm3\":" << std::setprecision(17) << volume << "}\n";
    return blockedMove ? 5 : 0;
}
}

int main(int argc, char** argv) {
    const bool resume = argc >= 3 && std::string_view(argv[2]) == "--resume";
    if (argc != (resume ? 6 : 11)) {
        std::cerr << "Usage: panai-mill-stock MOTION.csv X_MIN X_MAX Y_MIN Y_MAX Z_BOTTOM Z_TOP "
                     "BALL_DIAMETER_MM MAX_GRID_PITCH_MM NEW_OUTPUT_DIR\n"
                     "       panai-mill-stock MOTION.csv --resume PREVIOUS_STOCK_DIR BALL_DIAMETER_MM NEW_OUTPUT_DIR\n";
        return 64;
    }
    try {
        MotionReader input(argv[1]);
        auto stock = resume ? resumeStock(argv[3], boundedNumber(argv[4], 0.002, 2e6) / 2) : makeStock(argv);
        panai::StagedDirectory output(argv[argc - 1]);
        return replay(input, stock, output);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}
