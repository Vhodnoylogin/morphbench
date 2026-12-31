#include "viewer.hpp"
#include "scene.hpp"
#include "physics_frames.hpp"
#include "frame.hpp"
#include <set>

namespace mb {
namespace {
using nlohmann::json;
using namespace frame;
Vec vector3(const json& data,double limit) {
    if(!data.is_array() || data.size()!=3) throw std::invalid_argument("expected XYZ");
    for(auto& x:data) if(!x.is_number() || !(std::abs(x.get<double>())<=limit))
        throw std::invalid_argument("invalid coordinate");
    return data.get<Vec>();
}
double uniform(const Matrix& m,double tolerance,bool rotation) {
    double det=dot(column(m,0),cross(column(m,1),column(m,2)));
    double s=rotation?1:std::cbrt(det);
    if(s<=0 || !std::isfinite(s) || (rotation && std::abs(det-1)>tolerance)) return 0;
    for(int i=0;i<3;++i) for(int j=0;j<3;++j)
        if(std::abs(dot(column(m,i),column(m,j))/(s*s)-(i==j))>tolerance) return 0;
    return s;
}
}
void project_bodies(json&,json,const std::filesystem::path&);
void attach_slots(json& data,const std::filesystem::path& skeleton,const std::filesystem::path& project,const std::filesystem::path& mapping) {
    if(skeleton.empty()) {
        if(!project.empty() || !mapping.empty()) throw std::invalid_argument("missing skeleton");
        return;
    }
    auto scene=inspect_scene(skeleton,false,true);
    auto nodes=skeleton_nodes(scene);
    auto file=skeleton.filename().u8string();
    data["names"]["skeleton"]=data["summary"]["skeleton"]=std::string(file.begin(),file.end());
    auto& state=data.at("slots");
    auto& anchors=state["anchors"]=nodes.at("nodeMatrices");
    data["skeletonNodes"]=std::move(nodes);
    auto hkx=mapping;
    if(hkx.empty()) {
        auto sibling=skeleton;
        sibling.replace_extension(".hkx");
        if(std::filesystem::is_regular_file(sibling)) hkx=sibling;
    }
    project_bodies(data,std::move(scene),hkx);
    if(project.empty()) return;
    auto input=json::parse(read_input(project).bytes);
    auto rows=input.at("placements");
    auto& cfg=data.at("settings");
    auto limit=cfg.at("placementCoordinateLimit").get<double>();
    auto tol=cfg.at("placementRotationTolerance").get<double>();
    if(!input.at("metadata").is_object() || !rows.is_array() || rows.size()>cfg.at("placementLimit").get<size_t>())
        throw std::invalid_argument("invalid placements");
    std::set<std::string> names;
    for(auto& row:rows) {
        auto name=row.at("name").get<std::string>(),anchor=row.at("anchor").get<std::string>();
        if(row.size()!=8 || !row.at("enabled").is_boolean() || !row.at("attributes").is_object()
           || name.find_first_not_of(" \r\n\t")==std::string::npos || !names.insert(name).second
           || anchor.find_first_not_of(" \r\n\t")==std::string::npos)
            throw std::invalid_argument("invalid placement");
        auto pos=vector3(row.at("position"),limit),offset=vector3(row.at("center"),limit);
        auto& rot=row.at("rotation");
        if(!rot.is_array() || rot.size()!=3) throw std::invalid_argument("expected rotation");
        Matrix local{};
        local[3][3]=1;
        for(int i=0;i<3;++i) {
            auto r=vector3(rot.at(i),limit);
            std::copy(r.begin(),r.end(),local[i].begin());
            local[i][3]=pos[i];
        }
        if(!row.at("radius").is_number()) throw std::invalid_argument("invalid radius");
        auto radius=row.at("radius").get<double>();
        if(!(radius>0 && radius<=limit) || !uniform(local,tol,true)) throw std::invalid_argument("invalid slot frame");
        json preview={{"name",name},{"anchor",anchor},{"enabled",row.at("enabled")},{"available",false},
            {"customized",false},{"variant",nullptr},{"definitionFields",json::array()},{"variantFields",json::array()}};
        if(anchors.contains(anchor)) {
            auto m=anchors.at(anchor).get<Matrix>();
            if(double scale=uniform(m,tol,false)) {
                auto world=compose(m,local);
                preview["available"]=true;
                preview["origin"]=column(world,3);
                preview["center"]=transform(world,offset);
                preview["radius"]=radius*scale;
                for(int i=0;i<3;++i) preview["axes"].push_back({world[i][0],world[i][1],world[i][2]});
            }
        }
        state["preview"].push_back(preview);
    }
    std::sort(state["preview"].begin(),state["preview"].end(),[](auto& a,auto& b){return a.at("name")<b.at("name");});
    state["effective"]=rows;
    state["project"]=state["session"]["project"]=input;
}
}
