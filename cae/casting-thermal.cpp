#include <mfem.hpp>
#include <panai/staged-directory.hpp>
#include <algorithm>
#include <charconv>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace {
double positive(const std::string& input) {
    std::size_t end;
    const double value = std::stod(input, &end);
    if (end != input.size() || !std::isfinite(value) || value <= 0.)
        throw std::invalid_argument("Expected a finite positive parameter");
    return value;
}

struct Alloy {
    double density, heat, conductivity, solidus, liquidus, latent;

    double fraction(double temperature) const {
        return std::clamp((temperature - solidus) / (liquidus - solidus), 0., 1.);
    }
    double enthalpy(double temperature) const {
        return density * (heat * (temperature - solidus) + latent * fraction(temperature));
    }
    double temperature(double energy) const {
        const double specific = energy / density;
        if (specific <= 0.) return solidus + specific / heat;
        if (energy >= enthalpy(liquidus)) return solidus + (specific - latent) / heat;
        return solidus + specific / (heat + latent / (liquidus - solidus));
    }
};

Alloy material(const char* path) {
    std::ifstream input(path);
    Alloy a{};
    for (auto* value : {&a.density, &a.heat, &a.conductivity, &a.solidus, &a.liquidus, &a.latent})
        if (!(input >> *value) || !std::isfinite(*value) || *value <= 0.)
            throw std::invalid_argument("Alloy requires six positive SI values in order: rho cp k Ts Tl latent");
    input >> std::ws;
    if (!input.eof() || a.liquidus <= a.solidus || !std::isfinite(a.enthalpy(a.liquidus)))
        throw std::invalid_argument("Invalid solidus, liquidus or extra material fields");
    return a;
}

void saveField(const mfem::GridFunction& field, mfem::Mesh& mesh, const std::filesystem::path& path) {
    std::ofstream output(path);
    output.exceptions(std::ios::failbit | std::ios::badbit);
    output << std::setprecision(17);
    field.Save(output);
    output.close();
    std::ifstream input(path);
    const mfem::GridFunction saved(&mesh, input);
    if (!input || saved.Size() != field.Size()) throw std::runtime_error("Cannot reopen thermal field");
    for (int i = 0; i < field.Size(); ++i)
        if (saved(i) != field(i)) throw std::runtime_error("Thermal field changed on reopen");
}
}

int main(int argc, char** argv) {
    if (argc != 10) {
        std::cerr << "Usage: casting-thermal METAL.msh NEW_DIR WALL_ATTRIBUTE INITIAL_K AMBIENT_K "
                     "HTC_W_M2K DURATION_S MAX_STEP_S MATERIAL.txt\n";
        return 64;
    }
    try {
        int wall = 0;
        const std::string_view attribute(argv[3]);
        const auto parsed = std::from_chars(attribute.data(), attribute.data()+attribute.size(), wall);
        if (parsed.ec != std::errc{} || parsed.ptr != attribute.data()+attribute.size() || wall < 1)
            throw std::invalid_argument("Expected a positive boundary attribute");
        const double initial = positive(argv[4]), ambient = positive(argv[5]), h = positive(argv[6]);
        const double duration = positive(argv[7]), requested = positive(argv[8]);
        const auto alloy = material(argv[9]);
        if (!std::filesystem::is_regular_file(argv[1])) throw std::invalid_argument("Expected a mesh file");
        mfem::Mesh mesh(argv[1]);
        if (mesh.Dimension() != 3 || mesh.SpaceDimension() != 3 || mesh.GetNE() == 0 ||
            mesh.bdr_attributes.Find(wall) < 0)
            throw std::invalid_argument("Need a 3D mesh and an existing wall group");
        mfem::H1_FECollection elements(1, 3);
        mfem::FiniteElementSpace space(&mesh, &elements);
        mfem::Array<int> wallMarker(mesh.bdr_attributes.Max());
        wallMarker = 0;
        wallMarker[wall-1] = 1;
        mfem::ConstantCoefficient conductivity(alloy.conductivity), htc(h);
        mfem::BilinearForm mass(&space), stiffness(&space), transfer(&space);
        mass.AddDomainIntegrator(new mfem::MassIntegrator);
        stiffness.AddDomainIntegrator(new mfem::DiffusionIntegrator(conductivity));
        transfer.AddBoundaryIntegrator(new mfem::BoundaryMassIntegrator(htc), wallMarker);
        for (auto* form : {&mass, &stiffness, &transfer}) { form->Assemble(); form->Finalize(); }
        const int n = space.GetVSize();
        mfem::Vector ones(n), lumped(n), wallWeights(n), energy(n), rate(n);
        ones = 1.;
        mass.Mult(ones, lumped);
        transfer.Mult(ones, wallWeights);
        double maxRate = 0.;
        const auto& matrix = stiffness.SpMat();
        for (int i = 0; i < n; ++i) {
            mfem::Array<int> columns;
            mfem::Vector row;
            matrix.GetRow(i, columns, row);
            double magnitude = wallWeights[i];
            for (int j = 0; j < row.Size(); ++j) magnitude += std::abs(row[j]);
            if (lumped[i] <= 0. || wallWeights[i] < 0. || !std::isfinite(magnitude))
                throw std::runtime_error("Invalid mass or transfer weights");
            maxRate = std::max(maxRate, magnitude / (lumped[i] * alloy.density * alloy.heat));
        }
        const double count = std::ceil(duration / std::min(requested, 0.5/maxRate));
        if (!std::isfinite(count) || count < 1 || count > 100000)
            throw std::runtime_error("Stable explicit integration requires more than 100000 steps");
        const int steps = static_cast<int>(count);
        const double dt = duration / steps, volume = lumped.Sum();
        mfem::GridFunction temperature(&space), liquid(&space), solidTime(&space);
        energy = alloy.enthalpy(initial);
        solidTime = initial <= alloy.solidus ? 0. : -1.;
        const double initialTotal = mfem::InnerProduct(lumped, energy);
        if (!std::isfinite(initialTotal)) throw std::invalid_argument("Initial alloy energy overflow");
        double loss = 0.;
        panai::StagedDirectory output(argv[2]);
        std::ofstream history(output.file("cooling.csv"));
        history.exceptions(std::ios::failbit | std::ios::badbit);
        history << std::setprecision(17) << "time_s,mean_K,liquid_fraction,energy_J,heat_lost_J\n";
        double solidFraction = 0.;
        for (int step = 0; step <= steps; ++step) {
            double solidVolume = 0.;
            for (int i = 0; i < n; ++i) {
                temperature[i] = alloy.temperature(energy[i]);
                if (!std::isfinite(temperature[i]) || temperature[i] <= 0.)
                    throw std::runtime_error("Invalid nodal temperature during evolution");
                liquid[i] = alloy.fraction(temperature[i]);
                if (solidTime[i] >= 0.) solidVolume += lumped[i];
            }
            solidFraction = solidVolume / volume;
            const double total = mfem::InnerProduct(lumped, energy);
            if (std::abs(total + loss - initialTotal) >
                1e-8 * std::max({1., std::abs(total), std::abs(loss), std::abs(initialTotal)}))
                throw std::runtime_error("Thermal energy does not balance");
            history << step*dt << ',' << mfem::InnerProduct(lumped,temperature)/volume << ','
                    << mfem::InnerProduct(lumped,liquid)/volume << ',' << total << ',' << loss << '\n';
            if (step == steps) break;
            stiffness.Mult(temperature, rate);
            for (int i = 0; i < n; ++i) {
                const double outflow = wallWeights[i]*(temperature[i]-ambient);
                const double next = energy[i] - dt*(rate[i]+outflow)/lumped[i];
                if (solidTime[i] < 0. && energy[i] > 0. && next <= 0.)
                    solidTime[i] = dt*(step + energy[i]/(energy[i]-next));
                energy[i] = next;
                loss += dt*outflow;
            }
        }
        history.close();
        saveField(temperature, mesh, output.file("temperature.gf"));
        saveField(liquid, mesh, output.file("liquid-fraction.gf"));
        saveField(solidTime, mesh, output.file("first-solidification-s.gf"));
        output.publish();
        std::cout << std::setprecision(17) << "{\"backend\":\"cpu\",\"steps\":" << steps << ",\"stepS\":" << dt
                  << ",\"metalVolumeM3\":" << volume << ",\"liquidFraction\":"
                  << mfem::InnerProduct(lumped,liquid)/volume << ",\"firstSolidifiedVolumeFraction\":"
                  << solidFraction << ",\"latestFirstSolidificationS\":" << solidTime.Max() << "}\n";
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; }
    return 65;
}
