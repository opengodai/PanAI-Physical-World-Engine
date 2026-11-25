cmake_minimum_required(VERSION 3.24)
project(archgpt_open_geometry LANGUAGES CXX)
option(ARCHGPT_BUILD_OPEN3D "Build native Open3D decoder" ON)
option(ARCHGPT_BUILD_OPENUSD "Build native OpenUSD decoder" ON)
set(ARCHGPT_USD_BREP_SOURCE "" CACHE PATH "Pinned NVIDIA-Omniverse/usd-brep source checkout")
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(PANAI_IFCCONVERT_EXECUTABLE "" CACHE FILEPATH "Absolute path to upstream IfcConvert")
if(PANAI_IFCCONVERT_EXECUTABLE)
  if(NOT UNIX OR NOT IS_ABSOLUTE "${PANAI_IFCCONVERT_EXECUTABLE}"
     OR NOT EXISTS "${PANAI_IFCCONVERT_EXECUTABLE}")
    message(FATAL_ERROR "IFC preview requires UNIX and an absolute IfcConvert executable path")
  endif()
  add_executable(panai-ifc-preview ifc-preview.cpp)
  target_compile_definitions(panai-ifc-preview PRIVATE
    PANAI_IFCCONVERT_EXECUTABLE="${PANAI_IFCCONVERT_EXECUTABLE}")
  if(BUILD_TESTING)
    foreach(kernel opencascade cgal)
      add_test(NAME panai-ifc-preview-${kernel}
        COMMAND "${CMAKE_COMMAND}" "-DTOOL=$<TARGET_FILE:panai-ifc-preview>"
        "-DKERNEL=${kernel}"
        "-DFIXTURE=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/baseplate.ifc"
        -P "${CMAKE_CURRENT_SOURCE_DIR}/check-ifc-preview.cmake")
    endforeach()
  endif()
endif()
if(ARCHGPT_BUILD_OPEN3D)
  find_package(Open3D 0.20.0 EXACT CONFIG REQUIRED)
  add_executable(bim-open3d open3d.cpp)
  target_link_libraries(bim-open3d PRIVATE Open3D::Open3D)
  add_executable(panai-register register.cpp)
  target_compile_definitions(panai-register PRIVATE GLEW_NO_GLU)
  target_include_directories(panai-register PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../include")
  target_link_libraries(panai-register PRIVATE Open3D::Open3D)
  if(BUILD_TESTING)
    add_test(NAME panai-point-preview COMMAND bim-open3d
      "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/sample.pcd" point-preview.glb)
    add_test(NAME panai-point-register
      COMMAND "${CMAKE_COMMAND}"
      "-DTOOL=$<TARGET_FILE:panai-register>"
      "-DFIXTURES=${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
      -DDEVICE=cpu
      -P "${CMAKE_CURRENT_SOURCE_DIR}/check-register.cmake")
    option(PANAI_TEST_OPEN3D_CUDA "Run ICP and cloud fusion on CUDA device zero" OFF)
    find_package(Python3 COMPONENTS Interpreter REQUIRED)
    add_test(NAME panai-point-register-global COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/check-global-registration.py" "$<TARGET_FILE:panai-register>" cpu)
    set_tests_properties(panai-point-register-global PROPERTIES TIMEOUT 400)
    if(PANAI_TEST_OPEN3D_CUDA)
      add_test(NAME panai-point-register-cuda COMMAND "${CMAKE_COMMAND}"
        "-DTOOL=$<TARGET_FILE:panai-register>" "-DFIXTURES=${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
        -DDEVICE=cuda:0 -P "${CMAKE_CURRENT_SOURCE_DIR}/check-register.cmake")
      add_test(NAME panai-point-register-global-cuda COMMAND "${Python3_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/check-global-registration.py" "$<TARGET_FILE:panai-register>" cuda:0)
      set_tests_properties(panai-point-register-global-cuda PROPERTIES TIMEOUT 400)
    endif()
  endif()
endif()
if(ARCHGPT_BUILD_OPENUSD OR ARCHGPT_USD_BREP_SOURCE)
  find_package(pxr CONFIG REQUIRED)
endif()
if(ARCHGPT_BUILD_OPENUSD)
  add_executable(bim-openusd openusd.cpp)
  target_link_libraries(bim-openusd PRIVATE usd usdGeom sdf)
  if(UNIX)
    add_library(panai-usd-assembly STATIC usd-assembly.cpp)
    add_library(PanAI::UsdAssembly ALIAS panai-usd-assembly)
    panai_install_adapter(panai-usd-assembly UsdAssembly usd usd-assembly.hpp)
    target_link_libraries(panai-usd-assembly PRIVATE usd usdGeom sdf)
    add_executable(panai-usd-assemble usd-assemble-cli.cpp)
    target_link_libraries(panai-usd-assemble PRIVATE PanAI::UsdAssembly)
  endif()
  if(BUILD_TESTING)
    add_test(NAME panai-usd-preview COMMAND bim-openusd
      "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/sample.usda" usd-preview.glb)
    if(TARGET panai-usd-assemble)
      add_executable(panai-usd-assembly-check usd-assembly-check.cpp)
      target_link_libraries(panai-usd-assembly-check PRIVATE usd usdGeom sdf)
      add_test(NAME panai-usd-assembly COMMAND "${CMAKE_COMMAND}"
        "-DTOOL=$<TARGET_FILE:panai-usd-assemble>"
        "-DCHECK=$<TARGET_FILE:panai-usd-assembly-check>"
        "-DY_ASSET=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/asset-y.usda"
        "-DZ_ASSET=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/asset-z.usda"
        -P "${CMAKE_CURRENT_SOURCE_DIR}/check-usd-assembly.cmake")
    endif()
  endif()
endif()
if(ARCHGPT_USD_BREP_SOURCE)
  set(brep_components BREP_USD_DATA USD_BREP_UTILS OCCT_BREP_EXPORT OCCT_BREP_IMPORT BREP_STAGING)
  foreach(component IN LISTS brep_components)
    set(component_root "${ARCHGPT_USD_BREP_SOURCE}/source/${component}")
    file(GLOB component_sources CONFIGURE_DEPENDS "${component_root}/src/*.cpp")
    list(APPEND brep_sources ${component_sources})
    list(APPEND brep_includes "${component_root}/inc")
  endforeach()
  add_library(archgpt_usd_brep_tools STATIC ${brep_sources})
  target_include_directories(archgpt_usd_brep_tools PUBLIC "$<BUILD_INTERFACE:${brep_includes}>")
  target_link_libraries(archgpt_usd_brep_tools PUBLIC usd usdGeom sdf ${CMAKE_DL_LIBS})
  target_compile_definitions(archgpt_usd_brep_tools PRIVATE USDBREP_ENABLE_EXPORTS USD_BREP_ENABLE_EXPORTS)
  foreach(tool usd_to_occt occt_to_usd)
    add_executable(${tool} "${ARCHGPT_USD_BREP_SOURCE}/tools/${tool}/${tool}.cpp")
    target_link_libraries(${tool} PRIVATE archgpt_usd_brep_tools)
  endforeach()
endif()
