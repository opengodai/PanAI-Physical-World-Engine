#pragma once
#include <boost/locale/encoding_utf.hpp>
#include <stdexcept>
#include <string>

namespace panai::ifc {
inline void validateText(const std::string& field, const std::string& value) {
    if (value.find('\0') != std::string::npos) throw std::invalid_argument("NUL in IFC text");
    const auto characters = boost::locale::conv::utf_to_utf<char32_t>(value, boost::locale::conv::stop);
    if (field == "Name" && characters.size() > 255) throw std::invalid_argument("IfcLabel exceeds 255 characters");
}
}
