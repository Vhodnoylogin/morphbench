#include "scene.hpp"
#include "files.hpp"
#include <sstream>
#include <NifFile.hpp>
#include <ExtraData.hpp>
#include <Skin.hpp>
#include <algorithm>
#include <cmath>
#include <unordered_set>

namespace mb {
using namespace nifly;
using nlohmann::json;

namespace {
json matrix(const MatTransform& t) {
    auto result = json::array();
    for (int i = 0; i < 3; ++i) {
        auto r = t.rotation[i] * t.scale;
        result.push_back({r.x, r.y, r.z, t.translation[i]});
    }
    result.push_back({0, 0, 0, 1});
    return result;
}

class Graph {
    NifFile& file;
    NiNode* root;
    std::unordered_map<NiAVObject*, NiNode*> parents;
public:
    explicit Graph(NifFile& f) : file(f), root(f.GetRootNode()) {
        for (auto* node : file.GetNodes()) {
            for (auto& edge : node->childRefs) {
                auto* child = file.GetHeader().GetBlock(edge);
                if (!child) continue;
                auto [pos, first] = parents.emplace(child, node);
                if (!first && pos->second != node) pos->second = nullptr;
            }
        }
    }
    json describe(NiAVObject* object) const {
        const auto it = parents.find(object);
        auto* parent = it == parents.end() ? nullptr : it->second;
        json result{{"name", object->name.get()}, {"block", file.GetBlockID(object)},
                    {"parent", parent ? json(file.GetBlockID(parent)) : json(nullptr)},
                    {"local", matrix(object->GetTransformToParent())},
                    {"flags", object->flags}, {"effectiveHidden", nullptr}};
        std::unordered_set<NiAVObject*> visited;
        result["ancestors"]=json::array();
        bool hidden = false;
        for (auto* current = object; current && visited.insert(current).second;) {
            if(current!=object) result["ancestors"].push_back({{"block",file.GetBlockID(current)},
                {"name",current->name.get()},{"flags",current->flags},{"hidden",bool(current->flags&1u)}});
            hidden |= (current->flags & 1u) != 0;
            auto above = parents.find(current);
            if (above == parents.end()) {
                if (current == root) result["effectiveHidden"] = hidden;
                break;
            }
            current = above->second;
        }
        auto bindings = json::array();
        for (auto& ref : object->extraDataRefs) {
            auto* text = file.GetHeader().GetBlock<NiStringExtraData>(ref);
            if (text) bindings.push_back({{"key", text->name.get()}, {"value", text->stringData.get()}});
        }
        result["strings"] = std::move(bindings);
        return result;
    }
};

json palette(NifFile& file, NiShape* shape, bool weights) {
    auto bones = json::array();
    auto* skin = file.GetHeader().GetBlock<NiBoneContainer>(shape->SkinInstanceRef());
    if (!skin) return bones;
    // Keep empty slots: a compacted bone list changes the meaning of vertex indices.
    for (auto& ref : skin->boneRefs) {
        auto* node = file.GetHeader().GetBlock(ref);
        const auto index = static_cast<uint32_t>(bones.size());
        json bone{{"index", index}, {"block", node ? json(ref.index) : json(nullptr)},
                  {"name", node ? json(node->name.get()) : json(nullptr)}};
        MatTransform bind;
        if (file.GetShapeTransformSkinToBone(shape, index, bind)) bone["skinToBone"] = matrix(bind);
        if (weights) {
            std::unordered_map<uint16_t, float> values;
            file.GetShapeBoneWeights(shape, index, values);
            std::vector<std::pair<uint16_t, float>> ordered(values.begin(), values.end());
            std::sort(ordered.begin(), ordered.end());
            bone["weights"] = ordered;
        }
        bones.push_back(std::move(bone));
    }
    return bones;
}
}

json file_visibility(NifFile& file) {
    Graph graph(file);
    json rows=json::array();
    size_t visible=0,hidden=0,unknown=0;
    for(auto* shape:file.GetShapes()) {
        auto node=graph.describe(shape);
        auto effective=node.at("effectiveHidden");
        bool complete=!effective.is_null();
        bool inherited=false;
        for(auto& ancestor:node.at("ancestors")) inherited|=ancestor.at("hidden").get<bool>();
        const char* state=complete?(effective.get<bool>()?"hidden":"visible"):"unknown";
        if(!complete) ++unknown;
        else if(effective.get<bool>()) ++hidden;
        else ++visible;
        rows.push_back({{"name",node.at("name")},{"block",node.at("block")},{"localFlags",node.at("flags")},
                        {"localHidden",bool(shape->flags&1u)},{"ancestors",node.at("ancestors")},
                        {"ancestryComplete",complete},{"complete",complete},{"inheritedHidden",inherited},
                        {"effectiveHidden",effective},{"state",state},{"issues",json::array()},
                        {"viewerVisible",true},{"inspectionVisible",true},{"exclusion",nullptr}});
    }
    std::sort(rows.begin(),rows.end(),[](const json& a,const json& b){return a.at("name")<b.at("name");});
    json counts={{"visible",visible},{"hidden",hidden},{"unknown",unknown},{"viewerVisible",rows.size()},
                 {"inspectionVisible",rows.size()}};
    return {{"scope","nif-file"},{"runtimeEvaluated",false},{"respectFileVisibility",false},
            {"showFileHidden",false},{"complete",!unknown},{"counts",counts},{"shapes",std::move(rows)}};
}
json describe_graph(NifFile& file) {
    Graph graph(file);
    json mesh={{"nodes",json::array()},{"shapes",json::array()}};
    for(auto* node:file.GetNodes()) mesh["nodes"].push_back(graph.describe(node));
    for(auto* shape:file.GetShapes()) mesh["shapes"].push_back(graph.describe(shape));
    return mesh;
}
json read_bodies(NifFile&,json&);
json inspect_scene(const std::filesystem::path& path, bool weights, bool bodies) {
    NifFile file;
    auto input = read_input(path);
    std::istringstream stream(std::move(input.bytes), std::ios::binary);
    if (file.Load(stream) != 0) throw std::runtime_error("Unable to load NIF");
    auto result=describe_graph(file);
    size_t index=0;
    for (auto* shape : file.GetShapes()) {
        auto& info=result.at("shapes").at(index++);
        auto* verts = file.GetVertsForShape(shape);
        if (!verts || verts->size() != shape->GetNumVertices())
            throw std::runtime_error("Incomplete vertex data");
        info["vertices"] = verts->size();
        info["triangles"] = shape->GetNumTriangles();
        if (!verts->empty()) {
            auto lo = verts->front(), hi = lo;
            for (const auto& v : *verts) for (int i = 0; i < 3; ++i) {
                if (!std::isfinite(v[i])) throw std::runtime_error("Nonfinite vertex");
                lo[i] = std::min(v[i], lo[i]);
                hi[i] = std::max(v[i], hi[i]);
            }
            info["bounds"] = {{"min", {lo.x, lo.y, lo.z}}, {"max", {hi.x, hi.y, hi.z}}};
        }
        info["bones"] = palette(file, shape, weights);
    }
    result["insideMo2"]=inside_mo2();
    result["nifSha256"]=input.sha256;
    if (bodies) result["bodies"]=read_bodies(file,result["bumper"]);
    return result;
}
}
