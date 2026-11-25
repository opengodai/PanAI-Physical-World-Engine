#include "document.hpp"
#include "text.hpp"
#include <panai/staged-file.hpp>
#include <ifcparse/schemas/Ifc4.h>
#include <ifcparse/hierarchy_helper.h>
#include <cmath>
#include <fstream>
#include <stdexcept>

namespace panai::ifc {
std::string newColumn(const std::filesystem::path& destination, const std::string& name,
                      double widthMm, double depthMm, double heightMm) {
    validateText("Name", name);
    for (const double length : {widthMm, depthMm, heightMm})
        if (!std::isfinite(length) || length <= 0.) throw std::invalid_argument("Expected positive finite dimensions");
    hierarchy_helper<Ifc4> model;
    const auto history = model.addOwnerHistory();
    const auto project = model.addProject(history);
    const auto site = model.addSite(project, history);
    const auto building = model.addBuilding(site, history);
    auto storey = model.addBuildingStorey(building, history);
    storey.setName("Level 1");
    const auto units = model.get_unit("LENGTHUNIT");
    const double mmPerUnit = 1000. * units.second;
    if (!units.first || !std::isfinite(mmPerUnit) || mmPerUnit <= 0)
        throw std::runtime_error("Project is missing a valid length unit");

    auto profile = model.create<Ifc4::IfcRectangleProfileDef>();
    profile.setProfileType(Ifc4::IfcProfileTypeEnum::IfcProfileType_AREA);
    profile.setPosition(model.addPlacement2d());
    profile.setXDim(widthMm / mmPerUnit);
    profile.setYDim(depthMm / mmPerUnit);
    auto solid = model.create<Ifc4::IfcExtrudedAreaSolid>();
    solid.setPosition(model.addPlacement3d());
    solid.setSweptArea(profile);
    solid.setExtrudedDirection(model.addTriplet<Ifc4::IfcDirection>(0.,0.,1.));
    solid.setDepth(heightMm / mmPerUnit);
    auto body = model.addEmptyRepresentation("Body", "SweptSolid");
    body.setItems({solid});
    auto geometry = model.create<Ifc4::IfcProductDefinitionShape>();
    geometry.setRepresentations({body});

    const std::string guid = ifcopenshell::global_id();
    auto column = model.create<Ifc4::IfcColumn>();
    column.setGlobalId(guid);
    column.setOwnerHistory(history);
    column.setName(name);
    column.setObjectPlacement(model.addLocalPlacement());
    column.setRepresentation(geometry);
    model.addBuildingProduct(column, storey, history);

    StagedFile output(destination);
    std::ofstream stream(output.path(), std::ios::binary);
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream << static_cast<const ifcopenshell::file&>(model);
    stream.close();
    ifcopenshell::file reopened(output.path().string());
    if (!reopened.good()) throw std::runtime_error("Cannot reopen new IFC");
    auto saved = reopened.instance_by_guid(guid).as<Ifc4::IfcColumn>();
    auto profiles = reopened.instances_by_type<Ifc4::IfcRectangleProfileDef>();
    auto solids = reopened.instances_by_type<Ifc4::IfcExtrudedAreaSolid>();
    auto relations = reopened.instances_by_type<Ifc4::IfcRelContainedInSpatialStructure>();
    const double factor = reopened.get_unit("LENGTHUNIT").second * 1000.;
    auto near = [](double a, double b) { return std::abs(a-b) <= 1e-9 * std::max(1., std::abs(b)); };
    if (!saved || saved.Name() != name || profiles.size() != 1 || solids.size() != 1 ||
        !near(profiles[0].XDim() * factor, widthMm) || !near(profiles[0].YDim() * factor, depthMm) ||
        !near(solids[0].Depth() * factor, heightMm) || relations.size() != 1 ||
        relations[0].RelatingStructure().id() != storey.id() ||
        relations[0].RelatedElements().size() != 1 || relations[0].RelatedElements()[0].id() != saved.id())
        throw std::runtime_error("IFC column dimensions, identity or spatial containment failed readback");
    output.publish();
    return guid;
}
}
