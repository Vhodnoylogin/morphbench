#include <NifFile.hpp>
#include <bhk.hpp>
#include <nlohmann/json.hpp>

namespace mb {
using namespace nifly;
using nlohmann::json;
namespace {
constexpr double units=69.99125;
json point(Vector3 v) {
    constexpr auto factor=static_cast<float>(units);
    return {v.x*factor,v.y*factor,v.z*factor};
}
json leaf(NiHeader& h,uint32_t block) {
    json item={{"leaf",block}};
    if (auto* c=h.GetBlock<bhkCapsuleShape>(block)) {
        item["a"]=point(c->point1);
        item["b"]=point(c->point2);
        item["radius"]=c->radius1*units;
        item["radii"]={c->radius*units,c->radius1*units,c->radius2*units};
        item["material"]=c->GetMaterial();
        item["kind"]="capsule";
    } else if(auto* sphere=h.GetBlock<bhkSphereShape>(block)) {
        item["a"]=item["b"]={0,0,0};
        item["radius"]=sphere->radius*units;
        item["material"]=sphere->GetMaterial();
        item["kind"]="sphere";
    } else item["kind"]="unsupported";
    return item;
}
}
json read_bodies(NifFile& file,json& bumper) {
    auto& h=file.GetHeader();
    auto out=json::array();
    for (auto* node:file.GetNodes()) {
        auto* obj=h.GetBlock<bhkNiCollisionObject>(node->collisionRef.index);
        if (!obj) continue;
        auto* body=h.GetBlock<bhkRigidBody>(obj->bodyRef.index);
        if (!body) {
            if(auto* phantom=h.GetBlock<bhkSimpleShapePhantom>(obj->bodyRef.index))
                bumper={{"bone",node->name.get()},{"shape",leaf(h,phantom->shapeRef.index)}};
            continue;
        }
        auto root=body->shapeRef.index;
        auto* shape=h.GetBlock<bhkShape>(root);
        json row={{"kind",body->GetBlockName()},{"shapeKind",shape?shape->GetBlockName():"unknown"},
                  {"node",node->name.get()},{"nodeBlock",file.GetBlockID(node)},
                  {"body",obj->bodyRef.index},{"root",root},{"children",json::array()},{"shapes",json::array()}};
        if (auto* list=h.GetBlock<bhkListShape>(root)) {
            for(auto& child:list->subShapeRefs) {
                row["children"].push_back(child.index);
                row["shapes"].push_back(leaf(h,child.index));
            }
        } else row["shapes"].push_back(leaf(h,root));
        out.push_back(std::move(row));
    }
    return out;
}
}
