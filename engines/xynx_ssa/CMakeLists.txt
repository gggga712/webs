cmake_minimum_required(VERSION 3.16)
project(xynx_ssa LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(xynx_ssa
    src/cfg.cpp
    src/dominators.cpp
    src/ssa.cpp
    src/expr.cpp
    src/structurer.cpp
)

target_include_directories(xynx_ssa PUBLIC include)

add_executable(xynx_ssa_demo src/demo_main.cpp)
target_link_libraries(xynx_ssa_demo PRIVATE xynx_ssa)
