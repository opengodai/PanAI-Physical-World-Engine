#pragma once

#include <TopoDS_Shape.hxx>
#include <filesystem>

namespace panai::cad {
TopoDS_Shape readUsdBrep(const std::filesystem::path& source);
void writeUsdBrep(const TopoDS_Shape& shape, const std::filesystem::path& destination);
}
