// PPB 3.0 / PPBT 1. Read observations in one SDK game-thread callback.
// The caller chooses a reference, never a file path, pointer, or API slot.
#include "ActorHavok.h"
#include "PpbTouchAPI.h"
#include <RE/H/hkpListShape.h>

namespace {
using namespace autotest::plugin;
using Api = PPBAPI::IPpbTouchInterface1;
struct Target {
    const char* bone;
    const char* role;
    int slot;
    bool left;
};
constexpr Target selected[]{
    {"NPC R Forearm [RLar]", "ForearmR", 1, false},
    {"NPC L Forearm [LLar]", "ForearmL", 1, true},
    {"NPC COM [COM ]", "HipR", 11, false},
    {"NPC COM [COM ]", "HipL", 11, false},
    {"NPC R Thigh [RThg]", "ThighUpperR", 8, false},
    {"NPC L Thigh [LThg]", "ThighUpperL", 8, true},
};
Api* discover()
{
    PPBAPI::PpbMessage msg{};
    auto* bus = SKSE::GetMessagingInterface();
    if (bus) bus->Dispatch(msg.kGetTouchInterface, &msg, sizeof(msg), "PPB");
    return msg.GetApiFunction ? static_cast<Api*>(msg.GetApiFunction(1)) : nullptr;
}

struct Probe {
    static const char* Read(Json& out, const ActorView& view)
    {
        auto* base = view.actor.GetActorBase();
        auto* wrapper = view.cell.GetbhkWorld();
        if (!base || !wrapper) return "missing_actor_or_world";
        static auto* api = discover();
        if (!api) return "no_ppbt";
        const auto build = api->GetBuildNumber();
        const auto id = view.actor.GetFormID();
        out["base"] = base->GetFormID();
        out["build"] = build;
        out["driven"] = api->IsDriven(id);
        out["ready"] = false;
        if (build != 20112) return "unsupported_ppbt_build";
        if (!api->IsAdultActor(id)) return "expected_adult_witness";
        char path[512]{};
        api->GetSkeleton(id, path, sizeof(path));
        out["skeleton"] = path;
        auto& nodes = out["nodes"] = Json::object();
        auto& rows = out["capsules"] = Json::array();
        const float scale = RE::bhkWorld::GetWorldScaleInverse();
        if (!std::isfinite(scale) || scale <= 0) return "world_scale";
        out["unitsPerMetre"] = scale;
        RE::BSReadLockGuard lock(wrapper->worldLock);
        auto* world = wrapper->GetWorld1();
        if (!world) return "missing_world";
        auto boundary = [&] {
            return ActorHavok::Boundary{MonotonicNs(), Frame(), view.actor.AsActorState()->GetKnockState()};
        };
        const auto before = boundary();
        auto lookup = [&](const char* key) {
            auto* obj = view.root.GetObjectByName(RE::BSFixedString(key));
            if (obj) nodes[key] = ActorHavok::NodeWorld(obj->world);
            return obj;
        };
        lookup("NPC Pelvis [Pelv]");
        lookup("NPC Spine [Spn0]");
        lookup("NPC Spine1 [Spn1]");
        lookup("NPC Spine2 [Spn2]");
        int valid = 0;
        for (const auto& t : selected) {
            auto* node = lookup(t.bone);
            bool left = false;
            const int idx = api->ChildOfRole(id, t.slot, t.role, &left);
            const int count = api->ChildCount(id, t.slot);
            auto& row = rows.emplace_back(Json{{"node", t.bone}, {"role", t.role}, {"slot", t.slot},
                {"left", left}, {"index", idx}, {"bound", count}, {"ok", false}});
            if (!node || left != t.left || idx < 0 || idx >= count) continue;
            auto* name = api->CapsuleRole(id, t.slot, left, idx);
            if (!name || std::strcmp(name, t.role) != 0) continue;
            auto* col = node->collisionObject ? skyrim_cast<RE::bhkCollisionObject*>(node->collisionObject.get()) : nullptr;
            auto* rb = col && col->body ? skyrim_cast<RE::bhkRigidBody*>(col->body.get()) : nullptr;
            auto* body = rb ? static_cast<RE::hkpRigidBody*>(rb->referencedObject.get()) : nullptr;
            if (!body || (body->world && body->world != world)) continue;
            const auto* shape = body->collidable.shape;
            if (!shape || shape->type != RE::hkpShapeType::kList) continue;
            const auto& info = static_cast<const RE::hkpListShape*>(shape)->childInfo;
            row["listSize"] = info.size();
            if (idx >= info.size() || !info[idx].shape || info[idx].shape->type != RE::hkpShapeType::kCapsule) continue;
            const auto* cap = static_cast<const RE::hkpCapsuleShape*>(info[idx].shape);
            row["membership"] = body->world ? "cell_world" : "detached";
            row["localA"] = ActorHavok::Vector(cap->vertexA, scale);
            row["localB"] = ActorHavok::Vector(cap->vertexB, scale);
            row["localRadius"] = cap->radius * scale;
            if (!body->world) continue;
            row["uid"] = body->uid;
            row["body"] = ActorHavok::BodyWorld(body->motion.motionState.transform, scale);
            float a[3]{}, b[3]{}, radius{};
            if (!api->ReadCapsule(id, t.slot, t.left, idx, a, b, &radius)) continue;
            row["a"] = a;
            row["b"] = b;
            row["radius"] = radius;
            row["ok"] = true;
            ++valid;
        }
        out["window"] = ActorHavok::PoseWindow(before, boundary(), true);
        out["ready"] = valid == std::size(selected);
        return nullptr;
    }
};
}
AUTOTEST_PLUGIN(Probe)
