#include "session.hpp"
#include "commands.hpp"
#include <map>
#include <set>

namespace mb {
std::string skeleton_export(const Model& model,const nlohmann::json& data,const nlohmann::json& recipe) {
    using nlohmann::json;
    using std::string;
    const auto& actions=recipe.at("actions");
    if(model.skeleton.empty() || recipe.at("format")!="morphbench-workspace" || recipe.at("version")!=1 ||
       !actions.is_array() || actions.size()>4096 || recipe.at("source")!=data.at("source"))
        throw std::invalid_argument("workspace source mismatch");
    auto input=read_input(model.skeleton);
    if(data.at("source").at("sha256").get<string>()!=input.sha256) throw std::invalid_argument("skeleton changed");
    using Key=std::pair<string,unsigned>;
    std::map<Key,const json*> original;
    for(auto& cap:data.at("colliderEditor").at("capsules"))
        if(cap.at("editable")==true) original.emplace(Key{cap.at("bone"),cap.at("index")},&cap);
    std::map<Key,json> edits;
    static const std::set<string> view={"collider_select","physics_weight","respect_file_visibility",
        "workspace_mode","workspace_tab","physics_replace","physics_set","ppb_replace","ppb_set","ppb_link","ppb_unlink"};
    for(auto& action:actions) {
        auto method=action.at("method").get<string>();
        const auto& args=action.at("args");
        if(!args.is_array()) throw std::invalid_argument("invalid arguments");
        if(view.contains(method)) continue;
        if(method=="collider_reset" && args.empty()) {edits.clear(); continue;}
        if(method!="collider_set" || args.size()!=3 || !args[1].is_number_unsigned() ||
           args[1].get<uint64_t>()>UINT32_MAX || !args[2].is_object()) throw std::invalid_argument("unknown edit");
        Key key{args[0],args[1]};
        auto& source=*original.at(key);
        auto& change=edits[key];
        if(change.is_null()) change={{"body",source.at("bodyBlock")},{"children",source.at("childBlocks")},
            {"leaf",source.at("sourceBlock")}};
        for(auto& [k,v]:args[2].items()) {
            if(k=="radius" && v.is_number()) change[k]=v;
            else if((k=="p1" || k=="p2") && v.is_array() && v.size()==3) {
                for(auto& x:v) if(!x.is_number()) throw std::invalid_argument("invalid XYZ");
                change[k=="p1"?"a":"b"]=v;
            } else throw std::invalid_argument("invalid field");
        }
    }
    if(edits.empty()) return input.bytes;
    json patches=json::array();
    for(auto& [key,item]:edits) patches.push_back(std::move(item));
    json job={{"sourceSha256",input.sha256},{"unitsPerHavok",69.99125},{"capsules",patches}};
    return apply_edits(std::move(input),job,true);
}
}
