#include "../../main/native/cbpc.hpp"
#include <iostream>
#include <nlohmann/json.hpp>
#include <cassert>
using namespace mb::cbpc;
int main() {
    const std::string s="\xef\xbb\xbf[X]\r\n +0, .0,1e-4,3 & 4,5,6,7 # note\r\n";
    assert(replace(s,{{0,7,15},{0,0,-3}})=="\xef\xbb\xbf[X]\r\n -3, .0,1e-4,3 & 4,5,6,15 # note\r\n");
    for (auto bad:std::vector<std::vector<Change>>{{{0,1,5},{0,1,4}},{{0,3,-1}},{{1,1,3}},{{0,8,0}}}) {
        try { replace(s,bad); return 2; } catch (const std::logic_error&) {}
    }
    mb::frame::Matrix node{{{0,-2,0,10},{2,0,0,-3},{0,0,2,20},{0,0,0,1}}};
    auto contact=parse(s).contacts.at(0);
    auto v=world(contact,50,node);
    assert(v.size()==2 && v[1][0]==0 && v[1][1]==5 && v[1][2]==32 && v[1][3]==14);
    for (double k:{0.,-2.,1.5}) {
        node[2][2]=k;
        try { world(contact,50,node); return 3; } catch (const std::invalid_argument&) {}
    }
    std::string data(std::istreambuf_iterator<char>(std::cin),{});
    auto doc=parse(data);
    nlohmann::json result=nlohmann::json::array();
    for (auto& r:doc.contacts) {
        auto points=nlohmann::json::array();
        for(float weight:{0.f,1.f,33.33f,50.f,99.f,100.f}) points.push_back(local(r,weight));
        result.push_back({r.node,r.context,r.line,points});
    }
    std::cout<<result.dump();
}
