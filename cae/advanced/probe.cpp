#include "model.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <set>
#include <sstream>

namespace {
using cae::Vec;
using cae::require;
namespace fs=std::filesystem;

struct FieldType { const char* unit; int components; bool cell=false; };
const std::map<std::string,FieldType> fields{
    {"displacement",{"m",3}},{"velocity",{"m/s",3}},{"acceleration",{"m/s2",3}},
    {"temperature",{"K",1}},{"damage",{"1",1}},{"miner-damage",{"1",1,true}},
    {"stress-xx",{"Pa",1,true}},{"stress-xy",{"Pa",1,true}},{"stress-xz",{"Pa",1,true}},
    {"stress-yy",{"Pa",1,true}},{"stress-yz",{"Pa",1,true}},{"stress-zz",{"Pa",1,true}}
};

struct Probe { std::string id; Vec position; };

std::vector<Probe> readProbes(const fs::path& file) {
    std::ifstream stream;
    if(file!="-") stream.open(file);
    std::istream& input=file=="-" ? std::cin : stream;
    require(input.good(),"Cannot open probe points");
    std::vector<Probe> result;
    std::set<std::string> ids;
    std::string line;
    while(std::getline(input,line)) {
        require(line.size()<=256,"Probe row exceeds 256 characters");
        std::istringstream row(line);
        Probe probe;
        if(!(row>>probe.id)) continue;
        require(probe.id.size()<=64 &&
                probe.id.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")==std::string::npos &&
                ids.insert(probe.id).second,"Expected a unique ASCII probe ID");
        std::string extra;
        require(bool(row>>probe.position[0]>>probe.position[1]>>probe.position[2]) && !(row>>extra),
                "Expected probe ID and three metre coordinates");
        for(double value:probe.position) require(std::isfinite(value),"Nonfinite probe coordinate");
        result.push_back(probe);
        require(result.size()<=4096,"Expected at most 4096 probes");
    }
    require(input.eof() && !result.empty(),"Expected at least one readable probe");
    return result;
}

struct Box {
    Vec low,high;
    bool contains(const Vec& point) const {
        for(int axis=0;axis<3;++axis) {
            const double slack=64*std::numeric_limits<double>::epsilon()*
                std::max({1.,std::abs(low[axis]),std::abs(high[axis])});
            if(point[axis]<low[axis]-slack || point[axis]>high[axis]+slack) return false;
        }
        return true;
    }
};

std::vector<Box> elementBoxes(const mfem::Mesh& mesh) {
    std::vector<Box> boxes;
    boxes.reserve(mesh.GetNE());
    mfem::Array<int> vertices;
    for(int element=0;element<mesh.GetNE();++element) {
        const auto geometry=mesh.GetElementBaseGeometry(element);
        require(geometry==mfem::Geometry::TETRAHEDRON || geometry==mfem::Geometry::CUBE,
                "Probe mesh needs tetrahedra or hexahedra");
        mesh.GetElementVertices(element,vertices);
        const double* first=mesh.GetVertex(vertices[0]);
        Box box{{first[0],first[1],first[2]},{first[0],first[1],first[2]}};
        for(int vertex:vertices) for(int axis=0;axis<3;++axis) {
            const double value=cae::finite(mesh.GetVertex(vertex)[axis],"mesh coordinate");
            box.low[axis]=std::min(box.low[axis],value);
            box.high[axis]=std::max(box.high[axis],value);
        }
        boxes.push_back(box);
    }
    return boxes;
}

struct Sample {
    int element=-1;
    mfem::IntegrationPoint reference;
    const char* state="outside";
};

Sample locate(mfem::Mesh& mesh,const std::vector<Box>& boxes,const Probe& probe,bool discontinuous) {
    Sample sample;
    mfem::Vector point(3);
    for(int axis=0;axis<3;++axis) point[axis]=probe.position[axis];
    bool unresolved=false;
    for(int element=0;element<mesh.GetNE();++element) {
        if(!boxes[element].contains(probe.position)) continue;
        mfem::InverseElementTransformation inverse(mesh.GetElementTransformation(element));
        mfem::IntegrationPoint reference;
        const int code=inverse.Transform(point,reference);
        unresolved=unresolved || code==mfem::InverseElementTransformation::Unknown;
        if(code!=mfem::InverseElementTransformation::Inside) continue;
        if(sample.element>=0) return {-1,{},"ambiguous"};
        sample={element,reference,"sampled"};
        if(!discontinuous) return sample;
    }
    if(unresolved) return {-1,{},"unresolved"};
    return sample;
}
}

void probeField(const fs::path& source,const std::string& field,const fs::path& points,const fs::path& output) {
    const auto type=fields.find(field);
    require(type!=fields.end(),"Unsupported field name");
    require(!fs::exists(output),"Result directory already exists");
    const auto probes=readProbes(points);
    std::ifstream meshInput(source/"model.mesh"),fieldInput(source/(field+".gf"));
    require(meshInput.good() && fieldInput.good(),"Missing result mesh or requested field");
    mfem::Mesh mesh(meshInput,1,1);
    require(mesh.Dimension()==3 && mesh.SpaceDimension()==3 && mesh.GetNE()>0 &&
            (!mesh.GetNodes() || mesh.GetNodes()->FESpace()->GetMaxElementOrder()==1),
            "Expected a first-order three-dimensional result mesh");
    require(static_cast<unsigned long long>(mesh.GetNE())*probes.size()<=100'000'000,
            "Probe and element count exceed the search budget");
    const auto boxes=elementBoxes(mesh);
    mfem::GridFunction values(&mesh,fieldInput);
    const auto& spec=type->second;
    const auto* space=values.FESpace();
    const int continuity=spec.cell ? mfem::FiniteElementCollection::DISCONTINUOUS :
                                    mfem::FiniteElementCollection::CONTINUOUS;
    require(space->GetVDim()==spec.components && space->GetMaxElementOrder()==(spec.cell ? 0 : 1) &&
            space->FEColl()->GetContType()==continuity,"Field space does not match the declared quantity");
    panai::StagedDirectory transaction(output);
    std::ofstream samples(transaction.file("samples.csv"));
    samples.exceptions(std::ios::failbit|std::ios::badbit);
    std::ofstream structured(transaction.file("field-samples.json"));
    structured.exceptions(std::ios::failbit|std::ios::badbit);
    structured<<std::setprecision(17)<<"{\"schema\":\"panai.field-samples.v1\",\"field\":\""<<field
              <<"\",\"unit\":\""<<spec.unit<<"\",\"components\":"<<spec.components<<",\"samples\":[";
    samples<<std::setprecision(17)<<"probeId,x_m,y_m,z_m,status,element";
    for(int component=0;component<spec.components;++component) samples<<",value"<<component;
    samples<<'\n';
    int count=0;
    bool first=true;
    for(const auto& probe:probes) {
        const auto sample=locate(mesh,boxes,probe,spec.cell);
        samples<<probe.id;
        for(double coordinate:probe.position) samples<<','<<coordinate;
        samples<<','<<sample.state<<',';
        if(!first) structured<<',';
        first=false;
        structured<<"\n{\"id\":\""<<probe.id<<"\",\"status\":\""<<sample.state<<"\",\"values\":";
        if(sample.element<0) {
            for(int component=0;component<spec.components;++component) samples<<',';
            structured<<"null";
        } else {
            samples<<sample.element;
            mfem::Vector result(spec.components);
            if(spec.components==1) result[0]=values.GetValue(sample.element,sample.reference);
            else values.GetVectorValue(sample.element,sample.reference,result);
            structured<<'[';
            for(int component=0;component<spec.components;++component) {
                const auto value=cae::finite(result[component],"field sample");
                samples<<','<<value;
                if(component) structured<<',';
                structured<<value;
            }
            structured<<']';
            ++count;
        }
        structured<<'}';
        samples<<'\n';
    }
    samples.close();
    structured<<"\n]}\n";
    structured.close();
    std::ostringstream summary;
    summary<<"{\"solver\":\"field-probe\",\"field\":\""<<field<<"\",\"unit\":\""<<spec.unit
           <<"\",\"components\":"<<spec.components<<",\"samples\":"<<count
           <<",\"requested\":"<<probes.size()<<"}\n";
    std::ofstream result(transaction.file("result.json"));
    result.exceptions(std::ios::failbit|std::ios::badbit);
    result<<summary.str(); result.close();
    transaction.publish();
    std::cout<<summary.str();
}
