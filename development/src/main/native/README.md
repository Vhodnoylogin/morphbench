# Native scene reader

The Windows x64 prototype links [nifly](https://github.com/ousnius/nifly)
(GPL-3.0) for NIF parsing and uses [nlohmann/json](https://github.com/nlohmann/json)
(MIT) to serialize diagnostics. The two upstream projects are build inputs,
not installed Python packages. Preserve their license notices and provide
the corresponding pinned source with any binary distribution.

From the repository root, using x64 MSVC and CMake:

```powershell
git clone https://github.com/ousnius/nifly.git target/native-deps/nifly
git -C target/native-deps/nifly checkout --detach c90c8e9c83715c538c41822271b49f9ae5eb0702
New-Item -ItemType Directory target/native-deps/nlohmann -Force
Invoke-WebRequest https://raw.githubusercontent.com/nlohmann/json/v3.12.0/single_include/nlohmann/json.hpp -OutFile target/native-deps/nlohmann/json.hpp
cmake -S development/src/main/native -B target/native-build -A x64 "-DMB_DEPS=$((Resolve-Path target/native-deps).Path)"
cmake --build target/native-build --config Release --target Morphbench --parallel 1
target/native-build/Release/Morphbench.exe scene example.nif --weights
python -B development/src/test/native/scene_parity.py target/native-build/Release/Morphbench.exe "<MO2 parent>"
```

The comparison requires the 0.14.0 Python test environment. It reads installed
HIMBO, CBBE, 3BA and XP32 files directly. It does not establish MO2 virtual
file selection. Matrices are row-major with translation in column four,
applied to column vectors. Sparse weights are ordered by vertex index.
The hidden flag describes the file hierarchy. Unknown ancestry returns null.
