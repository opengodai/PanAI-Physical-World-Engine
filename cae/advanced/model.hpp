#pragma once

#include <mfem.hpp>
#include <panai/staged-directory.hpp>
#include <array>
#include <filesystem>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace cae {
using Vec = std::array<double, 3>;
using Tensor = std::array<Vec, 3>;
using Matrix = mfem::SparseMatrix;
using Field = mfem::Vector;
using Constraints = std::map<int, double>;
using Report = std::map<std::string, double>;
namespace fs = std::filesystem;
double dot(Vec a, Vec b);
Vec plus(Vec a, Vec b, double scale = 1.);
Vec times(Vec a, double scale);
Vec cross(Vec a, Vec b);
double norm(Vec a);
double finite(double x, const std::string& description);
void require(bool condition, const std::string& message);
Field zeros(int n);
void configureThreads(int requested);
int measuredThreads();

struct Material {
    double young, poisson, density;
    double shear() const { return young / (2*(1+poisson)); }
    double bulk() const { return young / (3*(1-2*poisson)); }
    double lambda() const { return bulk() - 2*shear()/3; }
};
struct Step { double time, factor; };
struct Support { int boundary, axis; double value; };
struct Load { int attribute; Vec value; };
struct Contact {
    int slave, master; // zero denotes a rigid plane
    Vec normal{};
    double offset{}, search{}, kn{}, kt{}, friction{};
};
struct Thermal { double conductivity, capacity, expansion; };
struct Toughness { double gc, length; };
struct Plasticity { double yield, hardening; };
struct LifeLaw { double strength{}, exponent{}, ductility{}, ductilityExponent{}, young{}; };
struct Case {
    fs::path mesh, history, initialDamage, initialState, nodalLoad, constantLoad;
    std::map<int, Material> materials;
    std::map<int, Thermal> thermal;
    std::map<int, double> expansion;
    std::map<int, Toughness> fracture;
    std::map<int, Plasticity> plastic;
    std::map<int, double> temperatures, heat, heatFlux;
    std::vector<Support> supports;
    std::vector<Load> tractions, body;
    std::vector<Contact> contacts;
    std::vector<Step> steps;
    std::vector<int> seeds;
    int subdivisions = 1, maxIterations = 120, stressAxis = 0, threads = 1;
    double meshScale = 1.;
    double tolerance = 1.e-8, referenceK = 293.15, residualStiffness = 1.e-7;
    double massDamping = 0., stiffnessDamping = 0., ultimate = 0.;
    double spectralRadius = .8;
    std::string integrator = "newmark", law = "elastic";
    LifeLaw life;
    bool strainLife = false;
    static Case read(const fs::path& file, const std::string& mode);
};

struct Point {
    double weight;
    std::vector<double> shape;
    std::vector<Vec> grad;
};
struct Cell {
    int attribute;
    std::vector<int> nodes;
    std::vector<Point> points;
    double volume = 0.;
};
struct Face {
    int attribute, owner;
    std::vector<int> nodes;
    std::vector<Point> points;
};
struct Domain {
    mfem::Mesh mesh;
    mfem::H1_FECollection h1{1,3};
    mfem::L2_FECollection l2{0,3};
    mfem::FiniteElementSpace scalar, vector, cellSpace;
    std::vector<Vec> coordinates;
    std::vector<Cell> cells;
    std::vector<Face> faces;
    std::map<int,std::vector<int>> boundaryNodes;
    explicit Domain(const Case& data);
    int nodes() const { return scalar.GetNDofs(); }
    int dofs() const { return 3*nodes(); }
    Constraints prescribed(const Case& data, double factor) const;
    void checkStaticSupports(const Case& data) const;
    Field forces(const Case& data) const;
    void save(const fs::path& path, const Field& values, const std::string& space);
    Field restore(const fs::path& path, const std::string& space);
};
Tensor gradient(const Cell& cell, const Point& pt, const Field& u);
Tensor symmetric(const Tensor& a);
double trace(const Tensor& a);
double inner(const Tensor& a, const Tensor& b);
double rowNorm(const Field& r, const Constraints& fixed);
std::unique_ptr<Matrix> stiffness(const Domain& mesh, const Case& data);
std::unique_ptr<Matrix> mass(const Domain& mesh, const Case& data);
Field solveLinear(const Matrix& a, const Field& b, const Constraints& fixed, double tol,
                  int& iterations, bool nonsymmetric = false);
void saveTable(const fs::path& path, const std::string& header,
               const std::vector<std::vector<double>>& rows);
std::string receipt(const std::string& mode, const Report& values);
void checkpointModel(const Domain&,const Case&,const std::string& mode,panai::StagedDirectory&);
Report solid(const std::string& mode, Domain&, const Case&, panai::StagedDirectory&);
Report dynamics(Domain&, const Case&, panai::StagedDirectory&);
Report fracture(Domain&, const Case&, panai::StagedDirectory&);
Report thermoelastic(Domain&, const Case&, panai::StagedDirectory&);
Report thermalLoad(Domain&, const Case&, const fs::path& casting, panai::StagedDirectory&);
Report fatigue(Domain&, const Case&, panai::StagedDirectory&);
}
