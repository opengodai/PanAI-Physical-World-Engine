find_package(CUDAToolkit REQUIRED)
add_library(panai-casting-cuda STATIC casting-cuda.cu)
set_target_properties(panai-casting-cuda PROPERTIES
  POSITION_INDEPENDENT_CODE ON
  CUDA_STANDARD 17
  CUDA_STANDARD_REQUIRED ON
  CUDA_RUNTIME_LIBRARY Static)
target_compile_options(panai-casting-cuda PRIVATE $<$<COMPILE_LANGUAGE:CUDA>:--fmad=false>)
target_include_directories(panai-casting-cuda PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(panai-casting-cuda PUBLIC CUDA::cudart_static)
if(PANAI_BUILD_CASTING_FILL)
  set(PANAI_OPENFOAM_ROOT "" CACHE PATH "OpenFOAM Foundation 13 source and linux64GccDPInt32Opt installation")
  set(foam_source "${PANAI_OPENFOAM_ROOT}/src/OpenFOAM")
  set(foam_library "${PANAI_OPENFOAM_ROOT}/platforms/linux64GccDPInt32Opt/lib/libOpenFOAM.so")
  if(NOT EXISTS "${foam_library}" OR NOT EXISTS "${foam_source}/lnInclude/lduMatrix.H")
    message(FATAL_ERROR "Casting CUDA filling needs an OpenFOAM Foundation 13 DP/Int32 installation with headers. Set PANAI_OPENFOAM_ROOT.")
  endif()
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  set(native_sources)
  set(adapters)
  foreach(solver IN ITEMS PCG)
    foreach(extension IN ITEMS H C)
      list(APPEND native_sources "${foam_source}/matrices/lduMatrix/solvers/${solver}/${solver}.${extension}")
      list(APPEND adapters "${CMAKE_CURRENT_BINARY_DIR}/panaiCuda${solver}.${extension}")
    endforeach()
  endforeach()
  add_custom_command(OUTPUT ${adapters}
    COMMAND "${Python3_EXECUTABLE}" "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/cuda/configure-foam-solvers.py"
            "${PANAI_OPENFOAM_ROOT}" "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS ${native_sources} "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/cuda/configure-foam-solvers.py"
    VERBATIM)
  add_library(panai-casting-foam MODULE foam-rows.cpp foam-smoother.cpp ${adapters})
  set_target_properties(panai-casting-foam PROPERTIES OUTPUT_NAME PanaiCastingFoam)
  target_compile_definitions(panai-casting-foam PRIVATE linux64 WM_ARCH_OPTION=64 WM_DP WM_LABEL_SIZE=32 NoRepository)
  target_include_directories(panai-casting-foam PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${foam_source}/lnInclude"
    "${PANAI_OPENFOAM_ROOT}/src/OSspecific/POSIX/lnInclude")
  target_link_libraries(panai-casting-foam PRIVATE panai-casting-cuda "${foam_library}")
  install(TARGETS panai-casting-foam LIBRARY DESTINATION lib/panai COMPONENT EngineRuntime)
  install(FILES "${PANAI_OPENFOAM_ROOT}/COPYING" DESTINATION share/panai/licenses/openfoam COMPONENT EngineRuntime)
endif()
