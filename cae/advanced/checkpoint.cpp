#include "model.hpp"
#include <cmath>
#include <fstream>
#include <iomanip>
#include <sstream>

namespace cae {
void checkpointModel(const Domain& d,const Case& c,const std::string& mode,panai::StagedDirectory& out) {
    // Topology, units, integration method and material histories must agree
    // before any saved values can be associated with a quadrature point.
    std::ostringstream spec; spec<<std::setprecision(17)<<"PANAI_STATE 1 "<<mode<<' '<<c.law<<'\n';
    for(auto [id,m]:c.materials) spec<<"elastic "<<id<<' '<<m.young<<' '<<m.poisson<<' '<<m.density<<'\n';
    for(auto [id,m]:c.plastic) spec<<"j2 "<<id<<' '<<m.yield<<' '<<m.hardening<<'\n';
    for(auto [id,m]:c.fracture) spec<<"at2 "<<id<<' '<<m.gc<<' '<<m.length<<' '<<c.residualStiffness<<'\n';
    for(auto [id,m]:c.thermal) spec<<"thermal "<<id<<' '<<m.capacity<<' '<<m.conductivity<<' '<<m.expansion<<' '<<c.referenceK<<'\n';
    for(int tag:c.seeds) spec<<"seed "<<tag<<'\n';
    for(auto s:c.supports) spec<<"support "<<s.boundary<<' '<<s.axis<<' '<<s.value<<'\n';
    for(auto p:c.contacts) spec<<"interface "<<p.slave<<' '<<p.master<<' '<<p.normal[0]<<' '<<p.normal[1]<<' '
                               <<p.normal[2]<<' '<<p.offset<<' '<<p.search<<' '<<p.kn<<' '<<p.kt<<' '<<p.friction<<'\n';
    if(mode=="fatigue") spec<<"life "<<c.strainLife<<' '<<c.life.strength<<' '<<c.life.exponent<<' '<<c.life.young
                           <<' '<<c.life.ductility<<' '<<c.life.ductilityExponent<<' '<<c.stressAxis<<' '<<c.ultimate<<'\n';
    if(mode=="structural-dynamics") spec<<c.integrator<<' '<<c.spectralRadius<<' '<<c.massDamping<<' '<<c.stiffnessDamping<<'\n';
    if(!c.initialState.empty()) {
        std::ifstream oldMesh(c.initialState/"model.mesh"),metadata(c.initialState/"state-model.txt");
        require(oldMesh && metadata,"Restart lacks the original model or material state");
        std::ostringstream storedMesh,currentMesh,storedSpec;
        storedMesh<<oldMesh.rdbuf(); currentMesh.precision(17); d.mesh.Print(currentMesh);
        require(storedMesh.str()==currentMesh.str(),"Restart mesh identity differs");
        double factor;
        require(bool(metadata>>factor) && metadata.get()=='\n' && std::isfinite(factor),"Invalid restart load factor");
        storedSpec<<metadata.rdbuf(); require(spec.str()==storedSpec.str(),"Restart material, solver or boundary identity differs");
        if(mode!="structural-dynamics" && mode!="fatigue")
            require(std::abs(c.steps.front().factor-factor)<=1.e-13*(1+std::abs(factor)),"Start at the checkpoint load factor");
    }
    std::ofstream stream(out.file("state-model.txt"));
    stream.exceptions(std::ios::failbit|std::ios::badbit);
    stream<<std::setprecision(17)<<c.steps.back().factor<<'\n'<<spec.str(); stream.close();
}
}
