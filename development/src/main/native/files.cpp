#include "files.hpp"
#include <array>
#include <fstream>
#include <limits>
#include <stdexcept>
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>

namespace mb {
bool inside_mo2() {
    return GetModuleHandleW(L"usvfs_x64.dll") != nullptr;
}

Input read_input(const std::filesystem::path& path) {
    // Opening the logical Data path preserves USVFS priority. Do not canonicalize it.
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    const auto length = in.tellg();
    if (!in || length <= 0 || length > std::numeric_limits<ULONG>::max())
        throw std::runtime_error("Unreadable or oversized input");
    Input input;
    input.bytes.resize(static_cast<std::size_t>(length));
    if (!in.seekg(0).read(input.bytes.data(), length) || in.peek() != std::char_traits<char>::eof())
        throw std::runtime_error("Input changed length");
    std::array<UCHAR,32> digest{};
    if (BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, reinterpret_cast<PUCHAR>(input.bytes.data()),
                   static_cast<ULONG>(input.bytes.size()), digest.data(), 32) != 0)
        throw std::runtime_error("SHA-256 failed");
    constexpr char digits[] = "0123456789abcdef";
    for (auto byte : digest) {
        input.sha256 += digits[byte >> 4];
        input.sha256 += digits[byte & 15];
    }
    return input;
}

void write_new(const std::filesystem::path& path, std::string_view bytes) {
    if (bytes.size() > std::numeric_limits<DWORD>::max()) throw std::length_error("Output too large");
    auto handle = CreateFileW(path.c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW,
                              FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) throw std::runtime_error("Cannot create new output");
    DWORD written = 0;
    if (!WriteFile(handle, bytes.data(), static_cast<DWORD>(bytes.size()), &written, nullptr)
        || written != bytes.size() || !FlushFileBuffers(handle)) {
        FILE_DISPOSITION_INFO discard{TRUE};
        SetFileInformationByHandle(handle, FileDispositionInfo, &discard, sizeof discard);
        CloseHandle(handle);
        throw std::runtime_error("Output write failed");
    }
    if (!CloseHandle(handle)) throw std::runtime_error("Output close failed");
}
}
