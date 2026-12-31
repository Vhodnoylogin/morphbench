add_library(mb_ppb STATIC tuning.cpp settings.cpp capsule_export.cpp)
target_compile_features(mb_ppb PUBLIC cxx_std_20)
target_include_directories(mb_ppb PUBLIC "${MB_DEPS}")
