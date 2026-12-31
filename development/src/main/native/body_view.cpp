#include "physics_frames.hpp"
#include "frame.hpp"

namespace mb {
using nlohmann::json;
using namespace frame;
static json setup_reference(const json& scene,const Input& hkx,const json& rag) {
    json info={{"state",rag.at("state")},{"file",nullptr},{"sha256",nullptr},
               {"scope","animation_reference_if_loaded"},{"matched",0}};
    auto setup=json::object();
    if(rag.at("state")=="read") {
        info["file"]=rag.at("file");
        info["sha256"]=hkx.sha256;
        info["state"]="invalid_pose";
        try {
            auto reference=physics_frames(scene,hkx,json::array());
            info["bones"]=reference.at("animationBones");
            info["matched"]=reference.at("matched");
            if(info["matched"]!=0) {
                setup=std::move(reference.at("frames"));
                for(auto& item:setup) item.erase("rest");
                info["state"]="ready";
            } else if(info["bones"]!=0) info["state"]="unmatched";
        } catch(const std::invalid_argument&) {
            // Ambiguous animation mapping must not affect the displayed skeleton.
        }
    }
    return {{"info",std::move(info)},{"frames",std::move(setup)}};
}
void project_bodies(json& data,json scene,const std::filesystem::path& mapping) {
    Input hkx;
    json rag={{"state","absent"},{"file",nullptr},{"reason",nullptr},{"bones",0},{"unmatched",json::array()}};
    json result;
    if(!mapping.empty()) {
        auto name=mapping.filename().u8string();
        rag["file"]=data["names"]["ragdoll"]=std::string(name.begin(),name.end());
        try {
            hkx=read_input(mapping);
            result=havok(scene,&hkx);
            rag["state"]="read";
            rag["bones"]=result.at("mappingCount");
            data["hkxSha256"]=hkx.sha256;
        } catch(const std::exception& error) {
            rag["state"]="unreadable";
            rag["reason"]=error.what();
        }
    }
    data["fsmpReference"]=setup_reference(scene,hkx,rag);
    if(result.is_null()) result=havok(std::move(scene),nullptr);
    const auto& nodes=data.at("skeletonNodes").at("nodeMatrices");
    data["source"]={{"skeleton",data.at("names").at("skeleton")},{"sha256",result.at("nifSha256")}};
    auto& editor=data["colliderEditor"];
    editor={{"available",true},{"source",data.at("names").at("skeleton")},{"frame","body-local"},
        {"units","game"},{"selected",nullptr},{"capsules",json::array()},{"bodies",json::array()},
        {"changed",json::array()},{"editActions",json::array()},{"bodyMatrices",json::object()},
        {"nodeMatrices",json::object()}};
    auto& graphics=data["colliders"];
    graphics={{"bodies",json::array()},{"bumper",nullptr}};
    auto& phantom=result.at("bumper");
    if(!phantom.is_null() && phantom.at("shape").at("kind")=="capsule") {
        auto name=phantom.at("bone").get<std::string>();
        auto& cap=phantom.at("shape");
        if(nodes.contains(name)) graphics["bumper"]={{"bone",name},{"index",0},{"matrix",nodes.at(name)},
            {"p1",cap.at("a")},{"p2",cap.at("b")},{"radius",cap.at("radius")}};
    }
    for(auto& body:result.at("bodies")) {
        auto name=body.at("node").get<std::string>();
        if(!body.contains("matrix") || !nodes.contains(name)) continue;
        if(rag["state"]=="read" && body.at("status")!="hkx") rag["unmatched"].push_back(name);
        auto& shapes=body.at("shapes");
        bool editable=!shapes.empty() && std::all_of(shapes.begin(),shapes.end(),[](auto& s){return s.at("kind")=="capsule";});
        json info={{"bone",name},{"kind",body.at("kind")},{"shapeKind",body.at("shapeKind")},
            {"editable",editable},{"fixedTopology",true},{"changed",false}};
        editor["bodyMatrices"][name]=body.at("matrix");
        editor["nodeMatrices"][name]=nodes.at(name);
        size_t index=0;
        for(auto& cap:shapes) {
            if(!cap.contains("world")) continue;
            auto row=info;
            auto a=cap.at("a").get<Vec>(),b=cap.at("b").get<Vec>();
            auto length=std::hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
            row["index"]=index++;
            row["p1"]=a;
            row["p2"]=b;
            row["radius"]=cap.at("radius");
            row["material"]=cap.at("material");
            row["sourceBlock"]=cap.at("leaf");
            row["bodyBlock"]=body.at("body");
            row["childBlocks"]=body.at("children");
            row["length"]=std::round(length*1000)/1000;
            row["total"]=std::round((length+2*cap.at("radius").get<double>())*1000)/1000;
            editor["capsules"].push_back(row);
            row["matrix"]=body.at("matrix");
            graphics["bodies"].push_back(std::move(row));
        }
        info["count"]=index;
        editor["bodies"].push_back(info);
    }
    editor["originalCapsules"]=editor.at("capsules");
    data["summary"]["colliders"]=editor.at("capsules").size();
    data["summary"]["ragdoll"]=rag;
}
}
