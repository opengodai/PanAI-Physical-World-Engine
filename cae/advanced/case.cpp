#include "model.hpp"
#include <cmath>
#include <fstream>
#include <iomanip>
#include <set>
#include <sstream>

namespace cae {
void require(bool condition, const std::string& message) {
    if (!condition) throw std::invalid_argument(message);
}
double finite(double x, const std::string& what) {
    require(std::isfinite(x), "Non-finite " + what);
    return x;
}
namespace {
struct Line {
    std::istringstream in;
    explicit Line(const std::string& s) : in(s) {}
    std::string word() {
        std::string s;
        require(bool(in >> std::quoted(s)) && !s.empty(), "Missing value");
        return s;
    }
    double number() {
        const auto s = word();
        size_t end{};
        const auto x = std::stod(s, &end);
        require(end == s.size(), "Expected a number");
        return finite(x, "parameter");
    }
    int integer(int upper = 100000000) {
        double x = number();
        require(x >= 1 && x <= upper && x == std::floor(x), "Expected a positive integer");
        return static_cast<int>(x);
    }
    double positive() { double x = number(); require(x > 0., "Expected a positive value"); return x; }
    Vec vector() { return {number(), number(), number()}; }
    int axis() {
        const auto s = word();
        const auto i = std::string("xyz").find(s);
        require(s.size() == 1 && i < 3, "Expected x, y or z");
        return int(i);
    }
    void finish() {
        in >> std::ws;
        require(in.eof() || in.peek() == '#', "Unexpected extra value");
    }
};
template<class T> void insert(std::map<int,T>& values, int id, T value) {
    require(values.emplace(id, value).second, "Duplicate attribute");
}
}
Case Case::read(const fs::path& file, const std::string& mode) {
    std::ifstream input(file);
    require(bool(input), "Cannot open case file");
    Case c;
    std::string text;
    std::vector<Step> knots;
    std::set<std::string> single;
    bool header = false;
    int lineNumber = 0;
    while (std::getline(input, text)) {
        ++lineNumber;
        Line l(text);
        l.in >> std::ws;
        if (l.in.eof() || l.in.peek() == '#') continue;
        try {
            const auto key = l.word();
            auto once = [&]{ require(single.insert(key).second, "Duplicate " + key); };
            auto only = [&](const std::string& valid){ require(mode == valid, key+" requires "+valid); };
            auto path = [&]{ return fs::absolute(file).parent_path() / l.word(); };
            if (!header) {
                require(key == "PANAI_CAE" && l.word() == "1" && l.word() == "SI", "Expected PANAI_CAE 1 SI");
                header = true;
            } else if (key == "mesh") { once(); c.mesh = path(); }
            else if (key == "metres-per-mesh-unit") { once(); c.meshScale=l.positive(); }
            else if (key == "threads") { once(); c.threads=l.integer(256); }
            else if (key == "material") {
                const int id = l.integer();
                Material m{l.positive(), l.number(), l.positive()};
                require(m.poisson > -1 && m.poisson < .5, "Poisson ratio outside (-1, 0.5)");
                insert(c.materials, id, m);
            } else if (key == "displacement") {
                c.supports.push_back({l.integer(), l.axis(), l.number()});
            } else if (key == "traction" || key == "body-force") {
                (key=="traction" ? c.tractions : c.body).push_back({l.integer(), l.vector()});
            } else if (key == "step") {
                Step s{l.number(), l.number()};
                require(s.time >= 0 && (knots.empty() || s.time > knots.back().time), "Step times must increase");
                knots.push_back(s);
            } else if (key == "substeps") { once(); c.subdivisions = l.integer(100000); }
            else if (key == "iterations") { once(); c.maxIterations = l.integer(10000); }
            else if (key == "tolerance") {
                once(); c.tolerance = l.positive();
                require(c.tolerance >= 1.e-13 && c.tolerance <= 1.e-3, "Tolerance outside supported range");
            } else if (key == "plane" || key == "pair") {
                only("contact");
                Contact p{};
                p.slave = l.integer();
                if (key == "plane") {
                    p.normal = l.vector(); p.offset = l.number();
                    require(std::abs(norm(p.normal)-1.) < 1.e-8, "Plane requires a unit normal");
                } else {
                    p.master = l.integer(); p.search = l.positive();
                    require(p.master != p.slave, "Master and slave must differ");
                }
                p.kn = l.positive(); p.kt = l.positive(); p.friction = l.number();
                require(p.friction >= 0, "Negative Coulomb coefficient");
                c.contacts.push_back(p);
            } else if (key == "bulk-law") {
                require(mode=="contact" || mode=="nonlinear","Bulk law requires contact or nonlinear"); once(); c.law=l.word();
                require(c.law=="elastic" || c.law=="neo-hookean" || c.law=="j2","Unknown bulk law");
            } else if (key == "plastic") {
                require(mode=="contact" || mode=="nonlinear","Plasticity requires contact or nonlinear");
                int id=l.integer(); Plasticity law{l.positive(),l.number()};
                require(law.hardening>=0,"Negative isotropic hardening");
                insert(c.plastic,id,law);
            } else if (key == "thermal") {
                only("multiphysics"); int id = l.integer();
                insert(c.thermal,id,Thermal{l.positive(),l.positive(),l.number()});
            } else if (key == "thermal-expansion") {
                only("thermal-load"); int id = l.integer();
                insert(c.expansion,id,l.number());
            } else if (key == "temperature" || key == "heat-source" || key == "heat-flux") {
                only("multiphysics"); int id = l.integer();
                auto& values = key == "temperature" ? c.temperatures : (key=="heat-source" ? c.heat : c.heatFlux);
                insert(values,id,key=="temperature" ? l.positive() : l.number());
            } else if (key == "reference-K") {
                require(mode=="multiphysics" || mode=="thermal-load","reference-K requires a thermal solver");
                once(); c.referenceK = l.positive();
            }
            else if (key == "toughness") {
                only("fracture"); int id = l.integer();
                insert(c.fracture,id,Toughness{l.positive(),l.positive()});
            } else if (key == "crack-boundary") { only("fracture"); c.seeds.push_back(l.integer()); }
            else if (key == "initial-damage") { only("fracture"); once(); c.initialDamage = path(); }
            else if (key == "residual-stiffness") {
                only("fracture"); once(); c.residualStiffness = l.positive();
                require(c.residualStiffness < 1, "Residual stiffness must be <1");
            } else if (key == "damping") {
                only("structural-dynamics"); once();
                c.massDamping=l.number(); c.stiffnessDamping=l.number();
                require(c.massDamping>=0 && c.stiffnessDamping>=0,"Negative Rayleigh damping");
            } else if (key == "integrator") {
                only("structural-dynamics"); once(); c.integrator = l.word();
                require(c.integrator=="newmark" || c.integrator=="central-difference" ||
                        c.integrator=="generalized-alpha","Unknown integrator");
            } else if (key == "spectral-radius") {
                only("structural-dynamics"); once(); c.spectralRadius=l.number();
                require(c.spectralRadius>=0 && c.spectralRadius<=1,"High-frequency spectral radius must be in [0,1]");
            } else if (key == "initial-state") { once(); c.initialState=path(); }
            else if (key == "nodal-load") { once(); c.nodalLoad=path(); }
            else if (key == "constant-nodal-load") { only("structural-dynamics"); once(); c.constantLoad=path(); }
            else if (key == "history") { only("fatigue"); once(); c.history=path(); }
            else if (key == "axis") { only("fatigue"); once(); c.stressAxis=l.axis(); }
            else if (key == "goodman") { only("fatigue"); once(); c.ultimate=l.positive(); }
            else if (key == "stress-life" || key == "strain-life") {
                only("fatigue");
                require(c.life.strength == 0, "Specify one life law");
                c.life.strength=l.positive(); c.life.exponent=l.number();
                require(c.life.exponent<0,"Basquin exponent must be negative");
                c.strainLife = key=="strain-life";
                if (c.strainLife) {
                    c.life.ductility=l.positive(); c.life.ductilityExponent=l.number(); c.life.young=l.positive();
                    require(c.life.ductilityExponent<0,"Coffin-Manson exponent must be negative");
                }
            } else throw std::invalid_argument("Unknown record " + key);
            l.finish();
        } catch (const std::exception& e) {
            throw std::invalid_argument("Case line "+std::to_string(lineNumber)+": "+e.what());
        }
    }
    require(input.eof() && header && fs::is_regular_file(c.mesh), "Missing case header or mesh");
    require(!c.materials.empty(), "Specify material for each volume attribute");
    require(!c.supports.empty() || (mode=="fatigue" && !c.history.empty()) || mode=="interface" || mode=="structural-dynamics",
            "At least one displacement boundary is required");
    if (mode=="contact") require(!c.contacts.empty(), "Contact needs a pair or a plane");
    if (mode=="thermal-load")
        require(c.initialState.empty() && single.count("reference-K") && c.expansion.size()==c.materials.size(),
                "Thermal load needs explicit reference-K and thermal-expansion per material");
    require(c.initialState.empty() || (mode!="interface" && c.initialDamage.empty() && fs::is_directory(c.initialState)),
            "Incompatible restart or initial damage state");
    require(!single.count("spectral-radius") || c.integrator=="generalized-alpha",
            "spectral-radius applies to generalized-alpha");
    if(!single.count("bulk-law") && (mode=="nonlinear" || !c.plastic.empty()))
        c.law=c.plastic.empty() ? "neo-hookean" : "j2";
    require((c.law=="j2")==!c.plastic.empty(),"J2 requires plastic material properties");
    for(const auto& [tag,p]:c.plastic) require(c.materials.count(tag),"Plastic law has no matching material");
    if (mode=="fatigue") {
        require(c.life.strength>0 && !(c.strainLife && c.ultimate>0), "Invalid fatigue life law or mean-stress correction");
        if (!c.history.empty()) require(c.tractions.empty() && c.body.empty() && c.nodalLoad.empty() && knots.empty(),
                                        "Measured history and mechanical load history are mutually exclusive");
    }
    if (knots.empty()) knots = {{0.,0.},{1.,1.}};
    require(knots.size()>=2 && knots.front().time==0 &&
            (knots.size()-1)*size_t(c.subdivisions)<=1000000, "Invalid time grid");
    c.steps.push_back(knots.front());
    for (size_t i=1; i<knots.size(); ++i) for (int j=1; j<=c.subdivisions; ++j) {
        const double f=double(j)/c.subdivisions;
        auto a=knots[i-1], b=knots[i];
        c.steps.push_back({a.time+f*(b.time-a.time), a.factor+f*(b.factor-a.factor)});
    }
    return c;
}
}
