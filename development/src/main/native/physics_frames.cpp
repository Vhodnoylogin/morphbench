#include "physics_frames.hpp"
#include "frame.hpp"
#include "rig.hpp"
#include "cbpc.hpp"
#include <map>
#include <numbers>
#include <queue>
#include <set>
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
struct Attached {
    Frames frames;
    json parents=json::object();
    std::string binding;
};
Attached mount_nodes(const json& scene,const Frames& base,const json& mesh) {
    Attached result;
    if(mesh.is_null()) return result;
    std::map<unsigned,const json*> blocks;
    std::map<std::string,int> counts;
    std::set<std::string> existing;
    for(auto& n:scene.at("nodes")) existing.insert(fold(n.at("name")));
    for(auto& n:mesh.at("nodes")) {
        blocks.emplace(n.at("block").get<unsigned>(),&n);
        ++counts[fold(n.at("name"))];
        if(!n.at("parent").is_null() || n.at("effectiveHidden").is_null()) continue;
        for(auto& entry:n.at("strings")) if(entry.at("key")=="HDT Skinned Mesh Physics Object") {
            if(!result.binding.empty()) throw std::invalid_argument("ambiguous mesh binding");
            result.binding=entry.at("value").get<std::string>();
        }
    }
    result.frames=base;
    for(auto& n:mesh.at("nodes")) {
        auto name=n.at("name").get<std::string>();
        if(name.empty() || existing.contains(fold(name)) || counts.at(fold(name))!=1 ||
           n.at("parent").is_null() || n.at("effectiveHidden").is_null()) continue;
        auto& p=*blocks.at(n.at("parent").get<unsigned>());
        if(p.at("parent").is_null()) continue;
        auto& root=*blocks.at(p.at("parent").get<unsigned>());
        auto parent=p.at("name").get<std::string>();
        if(!root.at("parent").is_null() || !base.contains(parent) || counts.at(fold(parent))!=1) continue;
        auto& frame=base.at(parent);
        auto local=n.at("local").get<Matrix>();
        try {
            scale(local);
            auto rest=compose(frame.rest,local),setup=compose(frame.setup,local);
            scale(rest);
            scale(setup);
            result.frames.emplace(name,State{rest,setup,frame.root,false,frame.affected});
            result.parents[name]={{"parent",parent},{"block",n.at("block")}};
        } catch(const std::invalid_argument&) { continue; }
    }
    return result;
}
Attached attachments(const json& scene,const Frames& base,const json& mesh,const std::filesystem::path& source) {
    if(mesh.is_null()) return {};
    auto result=mount_nodes(scene,base,mesh);
    auto binding=fold(result.binding);
    std::replace(binding.begin(),binding.end(),'\\','/');
    auto file=fold(source.generic_string());
    if(!binding.starts_with("skse/plugins/") || binding.find("..")!=std::string::npos ||
       !binding.ends_with(".xml") || !(file==binding || file.ends_with("/"+binding)))
        throw std::invalid_argument("XML differs from mesh binding path");
    return result;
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
json physics_frames(const json& scene,const Input& hkxInput,const json& joints,const json& mesh,const std::filesystem::path& source) {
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
    out["animationBones"]=rig.animation.size();
    if(!joints.is_array()) throw std::invalid_argument("expected joint array");
    auto extra=attachments(scene,frames,mesh,source);
    for (auto& req:joints) {
        auto original=joint(frames,req);
        if(original.at("status")=="missing_frame" && !extra.frames.empty()) {
            auto trial=joint(extra.frames,req);
            if(trial.at("status")=="ready") {
                for(auto side:{"a","b"}) {
                    auto name=req.at(side).get<std::string>();
                    if(extra.parents.contains(name)) trial["parents"][name]=extra.parents.at(name);
                }
                trial["binding"]=extra.binding;
                trial["nifSha256"]=mesh.at("nifSha256");
                original["attachment_setup"]=std::move(trial);
            }
        }
        out["joints"].push_back(std::move(original));
    }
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
        scene["mappingCount"]=rig.mappings.size();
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

namespace mb {
nlohmann::json skeleton_nodes(const nlohmann::json& scene) {
    auto frames=resolve(scene,{});
    std::map<unsigned,std::string> names;
    std::map<std::string,int> counts;
    for(auto& row:scene.at("nodes")) {
        auto name=row.at("name").get<std::string>();
        names[row.at("block").get<unsigned>()]=name;
        ++counts[name];
    }
    json nodes=json::array(),parents=json::object(),matrices=json::object();
    json unresolved=json::array(),reflected=json::array(),ambiguous=json::array();
    for(auto& [key,n]:counts) if(n>1) ambiguous.push_back(key);
    for(auto& row:scene.at("nodes")) {
        auto name=row.at("name").get<std::string>();
        auto parent=row.at("parent");
        nodes.push_back({{"block",row.at("block")},{"name",name},{"parentBlock",parent}});
        if(name.empty() || counts[name]>1) continue;
        if(!frames.contains(name)) {unresolved.push_back(name);continue;}
        auto& m=frames.at(name).rest;
        double det=dot(column(m,0),cross(column(m,1),column(m,2)));
        if(!std::isfinite(det) || det==0) {unresolved.push_back(name);continue;}
        if(det<0) reflected.push_back(name);
        matrices[name]=m;
        parents[name]=parent.is_null()?json(nullptr):json(names.at(parent.get<unsigned>()));
    }
    std::sort(nodes.begin(),nodes.end(),[](auto& a,auto& b){return a.at("block")<b.at("block");});
    return {{"space","scene"},{"sourceSha256",scene.at("nifSha256")},{"nodeMatrices",matrices},
        {"parents",parents},{"nodes",nodes},{"ambiguousNames",ambiguous},{"unresolved",unresolved},
        {"reflectedNames",reflected},{"issues",json::array()}};
}
}

namespace mb {
void mesh_guides(json& data,const json& mesh) {
    auto& physics=data["physics"];
    auto& paths=physics["nifFsmpBindings"]=json::array();
    auto& body=data["morphBinding"]["bodyTri"]=json::array();
    std::map<std::string,std::map<std::string,std::string>> declarations;
    for(auto key:{"nodes","shapes"}) for(auto& n:mesh.at(key)) for(auto& entry:n.at("strings")) {
        if(entry.at("key")=="BODYTRI") body.push_back(entry.at("value"));
        if(entry.at("key")!="HDT Skinned Mesh Physics Object") continue;
        auto path=entry.at("value").get<std::string>();
        paths.push_back(path);
        auto normalized=fold(path);
        std::replace(normalized.begin(),normalized.end(),'\\','/');
        declarations[normalized.substr(normalized.rfind('/')+1)][normalized]=path;
    }
    if(paths.empty()) return;
    auto bindings=json::object(),frames=json::object();
    for(auto& [name,variants]:declarations) if(!name.empty() && variants.size()==1)
        bindings[name]=variants.begin()->second;
    auto& source=data["fsmpMeshSource"];
    source={{"identity",physics.at("nifIdentity")},{"bindings",bindings},{"sha256",data.at("morphSource").at("nifSha256")}};
    std::set<std::string> reserved;
    for(auto& shape:mesh.at("shapes")) reserved.insert(fold(shape.at("name")));
    Frames base;
    json scene={{"nodes",json::array()}};
    if(data.contains("skeletonNodes") && data.at("skeletonNodes").is_object()) {
        auto& nodes=data.at("skeletonNodes");
        scene["nodes"]=nodes.at("nodes");
        for(auto& n:scene.at("nodes")) reserved.insert(fold(n.at("name")));
        for(auto& [name,f]:data.at("fsmpReference").at("frames").items()) {
            if(!nodes.at("nodeMatrices").contains(name)) continue;
            base.emplace(name,State{nodes.at("nodeMatrices").at(name).get<Matrix>(),f.at("matrix").get<Matrix>(),
                                     f.at("root"),false,f.at("affected")});
        }
    }
    Attached extra;
    if(!base.empty() && paths.size()==1) extra=mount_nodes(scene,base,mesh);
    auto rest=resolve(mesh,{});
    for(auto& n:mesh.at("nodes")) {
        auto name=n.at("name").get<std::string>();
        if(!rest.contains(name) || reserved.contains(fold(name))) continue;
        auto& row=frames[name];
        row={{"source","mesh"},{"block",n.at("block")},{"matrix",rest.at(name).rest}};
        if(!extra.parents.contains(name)) continue;
        auto& f=extra.frames.at(name);
        row["attachment"]={{"parent",extra.parents.at(name).at("parent")},{"rest",f.rest},
            {"setup",{{"root",f.root},{"local","mesh"},{"affected",f.affected},{"matrix",f.setup}}}};
    }
    source["frames"]=std::move(frames);
}
}
