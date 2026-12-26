#pragma once

#include <Windows.h>
#include <bcrypt.h>
#include <nlohmann/json.hpp>
#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace mbvfs {
using Json = nlohmann::json;
constexpr DWORD maxBytes = 2 * 1024 * 1024;

inline Json error(const char* reason, DWORD code = 0)
{
    return {{"status", reason}, {"win32", code}};
}

inline Json digest(std::vector<unsigned char>& bytes)
{
    UCHAR hash[32]{};
    if (BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, bytes.data(),
                   static_cast<ULONG>(bytes.size()), hash, sizeof(hash)) < 0)
        return error("sha256_failed");
    constexpr char hex[] = "0123456789abcdef";
    std::string value;
    for (auto c : hash) {
        value += hex[c >> 4];
        value += hex[c & 15];
    }
    return {{"status", "ok"}, {"bytes", bytes.size()}, {"sha256", value}};
}

inline bool sameFile(const BY_HANDLE_FILE_INFORMATION& a, const BY_HANDLE_FILE_INFORMATION& b)
{
    return a.dwVolumeSerialNumber == b.dwVolumeSerialNumber &&
           a.nFileIndexHigh == b.nFileIndexHigh && a.nFileIndexLow == b.nFileIndexLow &&
           a.nFileSizeHigh == b.nFileSizeHigh && a.nFileSizeLow == b.nFileSizeLow &&
           CompareFileTime(&a.ftLastWriteTime, &b.ftLastWriteTime) == 0;
}

// Accept only a complete, bounded read on a single stable handle.
inline Json loose(const std::filesystem::path& path)
{
    const auto h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE |
                               FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE)
        return error("open_failed", GetLastError());
    const std::unique_ptr<void, decltype(&CloseHandle)> handle(h, CloseHandle);
    BY_HANDLE_FILE_INFORMATION a{}, b{};
    if (!GetFileInformationByHandle(h, &a))
        return error("stat_failed", GetLastError());
    if (a.nFileSizeHigh || a.nFileSizeLow > maxBytes || !a.nFileSizeLow)
        return error("size_rejected");
    std::vector<unsigned char> bytes(a.nFileSizeLow);
    DWORD count{};
    if (!ReadFile(h, bytes.data(), a.nFileSizeLow, &count, nullptr))
        return error("read_failed", GetLastError());
    if (count != a.nFileSizeLow)
        return error("short_read");
    if (!GetFileInformationByHandle(h, &b))
        return error("stat_failed", GetLastError());
    if (!sameFile(a, b))
        return error("changed");
    auto result = digest(bytes);
    result["identity"] = {a.dwVolumeSerialNumber, a.nFileIndexHigh, a.nFileIndexLow};
    return result;
}
} // namespace mbvfs
