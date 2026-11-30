#include "model.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>

namespace cae {
namespace {
Field castingTemperature(Domain& domain,const fs::path& source) {
    std::ifstream stored(source/"model.mesh");
    require(bool(stored),"The casting result does not contain its calculation mesh");
    std::ostringstream expected,actual;
    expected<<stored.rdbuf();
    actual.precision(17);
    domain.mesh.Print(actual);
    require(expected.str()==actual.str(),"Casting and structural meshes are not identical");
    const auto liquid=domain.restore(source/"liquid-fraction.gf","scalar");
    require(liquid.Min()>=-1e-10 && liquid.Max()<=1e-10,"Structural transfer requires fully solid metal");
    if(fs::exists(source/"metal-occupancy.gf")) {
        const auto occupancy=domain.restore(source/"metal-occupancy.gf","scalar");
        require(occupancy.Min()>=1.-1e-8 && occupancy.Max()<=1.+1e-8,
                "Structural transfer requires a fully occupied mesh");
    }
    auto temperature=domain.restore(source/"temperature.gf","scalar");
    require(temperature.Min()>0.,"Casting temperature must be positive kelvin");
    return temperature;
}

double rise(const Cell& cell,const Point& point,const Field& temperature,double reference) {
    double value=0.;
    for(size_t a=0;a<cell.nodes.size();++a)
        value+=point.shape[a]*(temperature[cell.nodes[a]]-reference);
    return value;
}
}

Report thermalLoad(Domain& d,const Case& c,const fs::path& casting,panai::StagedDirectory& out) {
    for(const auto& [id,material]:c.materials) require(c.expansion.count(id),"Missing expansion coefficient");
    const auto temperature=castingTemperature(d,casting);
    const auto factor=c.steps.back().factor;
    auto load=d.forces(c);
    load*=factor;
    for(const auto& cell:d.cells) {
        const double beta=3*c.materials.at(cell.attribute).bulk()*c.expansion.at(cell.attribute);
        for(const auto& q:cell.points) {
            const double thermal=q.weight*beta*rise(cell,q,temperature,c.referenceK);
            for(size_t a=0;a<cell.nodes.size();++a) for(int k=0;k<3;++k)
                load[3*cell.nodes[a]+k]+=thermal*q.grad[a][k];
        }
    }
    const auto matrix=stiffness(d,c);
    const auto fixed=d.prescribed(c,factor);
    int linear=0;
    const auto u=solveLinear(*matrix,load,fixed,c.tolerance,linear);
    auto reaction=zeros(d.dofs());
    matrix->Mult(u,reaction);
    const double scale=std::max({reaction.Norml2(),load.Norml2(),1e-30});
    reaction-=load;
    const double error=rowNorm(reaction,fixed)/scale;
    require(finite(error,"thermal-load equilibrium residual")<=10*c.tolerance,
            "Thermal-load equilibrium did not close");
    for(int i=0;i<reaction.Size();++i) if(!fixed.count(i)) reaction[i]=0.;

    const std::array<std::pair<int,int>,6> directions{{{0,0},{0,1},{0,2},{1,1},{1,2},{2,2}}};
    const std::array<const char*,6> labels{"xx","xy","xz","yy","yz","zz"};
    std::array<Field,6> stress;
    for(auto& component:stress) component=zeros(d.cells.size());
    auto vonMises=zeros(d.cells.size());
    double elasticEnergy=0.;
    for(size_t index=0;index<d.cells.size();++index) {
        const auto& cell=d.cells[index];
        const auto& material=c.materials.at(cell.attribute);
        const double alpha=c.expansion.at(cell.attribute);
        const double mu=material.shear(), lambda=material.bulk()-2*mu/3.;
        for(const auto& q:cell.points) {
            auto strain=symmetric(gradient(cell,q,u));
            const double expansion=alpha*rise(cell,q,temperature,c.referenceK);
            for(int k=0;k<3;++k) strain[k][k]-=expansion;
            const double volume=trace(strain);
            elasticEnergy+=q.weight*(mu*inner(strain,strain)+.5*lambda*volume*volume);
            for(size_t i=0;i<directions.size();++i) {
                const auto [a,b]=directions[i];
                stress[i][index]+=q.weight/cell.volume*(2*mu*strain[a][b]+(a==b ? lambda*volume : 0.));
            }
        }
        const double xx=stress[0][index], xy=stress[1][index], xz=stress[2][index],
                     yy=stress[3][index], yz=stress[4][index], zz=stress[5][index];
        const double a=xx-yy, b=yy-zz, diff=zz-xx;
        vonMises[index]=std::sqrt(.5*(a*a+b*b+diff*diff)+3*(xy*xy+xz*xz+yz*yz));
    }
    d.save(out.file("temperature.gf"),temperature,"scalar");
    d.save(out.file("displacement.gf"),u,"vector");
    d.save(out.file("reaction.gf"),reaction,"vector");
    for(size_t i=0;i<labels.size();++i)
        d.save(out.file(std::string("stress-")+labels[i]+".gf"),stress[i],"cell");
    d.save(out.file("von-mises.gf"),vonMises,"cell");
    return {{"minTemperatureK",temperature.Min()},{"maxTemperatureK",temperature.Max()},
            {"referenceTemperatureK",c.referenceK},{"maxAbsDisplacementM",u.Normlinf()},
            {"maximumCellVonMisesPa",vonMises.Max()},{"maxAbsReactionN",reaction.Normlinf()},
            {"elasticEnergyJ",elasticEnergy},{"relativeResidual",error},{"linearIterations",linear}};
}
}
