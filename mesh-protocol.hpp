#pragma once
#include "panai-engine.hpp"
#include <string_view>
namespace panai::cli {
int meshBoolean(const Engine& engine, std::string_view operation);
}
