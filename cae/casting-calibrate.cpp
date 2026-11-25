#include <mfem.hpp>
#include <panai/staged-file.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <set>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace {
struct Sample {
    std::array<double, 3> point{};
    bool defect = false, training = false;
    double criterion = 0.;
};

std::vector<Sample> readSamples(const char* path) {
    std::ifstream input(path);
    std::string line;
    std::getline(input, line);
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line != "x_m,y_m,z_m,defect,split")
        throw std::invalid_argument("Expected x_m,y_m,z_m,defect,split");
    std::set<std::array<double, 3>> unique;
    std::vector<Sample> samples;
    while (std::getline(input, line)) {
        std::istringstream row(line);
        Sample sample;
        char delimiter;
        int label;
        for (double& coordinate : sample.point)
            if (!(row >> coordinate >> delimiter) || delimiter != ',' || !std::isfinite(coordinate))
                throw std::invalid_argument("Invalid inspection coordinate");
        std::string split, extra;
        if (!(row >> label >> delimiter >> split) || delimiter != ',' || (label != 0 && label != 1) ||
            (split != "train" && split != "check") || row >> extra || !unique.insert(sample.point).second)
            throw std::invalid_argument("Expected unique points with defect 0 or 1 and train or check");
        sample.defect = label == 1;
        sample.training = split == "train";
        samples.push_back(sample);
        if (samples.size() > 100000) throw std::invalid_argument("Too many inspection points");
    }
    if (!input.eof() || samples.empty()) throw std::invalid_argument("Unreadable or empty inspection dataset");
    return samples;
}

struct Score {
    std::size_t tp = 0, fp = 0, tn = 0, fn = 0;
    double balanced() const { return (double(tp)/(tp+fn) + double(tn)/(tn+fp)) / 2.; }
};

Score evaluate(const std::vector<Sample>& samples, bool train, double threshold) {
    Score score;
    for (const auto& sample : samples) {
        if (sample.training != train) continue;
        const bool flagged = sample.criterion < threshold;
        if (sample.defect) ++(flagged ? score.tp : score.fn);
        else ++(flagged ? score.fp : score.tn);
    }
    if ((!score.tp && !score.fn) || (!score.tn && !score.fp))
        throw std::invalid_argument("Train and check each need both defect and nondefect observations");
    return score;
}

double calibrate(const std::vector<Sample>& samples) {
    std::vector<Sample> ordered;
    for (const auto& sample : samples)
        if (sample.training) ordered.push_back(sample);
    std::sort(ordered.begin(), ordered.end(), [](const auto& a, const auto& b) {
        return a.criterion < b.criterion;
    });
    auto prefix = evaluate(samples, true, 0.);
    double best = -1., threshold = 0.;
    auto consider = [&](double at) {
        if (std::isfinite(at) && at > 0. && prefix.balanced() > best) {
            best = prefix.balanced();
            threshold = at;
        }
    };
    consider(ordered.front().criterion);
    for (std::size_t i = 0; i < ordered.size();) {
        const double value = ordered[i].criterion;
        do {
            if (ordered[i].defect) { ++prefix.tp; --prefix.fn; }
            else { ++prefix.fp; --prefix.tn; }
            ++i;
        } while (i < ordered.size() && ordered[i].criterion == value);
        if (i < ordered.size()) {
            const double next = ordered[i].criterion;
            const double middle = value + (next - value) / 2.;
            consider(middle > value ? middle : next);
        } else consider(std::nextafter(value, std::numeric_limits<double>::infinity()));
    }
    if (threshold <= 0.) throw std::runtime_error("Cannot choose a finite positive threshold");
    return threshold;
}

void writeScore(std::ostream& out, const Score& score) {
    out << "{\"tp\":" << score.tp << ",\"fp\":" << score.fp << ",\"tn\":" << score.tn
        << ",\"fn\":" << score.fn << ",\"balancedAccuracy\":" << score.balanced() << '}';
}
}

int main(int argc, char** argv) {
    if (argc != 5) {
        std::cerr << "Usage: casting-calibrate METAL.msh NIYAMA.gf INSPECTION.csv NEW_REPORT.json\n";
        return 64;
    }
    try {
        auto samples = readSamples(argv[3]);
        if (!std::filesystem::is_regular_file(argv[1]) || !std::filesystem::is_regular_file(argv[2]) ||
            std::filesystem::path(argv[4]).extension() != ".json")
            throw std::invalid_argument("Expected a mesh, Niyama field and .json report");
        mfem::Mesh mesh(argv[1]);
        if (mesh.Dimension() != 3 || mesh.SpaceDimension() != 3) throw std::invalid_argument("Expected 3D mesh");
        std::ifstream data(argv[2]);
        const mfem::GridFunction field(&mesh, data);
        if (!data || field.VectorDim() != 1) throw std::invalid_argument("Expected a scalar Niyama field");
        mfem::DenseMatrix points(3, static_cast<int>(samples.size()));
        for (int i = 0; i < points.Width(); ++i)
            for (int d = 0; d < 3; ++d) points(d,i) = samples[i].point[d];
        mfem::Array<int> elements;
        mfem::Array<mfem::IntegrationPoint> positions;
        if (mesh.FindPoints(points, elements, positions, false) != points.Width())
            throw std::invalid_argument("Inspection points must lie inside the simulation mesh in metres");
        for (int i = 0; i < points.Width(); ++i) {
            mfem::Array<int> dofs;
            field.FESpace()->GetElementDofs(elements[i], dofs);
            for (int dof : dofs)
                if (dof < 0 || !std::isfinite(field[dof]) || field[dof] < 0.)
                    throw std::invalid_argument("Inspection point lies in an unscreened element");
            samples[i].criterion = field.GetValue(elements[i], positions[i]);
            if (!std::isfinite(samples[i].criterion) || samples[i].criterion < 0.)
                throw std::runtime_error("Invalid interpolated Niyama value");
        }
        const double threshold = calibrate(samples);
        const auto train = evaluate(samples, true, threshold);
        const auto check = evaluate(samples, false, threshold);
        std::ostringstream report;
        report << std::setprecision(17) << "{\"criterion\":\"Niyama\",\"thresholdSqrtKsPerM\":" << threshold
               << ",\"train\":";
        writeScore(report, train);
        report << ",\"check\":";
        writeScore(report, check);
        report << "}\n";
        panai::StagedFile output(argv[4]);
        std::ofstream stream(output.path());
        stream.exceptions(std::ios::badbit | std::ios::failbit);
        stream << report.str();
        stream.close();
        output.publish();
        std::cout << report.str();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 65;
    }
}
