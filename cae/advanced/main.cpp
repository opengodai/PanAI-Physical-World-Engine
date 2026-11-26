#include "model.hpp"
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>

namespace {
cae::Report interfaceMesh(cae::Domain& d,panai::StagedDirectory& out) {
    std::vector<std::vector<double>> nodes,faces;
    for(int n=0;n<d.nodes();++n) {
        auto x=d.coordinates[n]; nodes.push_back({double(n),x[0],x[1],x[2]});
    }
    for(const auto& face:d.faces)
        faces.push_back({double(face.attribute),double(face.nodes[0]),double(face.nodes[1]),double(face.nodes[2]),
                         face.nodes.size()==4 ? double(face.nodes[3]) : -1.});
    cae::saveTable(out.file("nodes.csv"),"node,x_m,y_m,z_m",nodes);
    cae::saveTable(out.file("faces.csv"),"boundary,node0,node1,node2,node3",faces);
    return {{"faces",double(faces.size())}};
}
}
int main(int argc,char** argv) {
    const std::set<std::string> modes{"nonlinear","contact","structural-dynamics","fatigue","fracture","multiphysics","interface"};
    if(argc!=4 || !modes.count(argv[1])) {
        std::cerr<<"Usage: advanced-cae {nonlinear|contact|structural-dynamics|fatigue|fracture|multiphysics|interface} CASE NEW_DIR\n";
        return argc==2 && std::string(argv[1])=="--help" ? 0 : 64;
    }
    try {
        const std::string mode=argv[1];
        auto c=cae::Case::read(argv[2],mode);
        cae::require(!std::filesystem::exists(argv[3]),"Result directory already exists");
        mfem::Device cpu("cpu");
        cae::configureThreads(c.threads);
        cae::Domain d(c);
        if(mode!="structural-dynamics" && mode!="interface" && !(mode=="fatigue" && !c.history.empty()))
            d.checkStaticSupports(c);
        panai::StagedDirectory out(argv[3]);
        if(mode!="interface") cae::checkpointModel(d,c,mode,out);
        cae::Report report;
        if(mode=="nonlinear" || mode=="contact") report=cae::solid(mode,d,c,out);
        else if(mode=="structural-dynamics") report=cae::dynamics(d,c,out);
        else if(mode=="fatigue") report=cae::fatigue(d,c,out);
        else if(mode=="fracture") report=cae::fracture(d,c,out);
        else if(mode=="multiphysics") report=cae::thermoelastic(d,c,out);
        else report=interfaceMesh(d,out);
        report["elements"]=d.mesh.GetNE(); report["nodes"]=d.nodes();
        report["sparseProductThreads"]=cae::measuredThreads();
        {
            std::ofstream mesh(out.file("model.mesh"));
            mesh.exceptions(std::ios::failbit|std::ios::badbit);
            mesh<<std::setprecision(17); d.mesh.Print(mesh); mesh.close();
        }
        const auto json=cae::receipt(mode,report);
        std::ofstream result(out.file("result.json")); result.exceptions(std::ios::failbit|std::ios::badbit);
        result<<json<<'\n'; result.close();
        out.publish(); std::cout<<json<<'\n';
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<'\n'; return 65;
    }
}
