#include <panai/staged-file.hpp>
#include "motion-csv.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using namespace panai::cam;
struct Axis {
    double minimum, maximum, speed, acceleration;
};
using Machine = std::array<Axis, 3>;
constexpr std::size_t maxContacts = 1'000'000;

Machine readMachine(const char* path) {
    auto input = openCsv(path, "axis,min_mm,max_mm,max_speed_mm_s,max_accel_mm_s2", 4096);
    Machine machine;
    std::string line;
    for (std::size_t index = 0; index < machine.size(); ++index) {
        if (!readLine(input, line)) throw std::invalid_argument("Missing machine axis");
        const auto row = fields<5>(line);
        if (row[0] != std::string(1, "XYZ"[index])) throw std::invalid_argument("Machine axes must be X, Y, Z in order");
        auto& axis = machine[index];
        axis = {boundedNumber(row[1], -1e6, 1e6), boundedNumber(row[2], -1e6, 1e6),
                boundedNumber(row[3], 0.001, 100000), boundedNumber(row[4], 0.001, 1000000)};
        if (axis.minimum >= axis.maximum) throw std::invalid_argument("Invalid machine travel limits");
    }
    if (readLine(input, line)) throw std::invalid_argument("Expected exactly three machine axes");
    return machine;
}

void checkPosition(const Machine& machine, const Point& point) {
    for (std::size_t axis = 0; axis < point.size(); ++axis)
        if (point[axis] < machine[axis].minimum || point[axis] > machine[axis].maximum)
            throw std::invalid_argument(std::string("Tool position exceeds ") + "XYZ"[axis] + " travel");
}

struct Motion {
    const Machine& machine;
    std::ostream& output;
    Point position{};
    double seconds = 0., cutDistance = 0., totalDistance = 0.;
    std::size_t moves = 0;

    void move(std::string_view kind, std::size_t segment, const Point& target, double feed) {
        const Point delta{target[0] - position[0], target[1] - position[1], target[2] - position[2]};
        const double distance = std::hypot(delta[0], delta[1], delta[2]);
        if (distance == 0.) return;
        double speed = feed, acceleration = std::numeric_limits<double>::infinity();
        for (std::size_t axis = 0; axis < delta.size(); ++axis) {
            const double direction = std::abs(delta[axis]) / distance;
            if (direction == 0.) continue;
            speed = std::min(speed, machine[axis].speed / direction);
            acceleration = std::min(acceleration, machine[axis].acceleration / direction);
        }
        const double peak = std::min(speed, std::sqrt(distance * acceleration));
        const double rampTime = peak / acceleration;
        const double cruiseTime = std::max(0., distance / peak - rampTime);
        const double end = seconds + 2 * rampTime + cruiseTime;
        if (!std::isfinite(end) || end <= seconds)
            throw std::invalid_argument("Motion duration is below representable precision or exceeds the time range");
        output << ++moves << ',' << segment << ',' << kind << ',' << seconds << ',' << end
               << ',' << position[0] << ',' << position[1] << ',' << position[2]
               << ',' << target[0] << ',' << target[1] << ',' << target[2]
               << ',' << peak << ',' << acceleration << ',' << rampTime << ',' << cruiseTime << '\n';
        position = target;
        seconds = end;
        totalDistance += distance;
        if (kind == "cut") cutDistance += distance;
    }
};
}

int main(int argc, char** argv) {
    if (argc != 8) {
        std::cerr << "Usage: panai-mill-motion CL.csv MACHINE.csv CLEARANCE_Z_MM OBSTACLE_TOP_Z_MM "
                     "CUT_MM_S PLUNGE_MM_S NEW_MOTION.csv\n";
        return 64;
    }
    try {
        auto contacts = openCsv(argv[1], "segment,x_mm,y_mm,z_mm", 96'000'000);
        const auto machine = readMachine(argv[2]);
        const double clearance = boundedNumber(argv[3], machine[2].minimum, machine[2].maximum);
        const double obstacle = boundedNumber(argv[4], -1e6, 1e6);
        const double cut = boundedNumber(argv[5], 0.001, 100000);
        const double plunge = boundedNumber(argv[6], 0.001, 100000);
        if (clearance <= obstacle) throw std::invalid_argument("Clearance must exceed the declared obstacle top");
        const double rapid = std::numeric_limits<double>::infinity();
        panai::StagedFile file(argv[7]);
        std::ofstream output(file.path());
        output.exceptions(std::ios::badbit | std::ios::failbit);
        output << std::setprecision(17) << motionHeader << '\n';
        Motion motion{machine, output};
        std::string line;
        std::size_t segment = 0, count = 0;
        while (readLine(contacts, line)) {
            if (++count > maxContacts) throw std::invalid_argument("Toolpath exceeds one million contact points");
            const auto row = fields<4>(line);
            const auto next = positiveIndex(row[0]);
            if (next < segment || next > segment + 1)
                throw std::invalid_argument("Toolpath segment IDs must be consecutive and ordered");
            const Point point{boundedNumber(row[1], -1e6, 1e6), boundedNumber(row[2], -1e6, 1e6),
                              boundedNumber(row[3], -1e6, 1e6)};
            checkPosition(machine, point);
            if (point[2] >= clearance) throw std::invalid_argument("Contact point must lie below the clearance plane");
            if (next != segment) {
                const Point entry{point[0], point[1], clearance};
                if (segment == 0) {
                    motion.position = entry;
                } else {
                    motion.move("retract", segment, {motion.position[0], motion.position[1], clearance}, rapid);
                    motion.move("traverse", next, entry, rapid);
                }
                motion.move("plunge", next, point, plunge);
            } else {
                motion.move("cut", next, point, cut);
            }
            segment = next;
        }
        if (!count) throw std::invalid_argument("Toolpath has no contact points");
        motion.move("retract", segment, {motion.position[0], motion.position[1], clearance}, rapid);
        output.close();
        file.publish();
        std::cout << std::setprecision(17) << "{\"schema\":\"panai.mill-motion.v1\",\"contactPoints\":" << count
                  << ",\"segments\":" << segment << ",\"moves\":" << motion.moves
                  << ",\"cutDistanceMm\":" << motion.cutDistance << ",\"totalDistanceMm\":" << motion.totalDistance
                  << ",\"modeledSeconds\":" << motion.seconds << "}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}
