#include "physics_frames.hpp"
#include "frame.hpp"
#include "rig.hpp"
#include "cbpc.hpp"
#include <map>
#include <numbers>
#include <queue>
#include <deque>

namespace mb {
nlohmann::json envelope(const nlohmann::json&,const frame::Matrix&);
namespace {
using nlohmann::json;
using namespace frame;
struct State {
    Matrix rest, setup;
    std::string root;
    bool mapped, affected;
};
using Frames=std::map<std::string,State>;
std::string fold(std::string name) {
    for(char& c:name) if(c>='A' && c<='Z') c+='a'-'A';
    return name;
}
Frames resolve(const json& scene,const std::vector<hkx::Bone>& animation) {
    std::map<std::string,Matrix> pose;
    for (auto& bone:animation)
        if (!pose.emplace(fold(bone.name),bone.local).second)
            throw std::invalid_argument("ambiguous animation name");
    std::map<std::string,int> counts;
    std::map<unsigned,std::vector<const json*>> children;
    std::queue<std::pair<const json*,const State*>> queue;
    for (auto& row:scene.at("nodes")) {
        if (row.at("effectiveHidden").is_null()) continue;
        ++counts[fold(row.at("name"))];
        if (row.at("parent").is_null()) queue.emplace(&row,nullptr);
        else children[row.at("parent").get<unsigned>()].push_back(&row);
    }
    Frames frames;
    std::deque<State> helpers;
    while (!queue.empty()) {
        auto [row,parent]=queue.front();
        queue.pop();
        auto name=row->at("name").get<std::string>();
        auto key=fold(name);
        // Anonymous or duplicate helpers still contribute their transform to descendants.
        bool unique=!name.empty() && counts.at(key)==1;
        bool mapped=unique && pose.contains(key);
        auto local=row->at("local").get<Matrix>();
        auto reference=mapped?pose.at(key):local;
        auto& state=unique?frames[name]:helpers.emplace_back();
        state={parent?compose(parent->rest,local):local,parent?compose(parent->setup,reference):reference,
               parent?parent->root:name,mapped,mapped || (parent && parent->affected)};
        for (auto* child:children[row->at("block").get<unsigned>()]) queue.emplace(child,&state);
    }
    return frames;
}
json joint(const Frames& frames,const json& req) {
    auto a=req.at("a").get<std::string>(),b=req.at("b").get<std::string>();
    auto side=req.at("source").get<std::string>();
    if(a==b || (side!="frameInA" && side!="frameInB")) throw std::invalid_argument("invalid frame anchor");
    if(!frames.contains(a) || !frames.contains(b)) return {{"status","missing_frame"}};
    auto& first=frames.at(a);
    auto& second=frames.at(b);
    if(first.root!=second.root) return {{"status","different_roots"}};
    bool anchorA=side=="frameInA";
    auto& anchor=anchorA?first:second;
    auto& other=anchorA?second:first;
    const auto& input=req.at("local");
    if(!input.is_array() || input.size()!=4) throw std::invalid_argument("expected 4x4 matrix");
    for(auto& row:input) {
        if(!row.is_array() || row.size()!=4) throw std::invalid_argument("expected 4x4 matrix");
        for(auto& v:row) if(!v.is_number()) throw std::invalid_argument("non-numeric matrix");
    }
    auto local=input.get<Matrix>();
    scale(local);
    try {
        scale(first.rest);
        scale(second.rest);
        auto rest=compose(anchor.rest,local);
        auto ra=relative(first.rest,rest),rb=relative(second.rest,rest);
        json result={{"rest",{{"a",ra},{"b",rb}}},{"status","nif_only"}};
        result["envelope"]=envelope(req,rest);
        if(!first.affected && !second.affected) return result;
        auto setup=compose(anchor.setup,local);
        auto sa=rigid(relative(first.setup,setup)),sb=rigid(relative(second.setup,setup));
        auto old=rigid(anchorA?rb:ra);
        auto& current=anchorA?sb:sa;
        auto display=transform(other.rest,column(current,3));
        double delta[3][3],sum=0,trace=0,shift=0;
        for(int i=0;i<3;++i) {
            for(int j=0;j<3;++j) delta[i][j]=dot(column(old,i),column(current,j));
            trace+=delta[i][i];
            double d=old[i][3]-current[i][3];
            shift+=d*d;
        }
        for(int i=0;i<3;++i) for(int j=0;j<3;++j) {
            double d=delta[i][j]-delta[j][i];
            sum+=d*d;
        }
        if(!std::isfinite(shift)) throw std::overflow_error("joint shift overflow");
        result["status"]="ready";
        result["setup"]={{"a",sa},{"b",sb}};
        result["setup_on_nif"]={{"side",anchorA?"b":"a"},{"origin",display},{"shift_gu",std::sqrt(shift)},
            {"turn_deg",std::atan2(std::sqrt(sum/8),(trace-1)/2)*180/std::numbers::pi}};
        return result;
    } catch (const std::invalid_argument&) {
        return {{"status","unsupported_frame"}};
    }
}
}
json physics_frames(const json& scene,const Input& hkxInput,const json& joints) {
    auto rig=hkx::read(hkxInput.bytes);
    auto frames=resolve(scene,rig.animation);
    json out={{"hkxSha256",hkxInput.sha256},{"nifSha256",scene.at("nifSha256")},{"joints",json::array()}};
    int matched=0;
    for (auto& [name,f]:frames) {
        matched+=f.mapped;
        out["frames"][name]={{"rest",f.rest},{"matrix",f.setup},{"root",f.root},
            {"local",f.mapped?"hkx":"nif"},{"affected",f.affected}};
    }
    out["matched"]=matched;
    if(!joints.is_array()) throw std::invalid_argument("expected joint array");
    for (auto& req:joints) out["joints"].push_back(joint(frames,req));
    return out;
}
json contacts(const json& scene,const Input& txt,double weight) {
    if (!(weight>=0 && weight<=100)) throw std::invalid_argument("weight outside 0..100");
    auto frames=resolve(scene,{});
    auto doc=cbpc::parse(txt.bytes);
    json out={{"sha256",txt.sha256},{"nifSha256",scene.at("nifSha256")},{"weight",weight},
              {"contacts",json::array()},{"unsupported",doc.unsupported}};
    for(auto& c:doc.contacts) {
        json r={{"node",c.node},{"line",c.line},{"context",c.context}};
        auto w=static_cast<float>(weight);
        try {
            r["local"]=cbpc::local(c,w);
            if(c.context!="declared" && c.context!="source_snippet") r["status"]="withheld_configured_context";
            else if(!frames.contains(c.node)) r["status"]="unresolved_node";
            else {
                r["world"]=cbpc::world(c,w,frames.at(c.node).rest);
                r["status"]="resolved";
            }
        } catch(const std::invalid_argument&) {r["status"]=r.contains("local")?"unsupported_frame":"invalid_geometry";}
        out["contacts"].push_back(std::move(r));
    }
    return out;
}

json havok(json scene,const Input* mapping) {
    auto frames=resolve(scene,{});
    std::map<std::string,Matrix> offsets;
    if (mapping) {
        auto rig=hkx::read(mapping->bytes);
        for (auto& entry:rig.mappings) offsets[rig.animation[entry.animation].name]=entry.offset;
        scene["hkxSha256"]=mapping->sha256;
    }
    for (auto& row:scene.at("bodies")) {
        auto name=row.at("node").get<std::string>();
        if (!frames.contains(name) || !frames.contains(frames.at(name).root)) {
            row["status"]="missing_frame";
            continue;
        }
        const auto& state=frames.at(name);
        try {
            auto m=state.rest;
            double ratio=scale(frames.at(state.root).rest)/scale(m);
            if (std::abs(ratio-1)>=1e-6)
                for(int i=0;i<3;++i) for(int j=0;j<3;++j) m[i][j]*=ratio;
            if (offsets.contains(name)) m=compose(m,offsets.at(name));
            auto factor=scale(m,2e-6);
            row["status"]=offsets.contains(name)?"hkx":"node";
            row["matrix"]=m;
            for (auto& cap:row.at("shapes")) {
                if (cap.at("kind")=="unsupported") continue;
                cap["world"]={{"a",transform(m,cap.at("a").get<Vec>())},
                              {"b",transform(m,cap.at("b").get<Vec>())},
                              {"radius",factor*cap.at("radius").get<double>()}};
            }
        } catch(const std::invalid_argument&) {row["status"]="unsupported_frame";}
    }
    scene.erase("nodes");
    scene.erase("shapes");
    return scene;
}
}
