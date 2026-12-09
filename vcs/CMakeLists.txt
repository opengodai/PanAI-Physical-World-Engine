find_package(Git 2.28 REQUIRED)
add_executable(panai-vcs main.cpp)
target_compile_definitions(panai-vcs PRIVATE PANAI_GIT_EXECUTABLE="${GIT_EXECUTABLE}")
if(BUILD_TESTING)
  find_package(Python3 COMPONENTS Interpreter REQUIRED)
  add_test(NAME panai-vcs-native-git COMMAND "${Python3_EXECUTABLE}" "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/vcs/check.py"
    "$<TARGET_FILE:panai-physical-world-engine>" "${GIT_EXECUTABLE}")
  set_tests_properties(panai-vcs-native-git PROPERTIES TIMEOUT 45)
endif()
