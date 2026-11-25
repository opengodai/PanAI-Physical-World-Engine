#include "document.hpp"
#include "text.hpp"
#include <panai/staged-file.hpp>
#include <ifcparse/file.h>
#include <fstream>
#include <map>
#include <stdexcept>

namespace panai::ifc {
namespace {
using Model = ifcopenshell::file;
using Key = std::pair<std::string, std::string>;

void checkOpen(const Model& model) {
    if (!model.good() || !model.schema()) throw std::runtime_error("Could not open the IFC model");
}

express::base root(Model& model, const std::string& id) {
    auto item = model.instance_by_guid(id);
    if (!item || !item.declaration().is("IfcRoot"))
        throw std::invalid_argument("Could not find an IfcRoot with that GlobalId");
    return item;
}

std::size_t index(const express::base& item, const std::string& attribute) {
    if (attribute != "Name" && attribute != "Description")
        throw std::invalid_argument("Expected Name or Description");
    const auto pos = item.declaration().as_entity()->attribute_index(attribute);
    if (pos < 0) throw std::invalid_argument("Attribute unavailable in this IFC schema");
    return static_cast<std::size_t>(pos);
}

std::optional<std::string> text(const express::base& item, const std::string& attribute) {
    const auto value = item.get_attribute_value(index(item, attribute));
    if (value.isNull()) return std::nullopt;
    return static_cast<std::string>(value);
}

std::size_t size(Model& model) {
    std::size_t count = 0;
    for (auto it = model.begin(); it != model.end(); ++it) ++count;
    return count;
}
}

std::optional<std::string> getText(const std::filesystem::path& source,
                                   const std::string& id, const std::string& attribute) {
    Model model(source.string());
    checkOpen(model);
    return text(root(model, id), attribute);
}

void editText(const std::filesystem::path& source, const std::filesystem::path& output,
              const std::vector<TextEdit>& edits) {
    if (edits.empty() || !std::filesystem::is_regular_file(source))
        throw std::invalid_argument("Expected an IFC source and at least one edit");
    Model model(source.string());
    checkOpen(model);
    std::map<Key, const TextEdit*> expected;
    for (const auto& edit : edits) {
        auto item = root(model, edit.globalId);
        const auto pos = index(item, edit.attribute);
        if (edit.value) {
            validateText(edit.attribute, *edit.value);
            item.set_attribute_value(pos, *edit.value);
        } else item.unset_attribute_value(pos);
        expected[{edit.globalId, edit.attribute}] = &edit;
    }

    StagedFile revision(output);
    std::ofstream stream(revision.path(), std::ios::binary);
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream << model;
    stream.close();
    Model reopened(revision.path().string());
    checkOpen(reopened);
    if (reopened.schema()->name() != model.schema()->name() || size(reopened) != size(model))
        throw std::runtime_error("IFC schema or entity count changed during write");
    for (const auto& [key, edit] : expected) {
        const auto before = root(model, key.first);
        const auto after = root(reopened, key.first);
        if (after.id() != before.id() || after.declaration().name() != before.declaration().name() ||
            text(after, key.second) != edit->value)
            throw std::runtime_error("IFC edit failed independent readback");
    }
    revision.publish();
}
}
