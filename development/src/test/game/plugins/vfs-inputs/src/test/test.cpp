#include "../main/Files.h"
#include <fstream>
#include <stdexcept>

void require(bool value)
{
    if (!value) throw std::runtime_error("VFS snapshot invariant failed");
}

int main()
{
    const auto p = std::filesystem::current_path() / "fixture.bin";
    require(!std::filesystem::exists(p));
    require(mbvfs::loose(p)["status"] == "open_failed");
    std::ofstream(p, std::ios::binary).close();
    require(mbvfs::loose(p)["status"] == "size_rejected");
    std::ofstream(p, std::ios::binary) << "abc";
    const auto first = mbvfs::loose(p);
    require(first["status"] == "ok" && first["bytes"] == 3);
    require(first["sha256"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    std::ofstream(p, std::ios::binary) << "abd";
    require(first["sha256"] != mbvfs::loose(p)["sha256"]);
    std::filesystem::resize_file(p, mbvfs::maxBytes + 1);
    require(mbvfs::loose(p)["status"] == "size_rejected");
    std::filesystem::remove(p);
    BY_HANDLE_FILE_INFORMATION a{}, b{};
    require(mbvfs::sameFile(a, b));
    b.nFileIndexLow = 1;
    require(!mbvfs::sameFile(a, b));
    b = a;
    b.ftLastWriteTime.dwLowDateTime = 1;
    require(!mbvfs::sameFile(a, b));
    b = a;
    b.nFileSizeHigh = 1;
    require(!mbvfs::sameFile(a, b));
}
