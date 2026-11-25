#include <mfem.hpp>
#include <panai/staged-file.hpp>
#include <charconv>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace {
int integer(std::string_view text) {
    int result;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), result);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size())
        throw std::invalid_argument("Invalid integer");
    return result;
}

double number(const std::string& text) {
    std::size_t end = 0;
    const double result = std::stod(text, &end);
    if (end != text.size() || !std::isfinite(result)) throw std::invalid_argument("Invalid material or load");
    return result;
}
}

int main(int argc, char** argv) {
    if (argc != 10 && argc != 11) {
        std::cerr << "Usage: panai-elasticity MODEL.mesh FIXED_ATTR LOADED_ATTR E_MPA NU "
                     "TX_MPA TY_MPA TZ_MPA RESULT.gf [auto|cpu|cuda:N]\n";
        return 64;
    }
    try {
        if (!std::filesystem::is_regular_file(argv[1])) throw std::invalid_argument("Expected an MFEM volume mesh");
        const int fixed = integer(argv[2]), loaded = integer(argv[3]);
        const double young = number(argv[4]), poisson = number(argv[5]);
        if (fixed < 1 || loaded < 1 || fixed == loaded || young <= 0 || poisson <= -1 || poisson >= 0.5)
            throw std::invalid_argument("Invalid isotropic material or boundary attributes");
        mfem::Vector traction(3);
        for (int i = 0; i < 3; ++i) traction(i) = number(argv[6+i]);
        const std::string requested = argc == 11 ? argv[10] : "auto";
        int ordinal = -1;
        if (requested.rfind("cuda:", 0) == 0) {
            ordinal = integer(requested.substr(5));
            if (ordinal < 0 || ordinal >= mfem::Device::GetDeviceCount())
                throw std::invalid_argument("CUDA ordinal unavailable to MFEM");
        } else if (requested == "auto") {
#ifdef MFEM_USE_CUDA
            if (mfem::Device::GetDeviceCount() > 0) ordinal = 0;
#endif
        } else if (requested != "cpu") throw std::invalid_argument("Expected auto, cpu or cuda:N");
        mfem::Device device(ordinal < 0 ? "cpu" : "cuda", std::max(ordinal, 0));
        if ((ordinal >= 0) != mfem::Device::Allows(mfem::Backend::CUDA_MASK))
            throw std::runtime_error("MFEM runtime backend differs from the requested backend");

        mfem::Mesh mesh(argv[1]);
        if (mesh.Dimension() != 3 || mesh.SpaceDimension() != 3 || mesh.GetNE() == 0 ||
            mesh.bdr_attributes.Find(fixed) < 0 || mesh.bdr_attributes.Find(loaded) < 0)
            throw std::invalid_argument("Expected a 3D volume mesh with both boundary attributes");
        for (int i = 0; i < mesh.GetNE(); ++i)
            if (mesh.GetElementBaseGeometry(i) != mfem::Geometry::CUBE)
                throw std::invalid_argument("This partially assembled solver requires hexahedra");

        mfem::H1_FECollection elements(1, 3);
        mfem::FiniteElementSpace space(&mesh, &elements, 3, mfem::Ordering::byNODES);
        mfem::Array<int> fixedMarker(mesh.bdr_attributes.Max()), loadMarker(mesh.bdr_attributes.Max()), constrained;
        fixedMarker = 0; loadMarker = 0;
        fixedMarker[fixed-1] = 1; loadMarker[loaded-1] = 1;
        space.GetEssentialTrueDofs(fixedMarker, constrained);

        mfem::ConstantCoefficient lambda(young * poisson / ((1+poisson)*(1-2*poisson)));
        mfem::ConstantCoefficient mu(young / (2*(1+poisson)));
        mfem::BilinearForm stiffness(&space);
        stiffness.SetAssemblyLevel(mfem::AssemblyLevel::PARTIAL);
        stiffness.AddDomainIntegrator(new mfem::ElasticityIntegrator(lambda, mu));
        stiffness.Assemble();
        mfem::VectorConstantCoefficient applied(traction);
        mfem::LinearForm force(&space);
        force.AddBoundaryIntegrator(new mfem::VectorBoundaryLFIntegrator(applied), loadMarker);
        force.Assemble();
        mfem::GridFunction displacement(&space);
        displacement = 0.;

        mfem::OperatorPtr system;
        mfem::Vector x, b;
        stiffness.FormLinearSystem(constrained, displacement, force, system, x, b);
        mfem::OperatorJacobiSmoother diagonal(stiffness, constrained);
        mfem::CGSolver solver;
        solver.SetPrintLevel(0);
        solver.SetRelTol(1e-10);
        solver.SetAbsTol(1e-14);
        solver.SetMaxIter(2000);
        solver.SetPreconditioner(diagonal);
        solver.SetOperator(*system);
        solver.Mult(b, x);

        mfem::Vector residual(b.Size());
        system->Mult(x, residual);
        residual -= b;
        const double relative = residual.Norml2() / std::max(1e-14, static_cast<double>(b.Norml2()));
        if (!solver.GetConverged() || !std::isfinite(relative) || relative > 1e-8)
            throw std::runtime_error("Elasticity solve failed convergence or residual readback");
        const double energy = 0.5 * mfem::InnerProduct(b, x);
        if (!std::isfinite(energy) || energy < 0) throw std::runtime_error("Invalid strain energy");
        stiffness.RecoverFEMSolution(x, force, displacement);
        const auto* values = displacement.HostRead();
        const int nodes = space.GetNDofs();
        double maximum = 0;
        for (int i = 0; i < nodes; ++i) {
            const double length = std::hypot(values[space.DofToVDof(i,0)], values[space.DofToVDof(i,1)],
                                            values[space.DofToVDof(i,2)]);
            if (!std::isfinite(length)) throw std::runtime_error("Non-finite displacement");
            maximum = std::max(maximum, length);
        }

        panai::StagedFile file(argv[9]);
        std::ofstream stream(file.path());
        stream.exceptions(std::ios::badbit | std::ios::failbit);
        stream.precision(std::numeric_limits<mfem::real_t>::max_digits10);
        displacement.Save(stream);
        stream.close();
        std::ifstream stored(file.path());
        mfem::GridFunction restored(&mesh, stored);
        if (!stored || restored.Size() != displacement.Size()) throw std::runtime_error("Cannot reopen the field");
        const auto* readback = restored.HostRead();
        for (int i = 0; i < restored.Size(); ++i)
            if (readback[i] != values[i]) throw std::runtime_error("Displacement field changed during export");
        file.publish();
        std::cout << std::setprecision(17) << "{\"backend\":\"" << (ordinal >= 0 ? "cuda" : "cpu")
                  << "\",\"dofs\":" << space.GetTrueVSize() << ",\"relativeResidual\":" << relative
                  << ",\"strainEnergyNmm\":" << energy << ",\"maxDisplacementMm\":" << maximum;
        if (ordinal >= 0) std::cout << ",\"cudaDevice\":" << ordinal;
        std::cout << "}\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 65; }
}
