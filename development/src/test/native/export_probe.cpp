#include "../../main/native/export.hpp"
#include <iostream>

int main() try {
    nlohmann::json j;
    std::cin>>j;
    auto files=mb::cbpc_files(j.at("rows"),j.at("config"));
    files["system.xml"]=mb::fsmp_xml(j.at("rows"),j.at("config"));
    std::cout<<files.dump();
} catch (const std::exception& error) {
    std::cerr<<error.what();
    return 1;
}
