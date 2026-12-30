#include "../../main/native/nif_edit.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <fcntl.h>
#include <io.h>
using namespace mb::patch;
int wmain(int argc, wchar_t** argv) try {
    std::ifstream f(std::filesystem::path(argv[1]),std::ios::binary);
    std::string bytes(std::istreambuf_iterator<char>(f),{});
    std::vector<Capsule> caps;
    Id body,leaf,count;
    while (std::cin>>body>>leaf>>count) {
        Capsule c{body,leaf,{}};
        while(count--) { Id child; if (!(std::cin>>child)) return 3; c.children.push_back(child); }
        c.a[1]=-4.25;
        if (leaf%2) c.radius=7.5;
        else c.b[0]=1.125;
        caps.push_back(c);
    }
    std::vector<Node> nodes;
    if (argc>3) {
        Node n{static_cast<Id>(std::stoul(argv[2])),std::filesystem::path(argv[3]).string()};
        n.translation[0]=3.5;
        n.scale=1.125;
        n.turnDegrees={0,0,90};
        nodes.push_back(n);
    }
    auto result=edit(bytes,70,caps,nodes);
    _setmode(_fileno(stdout),_O_BINARY);
    std::cout.write(result.data(),result.size());
} catch (const std::exception& ex) {
    std::cerr<<ex.what();
    return 2;
}
