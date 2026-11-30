#include <mfem.hpp>
#include <panai/staged-directory.hpp>
#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <optional>
#ifdef PANAI_CASTING_HAS_CUDA
#include "casting-cuda.hpp"
#endif
#include "fill-state.hpp"
#include "porosity-curve.hpp"
#include <stdexcept>
#include <vector>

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
    struct Point { double kelvin, liquid, specificEnthalpy; };
    std::vector<Point> phaseCurve;

    double fraction(double temperature) const {
        if (!phaseCurve.empty()) {
            const auto next = std::upper_bound(phaseCurve.begin(), phaseCurve.end(), temperature,
                                               [](double value, const Point& p) { return value < p.kelvin; });
            if (next == phaseCurve.begin()) return 0.;
            if (next == phaseCurve.end()) return 1.;
            const auto& lower = *(next-1);
            return lower.liquid + (next->liquid-lower.liquid) *
                                  (temperature-lower.kelvin)/(next->kelvin-lower.kelvin);
        }
        return std::clamp((temperature - solidus) / (liquidus - solidus), 0., 1.);
    }
    double enthalpy(double temperature) const {
        return density * (heat * (temperature - solidus) + latent * fraction(temperature));
    }
    double temperature(double energy) const {
        const double specific = energy / density;
        if (specific <= 0.) return solidus + specific / heat;
        if (!phaseCurve.empty()) {
            const auto next = std::upper_bound(phaseCurve.begin(), phaseCurve.end(), specific,
                                               [](double value, const Point& p) { return value < p.specificEnthalpy; });
            if (next == phaseCurve.end()) return solidus + (specific-latent)/heat;
            const auto& lower = *(next-1);
            return lower.kelvin + (next->kelvin-lower.kelvin) *
                                  (specific-lower.specificEnthalpy)/(next->specificEnthalpy-lower.specificEnthalpy);
        }
        if (energy >= enthalpy(liquidus)) return solidus + (specific - latent) / heat;
        return solidus + specific / (heat + latent / (liquidus - solidus));
    }

    void loadPhaseCurve(const char* path) {
        std::ifstream file;
        const bool standardInput = std::string_view(path) == "-";
        if (!standardInput) file.open(path);
        std::istream& stream = standardInput ? std::cin : file;
        std::string header;
        if (!std::getline(stream, header) || header != "PANAI_LIQUID_MASS_CURVE 1")
            throw std::invalid_argument("Expected a PANAI_LIQUID_MASS_CURVE 1 file");
        double kelvin = 0., liquid = 0.;
        while (stream >> kelvin) {
            if (!(stream >> liquid) || !std::isfinite(kelvin) || !std::isfinite(liquid) ||
                kelvin <= 0. || liquid < 0. || liquid > 1. ||
                (!phaseCurve.empty() && (kelvin <= phaseCurve.back().kelvin || liquid < phaseCurve.back().liquid)))
                throw std::invalid_argument("Expected increasing kelvin and nondecreasing liquid mass fraction");
            phaseCurve.push_back({kelvin,liquid,0.});
            if (phaseCurve.size()>1024) throw std::invalid_argument("Phase curve exceeds 1024 points");
        }
        if (!stream.eof() || phaseCurve.size()<2 || phaseCurve.front().liquid!=0. || phaseCurve.back().liquid!=1.)
            throw std::invalid_argument("The phase curve must bracket fully solid and fully liquid states");
        const auto firstPartial = std::find_if(phaseCurve.begin(),phaseCurve.end(),[](const Point& p) { return p.liquid>0.; });
        solidus = (firstPartial-1)->kelvin;
        liquidus = std::find_if(firstPartial,phaseCurve.end(),[](const Point& p) { return p.liquid==1.; })->kelvin;
        double last = -std::numeric_limits<double>::infinity();
        for (auto& point : phaseCurve) {
            point.specificEnthalpy = heat*(point.kelvin-solidus) + latent*point.liquid;
            if (!std::isfinite(point.specificEnthalpy) || !(point.specificEnthalpy>last))
                throw std::invalid_argument("The phase curve does not define increasing finite enthalpy");
            last = point.specificEnthalpy;
        }
        if (!std::isfinite(density*phaseCurve.back().specificEnthalpy))
            throw std::invalid_argument("Volumetric enthalpy overflows on the liquid mass curve");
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

class Niyama {
public:
    Niyama(mfem::FiniteElementSpace& space, double evaluation, double threshold)
        : field(&space), risk(&space), evaluation_(evaluation), threshold_(threshold),
          previous_{mfem::GridFunction(&space), mfem::GridFunction(&space), mfem::GridFunction(&space)},
          next_{mfem::GridFunction(&space), mfem::GridFunction(&space), mfem::GridFunction(&space)} {
        field = -1.; risk = -1.;
    }
    void record(const mfem::GridFunction& before, const mfem::GridFunction& after, double dt) {
        std::vector<int> crossing;
        for (int i = 0; i < field.Size(); ++i)
            if (field[i] < 0 && before[i] > evaluation_ && after[i] <= evaluation_) crossing.push_back(i);
        if (crossing.empty()) return;
        for (int axis = 0; axis < 3; ++axis) {
            before.GetDerivative(1, axis, previous_[axis]);
            after.GetDerivative(1, axis, next_[axis]);
        }
        for (const int i : crossing) {
            const double drop = before[i] - after[i], portion = (before[i] - evaluation_) / drop;
            double magnitude = 0.;
            for (int axis = 0; axis < 3; ++axis) {
                const double gradient = previous_[axis][i] + portion * (next_[axis][i] - previous_[axis][i]);
                magnitude = std::hypot(magnitude, gradient);
            }
            const double value = magnitude / std::sqrt(drop / dt);
            if (!std::isfinite(value)) throw std::runtime_error("Non-finite Niyama indicator");
            field[i] = value;
            risk[i] = value < threshold_ ? 1. : 0.;
        }
    }
    mfem::GridFunction field, risk;
private:
    double evaluation_, threshold_;
    std::array<mfem::GridFunction, 3> previous_, next_;
};
}

int main(int argc, char** argv) {
    if (argc < 10) {
        std::cerr << "Usage: casting-thermal METAL.msh NEW_DIR WALL_ATTRIBUTE INITIAL_K AMBIENT_K "
                     "HTC_W_M2K DURATION_S MAX_STEP_S MATERIAL.txt "
                     "[--core-wall AMBIENT_K HTC_W_M2K] [--niyama EVALUATION_K THRESHOLD] "
                     "[--fill-state FILE] [--porosity-curve CSV] [--liquid-mass-curve FILE] [--cuda-devices 0,1]\n";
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
        auto alloy = material(argv[9]);
        std::optional<std::pair<double,double>> core, criterion;
        std::optional<std::string> fillPath;
#ifdef PANAI_CASTING_HAS_CUDA
        std::vector<int> cudaDevices;
#endif
        std::optional<panai::casting::PorosityCurve> curve;
        for (int i = 10; i < argc;) {
            const std::string_view flag(argv[i]);
            if (flag == "--cuda-devices") {
#ifdef PANAI_CASTING_HAS_CUDA
                if (i+1 >= argc || !cudaDevices.empty()) throw std::invalid_argument("Expected one CUDA device list");
                cudaDevices = panai::casting::CudaRows::parseDevices(argv[i+1]);
                i += 2;
                continue;
#else
                throw std::invalid_argument("This build does not include CUDA casting");
#endif
            }
            if (flag == "--porosity-curve" && !curve && i+1 < argc) {
                curve.emplace(argv[i+1]);
                i += 2;
                continue;
            }
            if (flag == "--fill-state" && !fillPath && i+1 < argc) {
                fillPath = argv[i+1];
                i += 2;
                continue;
            }
            if (flag == "--liquid-mass-curve" && alloy.phaseCurve.empty() && i+1 < argc) {
                alloy.loadPhaseCurve(argv[i+1]);
                i += 2;
                continue;
            }
            if (i + 2 >= argc) throw std::invalid_argument("Each thermal option requires two values");
            if (flag == "--core-wall" && !core) core.emplace(positive(argv[i+1]), positive(argv[i+2]));
            else if (flag == "--niyama" && !criterion) criterion.emplace(positive(argv[i+1]), positive(argv[i+2]));
            else throw std::invalid_argument("Unknown or duplicate thermal option");
            i += 3;
        }
#ifdef PANAI_CASTING_HAS_CUDA
        if (!alloy.phaseCurve.empty() && !cudaDevices.empty())
            throw std::invalid_argument("The liquid mass curve currently requires CPU integration");
#endif
        if (criterion && !(alloy.solidus < criterion->first && criterion->first < alloy.liquidus))
            throw std::invalid_argument("Niyama evaluation temperature must be inside the solidification interval");
        if (curve && !criterion) throw std::invalid_argument("Porosity estimation requires a Niyama evaluation temperature");
        if (!std::filesystem::is_regular_file(argv[1])) throw std::invalid_argument("Expected a mesh file");
        mfem::Mesh mesh(argv[1]);
        if (mesh.Dimension() != 3 || mesh.SpaceDimension() != 3 || mesh.GetNE() == 0 ||
            mesh.bdr_attributes.Find(wall) < 0)
            throw std::invalid_argument("Need a 3D mesh and an existing wall group");
        const bool coreGroup = wall != 5 && mesh.bdr_attributes.Find(5) >= 0;
        if (core.has_value() != coreGroup)
            throw std::invalid_argument("Core-wall group 5 requires a separate heat-transfer condition");
        mfem::H1_FECollection elements(1, 3);
        mfem::FiniteElementSpace space(&mesh, &elements);
        mfem::Array<int> wallMarker(mesh.bdr_attributes.Max()), coreMarker(wallMarker.Size());
        wallMarker = 0;
        coreMarker = 0;
        wallMarker[wall-1] = 1;
        std::vector<panai::casting::CellState> cells;
        if (fillPath) cells = panai::casting::readFill(*fillPath, mesh, initial, alloy.fraction(initial));
        using panai::casting::OccupiedCoefficient;
        OccupiedCoefficient occupancy(cells, 1.), conductivity(cells, alloy.conductivity),
                            htc(cells, h, &mesh), coreHtc(cells, core ? core->second : 0., &mesh);
        mfem::BilinearForm mass(&space), stiffness(&space), transfer(&space), coreTransfer(&space);
        mass.AddDomainIntegrator(new mfem::MassIntegrator(occupancy));
        stiffness.AddDomainIntegrator(new mfem::DiffusionIntegrator(conductivity));
        transfer.AddBoundaryIntegrator(new mfem::BoundaryMassIntegrator(htc), wallMarker);
        if (core) {
            coreMarker[4] = 1;
            coreTransfer.AddBoundaryIntegrator(new mfem::BoundaryMassIntegrator(coreHtc), coreMarker);
            coreTransfer.Assemble();
            coreTransfer.Finalize();
        }
        for (auto* form : {&mass, &stiffness, &transfer}) { form->Assemble(); form->Finalize(); }
        const int n = space.GetVSize();
        mfem::Vector ones(n), lumped(n), wallWeights(n), coreWeights(n), energy(n), rate(n);
        ones = 1.;
        mass.Mult(ones, lumped);
        transfer.Mult(ones, wallWeights);
        coreWeights = 0.;
        if (core) coreTransfer.Mult(ones, coreWeights);
        const double coreAmbient = core ? core->first : ambient;
        double maxRate = 0.;
        const auto& matrix = stiffness.SpMat();
        for (int i = 0; i < n; ++i) {
            mfem::Array<int> columns;
            mfem::Vector row;
            matrix.GetRow(i, columns, row);
            double magnitude = wallWeights[i] + coreWeights[i];
            for (int j = 0; j < row.Size(); ++j) magnitude += std::abs(row[j]);
            if (lumped[i] < 0. || wallWeights[i] < 0. || coreWeights[i] < 0. || !std::isfinite(magnitude))
                throw std::runtime_error("Invalid mass or transfer weights");
            if (lumped[i] == 0.) continue;
            maxRate = std::max(maxRate, magnitude / (lumped[i] * alloy.density * alloy.heat));
        }
        const double count = std::ceil(duration / std::min(requested, 0.5/maxRate));
        if (!std::isfinite(count) || count < 1 || count > 100000)
            throw std::runtime_error("Stable explicit integration requires more than 100000 steps");
        const int steps = static_cast<int>(count);
        const double dt = duration / steps, volume = lumped.Sum();
        if (!(volume > 0.)) throw std::invalid_argument("Fill state has no metal");
        mfem::GridFunction temperature(&space), liquid(&space), solidTime(&space), nextTemperature(&space);
        std::optional<Niyama> screening;
        if (criterion) screening.emplace(space, criterion->first, criterion->second);
        temperature = initial;
        liquid = alloy.fraction(initial);
        mfem::GridFunction nodalOccupancy(&space);
        nodalOccupancy = 1.;
        double meshVolume = volume;
        if (fillPath) {
            mfem::Vector support(n);
            support = 0.; temperature = 0.; liquid = 0.;
            mfem::Array<int> dofs;
            for (int e = 0; e < mesh.GetNE(); ++e) {
                space.GetElementDofs(e, dofs);
                const auto& cell = cells[e];
                const double share = mesh.GetElementVolume(e)/4.;
                for (int d : dofs) {
                    support[d] += share;
                    temperature[d] += share * cell.metal * cell.kelvin;
                    liquid[d] += share * (cell.metal - cell.solid);
                }
            }
            meshVolume = support.Sum();
            for (int i = 0; i < n; ++i) {
                nodalOccupancy[i] = lumped[i] / support[i];
                temperature[i] = lumped[i] > 0 ? temperature[i]/lumped[i] : ambient;
                liquid[i] = lumped[i] > 0 ? std::clamp(liquid[i]/lumped[i], 0., 1.) : 0.;
            }
        }
        const double incomingSolid = volume - mfem::InnerProduct(lumped, liquid);
        for (int i = 0; i < n; ++i) {
            energy[i] = alloy.density * (alloy.heat*(temperature[i]-alloy.solidus) + alloy.latent*liquid[i]);
            solidTime[i] = lumped[i] > 0. && liquid[i] <= 1e-12 ? 0. : -1.;
        }
        const double initialTotal = mfem::InnerProduct(lumped, energy);
        if (!std::isfinite(initialTotal)) throw std::invalid_argument("Initial alloy energy overflow");
        double loss = 0., coreLoss = 0.;
#ifdef PANAI_CASTING_HAS_CUDA
        std::unique_ptr<panai::casting::CudaRows> cuda;
        if (!cudaDevices.empty()) {
            cuda = std::make_unique<panai::casting::CudaRows>(cudaDevices, n, matrix.GetI(), matrix.GetJ());
            cuda->coefficients(matrix.GetData());
            const panai::casting::ThermalLaw law{alloy.density, alloy.heat, alloy.solidus, alloy.liquidus,
                                                 alloy.latent, ambient, coreAmbient, dt};
            cuda->prepareThermal(law, lumped.GetData(), wallWeights.GetData(), coreWeights.GetData(),
                                 energy.GetData(), solidTime.GetData());
        }
#endif
        panai::StagedDirectory output(argv[2]);
        if (!alloy.phaseCurve.empty()) {
            std::ofstream used(output.file("liquid-mass-curve.txt"));
            used.exceptions(std::ios::failbit | std::ios::badbit);
            used << "PANAI_LIQUID_MASS_CURVE 1\n" << std::setprecision(17);
            for (const auto& point : alloy.phaseCurve) used << point.kelvin << ' ' << point.liquid << '\n';
            used.close();
        }
        if (fillPath) {
            saveField(nodalOccupancy, mesh, output.file("metal-occupancy.gf"));
            saveField(temperature, mesh, output.file("initial-temperature.gf"));
            saveField(liquid, mesh, output.file("initial-liquid-fraction.gf"));
        }
        std::ofstream history(output.file("cooling.csv"));
        history.exceptions(std::ios::failbit | std::ios::badbit);
        history << std::setprecision(17) << "time_s,mean_K,liquid_fraction,energy_J,heat_lost_J,core_heat_lost_J\n";
        double solidFraction = 0.;
        for (int step = 0; step <= steps; ++step) {
            double solidVolume = 0.;
            for (int i = 0; i < n; ++i) {
                if (step && lumped[i] > 0.) {
                    temperature[i] = alloy.temperature(energy[i]);
                    liquid[i] = alloy.fraction(temperature[i]);
                }
                if (!std::isfinite(temperature[i]) || temperature[i] <= 0.)
                    throw std::runtime_error("Invalid nodal temperature during evolution");
                if (solidTime[i] >= 0.) solidVolume += lumped[i];
            }
            solidFraction = solidVolume / volume;
            const double total = mfem::InnerProduct(lumped, energy);
            if (std::abs(total + loss - initialTotal) >
                1e-8 * std::max({1., std::abs(total), std::abs(loss), std::abs(initialTotal)}))
                throw std::runtime_error("Thermal energy does not balance");
            history << step*dt << ',' << mfem::InnerProduct(lumped,temperature)/volume << ','
                    << mfem::InnerProduct(lumped,liquid)/volume << ',' << total << ',' << loss << ',' << coreLoss << '\n';
            if (step == steps) break;
#ifdef PANAI_CASTING_HAS_CUDA
            if (cuda) {
                cuda->thermalStep(temperature.GetData(), step, energy.GetData(), solidTime.GetData(),
                                  screening ? nextTemperature.GetData() : nullptr, loss, coreLoss);
            } else
#endif
            {
                stiffness.Mult(temperature, rate);
                for (int i = 0; i < n; ++i) {
                    if (lumped[i] == 0.) {
                        if (screening) nextTemperature[i] = temperature[i];
                        continue;
                    }
                    const double coreOutflow = coreWeights[i]*(temperature[i]-coreAmbient);
                    const double outflow = wallWeights[i]*(temperature[i]-ambient) + coreOutflow;
                    const double next = energy[i] - dt*(rate[i]+outflow)/lumped[i];
                    if (solidTime[i] < 0. && energy[i] > 0. && next <= 0.)
                        solidTime[i] = dt*(step + energy[i]/(energy[i]-next));
                    energy[i] = next;
                    if (screening) nextTemperature[i] = alloy.temperature(next);
                    loss += dt*outflow;
                    coreLoss += dt*coreOutflow;
                }
            }
            if (screening) screening->record(temperature, nextTemperature, dt);
        }
        history.close();
        saveField(temperature, mesh, output.file("temperature.gf"));
        {
            std::ofstream modelMesh(output.file("model.mesh"));
            modelMesh.exceptions(std::ios::failbit | std::ios::badbit);
            modelMesh << std::setprecision(17);
            mesh.Print(modelMesh);
            modelMesh.close();
        }
        saveField(liquid, mesh, output.file("liquid-fraction.gf"));
        saveField(solidTime, mesh, output.file("first-solidification-s.gf"));
        if (screening) {
            saveField(screening->field, mesh, output.file("niyama.gf"));
            saveField(screening->risk, mesh, output.file("shrinkage-screen.gf"));
        }
        double predictedPores = 0., coveredMetal = 0.;
        if (curve) {
            mfem::GridFunction porosity(&space);
            porosity = -1.;
            for (int i = 0; i < n; ++i) {
                if (lumped[i] == 0. || screening->field[i] < 0.) continue;
                porosity[i] = (*curve)(screening->field[i]);
                if (porosity[i] < 0.) continue;
                coveredMetal += lumped[i];
                predictedPores += lumped[i]*porosity[i];
            }
            saveField(porosity, mesh, output.file("predicted-porosity.gf"));
        }
        output.publish();
        const char* backend = "cpu";
#ifdef PANAI_CASTING_HAS_CUDA
        if (cuda) backend = "cuda";
#endif
        std::cout << std::setprecision(17) << "{\"backend\":\"" << backend << "\"";
        if (!alloy.phaseCurve.empty())
            std::cout << ",\"liquidMassCurvePoints\":" << alloy.phaseCurve.size()
                      << ",\"curveSolidK\":" << alloy.solidus << ",\"curveLiquidK\":" << alloy.liquidus;
#ifdef PANAI_CASTING_HAS_CUDA
        if (cuda) {
            std::cout << ",\"degreesOfFreedom\":" << n << ",\"gpuPartitions\":" << cuda->evidence();
        }
#endif
        std::cout << ",\"steps\":" << steps << ",\"stepS\":" << dt
                  << ",\"meshVolumeM3\":" << meshVolume << ",\"metalVolumeM3\":" << volume
                  << ",\"unfilledVolumeM3\":" << std::max(0.,meshVolume-volume)
                  << ",\"initialEnthalpyJ\":" << initialTotal << ",\"initialSolidVolumeM3\":" << incomingSolid
                  << ",\"liquidFraction\":"
                  << mfem::InnerProduct(lumped,liquid)/volume << ",\"firstSolidifiedVolumeFraction\":"
                  << solidFraction << ",\"latestFirstSolidificationS\":" << solidTime.Max()
                  << ",\"coreHeatLostJ\":" << coreLoss;
        if (screening) {
            double screened = 0., risk = 0.;
            for (int i = 0; i < n; ++i) {
                if (screening->risk[i] < 0.) continue;
                screened += lumped[i];
                if (screening->risk[i] > 0.) risk += lumped[i];
            }
            std::cout << ",\"niyamaScreenedVolumeFraction\":" << screened / volume
                      << ",\"niyamaFlaggedVolumeFraction\":" << risk / volume;
        }
        if (curve) {
            std::cout << ",\"calibratedRegionM3\":" << coveredMetal << ",\"calibrationCoverageFraction\":"
                      << coveredMetal/volume << ",\"predictedPoreVolumeInRegionM3\":";
            if (coveredMetal > 0.) std::cout << predictedPores;
            else std::cout << "null";
        }
        std::cout << "}\n";
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; }
    return 65;
}
