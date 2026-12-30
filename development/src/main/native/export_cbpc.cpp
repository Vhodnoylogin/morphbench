#include "export_common.hpp"
#include <set>

namespace mb {
using namespace exports;
namespace {
string alias(string stem) {
    for(size_t i=0;(i=stem.find('[',i))!=string::npos;) {
        auto end=stem.find(']',i);
        if(end==string::npos) break;
        stem.erase(i,end-i+1);
    }
    stem.erase(0,stem.find_first_not_of(" "));
    if(stem.starts_with("NPC ")) stem.erase(0,4);
    string out="MB";
    for(char c:stem) if((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9')) out+=c;
    return out;
}
string capsule(const json& cap) {
    auto r=number(cap.at("radius"));
    if(r<0) throw std::invalid_argument("negative radius");
    auto endpoint=[&](const json& p) {
        string s;
        for(auto& x:triple(p)) s+=format(number(x),true)+",";
        return s+format(r,true);
    };
    auto line=endpoint(cap.at("p1"))+" & "+endpoint(cap.at("p2"));
    return line+" | "+line+"\n";
}
string parameters(const string& group,const json& cfg) {
    string out;
    auto add=[&](string key,double v){out+=group+"."+key+" "+format(v)+"\n";};
    auto val=[&](string key){return number(cfg.at("cbpc"+key));};
    std::array<string,3> axes{"X","Y","Z"};
    add("stiffness",val("Stiffness"));
    add("stiffness2",val("Stiffness2"));
    add("damping",val("Damping"));
    for(auto& axis:axes) {
        add(axis+"maxoffset",val("MaxOffset"));
        add(axis+"minoffset",-val("MaxOffset"));
    }
    add("timetick",val("TimeTick"));
    auto vector=[&](string prefix,const json& a) {
        triple(a);
        for(int i=0;i<3;++i) add(prefix+axes[i],number(a[i]));
    };
    vector("linear",cfg.at("cbpcLinear"));
    for(auto& a:axes) for(auto& b:axes) if(a!=b) add("linear"+a+"spreadforce"+b,val("SpreadForce"));
    vector("rotational",cfg.at("cbpcRotational"));
    auto& matrix=triple(cfg.at("cbpcLinearRotation"));
    for(int i=0;i<3;++i) vector("linear"+axes[i]+"rotation",matrix[i]);
    add("timeStep",val("TimeStep"));
    add("collisionFriction",val("CollisionFriction"));
    add("collisionPenetration",val("CollisionPenetration"));
    add("collisionMultipler",val("CollisionMultiplier"));
    add("collisionMultiplerRot",val("CollisionMultiplierRot"));
    add("collisionElastic",val("CollisionElastic"));
    for(auto& axis:axes) {
        add("collision"+axis+"maxOffset",val("CollisionOffset"));
        add("collision"+axis+"minOffset",-val("CollisionOffset"));
    }
    return out;
}
}
json cbpc_files(const json& rows,const json& config) {
    string master="[ConfigMap]\n", settings, nodes="[AffectedNodes]\n", shapes;
    std::set<string> groups;
    for(auto& row:array(rows)) {
        if(!row.at("fit").get<bool>()) continue;
        auto group=alias(name(row.at("chain")));
        if(!groups.insert(group).second) throw std::invalid_argument("duplicate CBPC alias");
        master+="<\n";
        for(auto& l:array(row.at("links"))) {
            auto bone=name(l.at("bone"));
            if(bone.find_first_of("#=<>")!=string::npos || bone.front()==';')
                throw std::invalid_argument("invalid CBPC node");
            master+=bone+"="+group+"\n";
            if(l.at("capsule").is_null()) continue;
            nodes+=bone+"\n";
            shapes+="\n["+bone+"]\n"+capsule(l.at("capsule"));
        }
        master+=">\n";
        settings+=parameters(group,config);
    }
    return {{"CBPCMasterConfig.txt",master},{"CBPConfig.txt",settings},{"CBPCollisionConfig.txt",nodes+shapes}};
}
}
