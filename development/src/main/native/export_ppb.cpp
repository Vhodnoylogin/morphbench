#include "export.hpp"
#include <charconv>
#include <cmath>

namespace mb {
namespace {
// PPB 3.0 CapFix kSlotNode and Tuning.cpp, 7cd6f23. Spaces inside brackets matter.
struct Bank { const char* name; const char* node; size_t last; };
constexpr Bank banks[]={
    {"Hand","NPC R Hand [RHnd]",7}, {"Fore","NPC R Forearm [RLar]",3},
    {"Upper","NPC R UpperArm [RUar]",5}, {"Head","NPC Head [Head]",34},
    {"Spine0","NPC Spine [Spn0]",12}, {"Spine1","NPC Spine1 [Spn1]",13},
    {"Spine2","NPC Spine2 [Spn2]",27}, {"Neck","NPC Neck [Neck]",4},
    {"Thigh","NPC R Thigh [RThg]",9}, {"Calf","NPC R Calf [RClf]",6},
    {"Foot","NPC R Foot [Rft ]",5}, {"Com","NPC COM [COM ]",43}
};
std::string decimal(double value,bool radius=false) {
    float f=static_cast<float>(value);
    if(!std::isfinite(f) || (value!=0 && f==0) || (radius && f<=0))
        throw std::runtime_error("invalid PPB dimension");
    char buf[48];
    auto result=std::to_chars(buf,buf+sizeof buf,f,std::chars_format::general,9);
    if(result.ec!=std::errc{}) throw std::runtime_error("invalid PPB decimal");
    return {buf,result.ptr};
}
}
std::string ppb_source(const nlohmann::json& scene,std::string_view node) {
    const Bank* bank=nullptr;
    for(auto& b:banks) if(node==b.node) bank=&b;
    if(!bank) throw std::runtime_error("expected exact right or center PPB bone");
    const nlohmann::json* body=nullptr;
    for(auto& row:scene.at("bodies")) if(row.at("node").get_ref<const std::string&>()==node) {
        if(body) throw std::runtime_error("ambiguous PPB body");
        body=&row;
    }
    if(!body) throw std::runtime_error("missing PPB body");
    auto& shapes=body->at("shapes");
    bool list=body->at("shapeKind")=="bhkListShape";
    size_t first=list && std::string_view(bank->name)=="Hand" ? 1 : 0;
    if(shapes.empty() || shapes.size()+first>bank->last+1 ||
        (list ? body->at("children").size()!=shapes.size() :
        body->at("shapeKind")!="bhkCapsuleShape" || shapes.size()!=1))
        throw std::runtime_error("unsupported PPB topology");
    std::string out;
    for(auto& c:shapes) {
        if(c.at("kind")!="capsule") throw std::runtime_error("expected direct capsules");
        auto key=std::string("cap")+bank->name;
        if(first) key+="C"+std::to_string(first);
        ++first;
        out+=key+"Enable 1\n";
        for(auto end:{"a","b"}) for(size_t i=0;i<3;++i)
            out+=key+(*end=='a'?"A":"B")+"XYZ"[i]+" "+decimal(c.at(end).at(i).get<double>())+"\n";
        out+=key+"R "+decimal(c.at("radius").get<double>(),true)+"\n";
    }
    return out;
}
}
