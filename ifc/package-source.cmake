# Package only the standalone building IFC source, its shared header and fixture.
cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to an absolute archive path")
endif()
if(EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Refusing to replace an existing archive")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  ifc/CMakeLists.txt ifc/PanAIIfcDocumentConfig.cmake.in
  ifc/column.cpp ifc/document.cpp ifc/document.hpp ifc/main.cpp ifc/text.hpp
  ifc/check.cmake ifc/package-source.cmake
  ifc/tests/sdk-consumer/CMakeLists.txt ifc/tests/sdk-consumer/main.cpp
  include/panai/staged-file.hpp formats/fixtures/baseplate.ifc)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}")
    message(FATAL_ERROR "Missing source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "IFC source SHA256: ${digest}")
