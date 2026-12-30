#include "commands.hpp"
#include "nif_edit.hpp"
#include "rig.hpp"
#include "tri_patch.hpp"
#include <cmath>

namespace mb {
using nlohmann::json;
namespace {
void check(bool ok, const char* why) {
    if (!ok) throw std::invalid_argument(why);
}
void schema(const json& j, std::initializer_list<std::string_view> keys) {
    check(j.is_object(),"Expected an object");
    for (const auto& [key,value]:j.items())
        check(std::find(keys.begin(),keys.end(),key)!=keys.end(),"Unknown edit property");
}
uint32_t id(const json& j) {
    check(j.is_number_unsigned() && j.get<uint64_t>()<=UINT32_MAX,"Expected a nonnegative 32-bit index");
    return j.get<uint32_t>();
}
double number(const json& j) {
    check(j.is_number() && std::isfinite(j.get<double>()),"Expected a finite number");
    return j.get<double>();
}
const json& array(const json& j) {
    check(j.is_array(),"Expected an array");
    return j;
}
void axes(const json& j,const char* key,patch::Axis& out) {
    if (!j.contains(key)) return;
    const auto& v=array(j.at(key));
    check(v.size()==3,"Expected three coordinates");
    for (size_t i=0;i<3;++i) if (!v[i].is_null()) out[i]=number(v[i]);
}
std::string nif_edit(std::string bytes,const json& j) {
    schema(j,{"sourceSha256","unitsPerHavok","capsules","nodes"});
    std::vector<patch::Capsule> capsules;
    std::vector<patch::Node> nodes;
    if (j.contains("capsules")) for (auto& row:array(j.at("capsules"))) {
        schema(row,{"body","leaf","children","a","b","radius","material"});
        patch::Capsule c{};
        c.body=id(row.at("body"));
        c.leaf=id(row.at("leaf"));
        if (row.contains("children")) for (auto& child:array(row.at("children"))) c.children.push_back(id(child));
        axes(row,"a",c.a);
        axes(row,"b",c.b);
        if (row.contains("radius")) c.radius=number(row.at("radius"));
        if (row.contains("material")) c.material=id(row.at("material"));
        capsules.push_back(std::move(c));
    }
    if (j.contains("nodes")) for (auto& row:array(j.at("nodes"))) {
        schema(row,{"block","name","translation","turnDegrees","scale"});
        patch::Node n{};
        n.block=id(row.at("block"));
        n.name=row.at("name").get<std::string>();
        axes(row,"translation",n.translation);
        if (row.contains("turnDegrees")) {
            const auto& v=array(row.at("turnDegrees"));
            check(v.size()==3,"Expected XYZ degrees");
            for (size_t i=0;i<3;++i) n.turnDegrees[i]=number(v[i]);
        }
        if (row.contains("scale")) n.scale=number(row.at("scale"));
        nodes.push_back(std::move(n));
    }
    double units=capsules.empty()?1:number(j.at("unitsPerHavok"));
    return patch::edit(std::move(bytes),units,capsules,nodes);
}
json fields(const std::vector<Field>& input) {
    auto out=json::array();
    for (const auto& f:input) {
        auto rows=json::array();
        for (const auto& d:f.rows) rows.push_back({d.index,d.xyz[0],d.xyz[1],d.xyz[2]});
        out.push_back({{"name",f.name},{"scale",f.scale},{"rows",std::move(rows)}});
    }
    return out;
}
}

json inspect_tri(const Input& input) {
    json out={{"sha256",input.sha256},{"shapes",json::array()}};
    if (input.bytes.starts_with("FRTRI003")) {
        auto f=read_face(input.bytes);
        out["format"]="FRTRI003";
        out["shapes"].push_back({{"name",""},{"vertices",f.vertices},{"fields",fields(f.fields)}});
    } else {
        out["format"]="TRIP";
        for (const auto& shape:read_trip(input.bytes))
            out["shapes"].push_back({{"name",shape.name},{"fields",fields(shape.fields)}});
    }
    return out;
}

std::string apply_edits(Input input,const json& request,bool nif) {
    check(request.at("sourceSha256")==input.sha256,"Source hash mismatch");
    if (nif) {
        auto result=nif_edit(input.bytes,request);
        check(result!=input.bytes,"NIF unchanged");
        return result;
    }
    schema(request,{"sourceSha256","edits"});
    std::vector<Edit> edits;
    for (auto& row:array(request.at("edits"))) {
        schema(row,{"shape","morph","vertices","changes"});
        Edit edit{row.at("shape").get<std::string>(),row.at("morph").get<std::string>(),id(row.at("vertices")),{}};
        for (auto& v:array(row.at("changes"))) {
            check(array(v).size()==4,"Expected index and XYZ");
            Delta d{id(v[0]),{}};
            for (size_t i=0;i<3;++i) {
                auto x=number(v[i+1]);
                check(std::abs(x)<=std::numeric_limits<float>::max(),"Delta overflow");
                d.xyz[i]=static_cast<float>(x);
            }
            edit.changes.push_back(d);
        }
        edits.push_back(std::move(edit));
    }
    auto result=patch_tri(input.bytes,edits);
    return {result.data.begin(),result.data.end()};
}
json inspect_rig(const Input& input) {
    auto rig = mb::hkx::read(input.bytes);
    nlohmann::json result;
    for (const auto& b : rig.animation) {
        result["animation_pose"][b.name] = b.local;
        auto& parent = result["animation_parents"][b.name];
        if (b.parent >= 0) parent = rig.animation[b.parent].name;
    }
    for (const auto& p : rig.mappings) {
        const auto& name = rig.animation[p.animation].name;
        result["offsets"][name] = p.offset;
        result["ragdoll_bones"][name] = rig.ragdoll[p.ragdoll].name;
    }
    for (std::size_t i=0; i<rig.ragdoll.size(); ++i)
        result["ragdoll_rotations"][rig.ragdoll[i].name] = rig.ragdoll_rotations[i];
    result["sha256"]=input.sha256;
    return result;
}
}
