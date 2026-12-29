// PPB 3.0 / PPBT 1. Read observations in one SDK game-thread callback.
// The caller chooses a reference, never a file path, pointer, or API slot.
#include "ActorHavok.h"
#include "PpbTouchAPI.h"
#include <span>
#include <RE/H/hkAabb.h>
#include <RE/H/hkpListShape.h>
#include <RE/B/BSAnimationGraphManager.h>
#include <RE/B/BShkbAnimationGraph.h>
#include <RE/H/hkbCharacterSetup.h>
#include <RE/H/hkaSkeleton.h>
#include <RE/H/hkaBone.h>
#include <RE/H/hkQsTransform.h>

#if __has_include(<MorphBenchDriveTest.h>)
#include <MorphBenchDriveTest.h>
#endif
#if MORPHBENCH_PPB3_INPUT
#include "PreDrive.h"
#endif

namespace {
using namespace autotest::plugin;
using Api = PPBAPI::IPpbTouchInterface1;
struct Target {
    const char* bone;
    const char* role;
    int slot;
    bool left;
    int child = -1;  // Only a legacy list uses a numeric PPB address.
};
constexpr Target selected[]{
    {"NPC R Forearm [RLar]", "ForearmR", 1, false},
    {"NPC L Forearm [LLar]", "ForearmL", 1, true},
    {"NPC COM [COM ]", "HipR", 11, false},
    {"NPC COM [COM ]", "HipL", 11, false},
    {"NPC R Thigh [RThg]", "ThighUpperR", 8, false},
    {"NPC L Thigh [LThg]", "ThighUpperL", 8, true},
    {"NPC R UpperArm [RUar]", "UpperArmR", 2, false},
    {"NPC L UpperArm [LUar]", "UpperArmL", 2, true},
    {"NPC Spine [Spn0]", "WaistMain", 4, false},
    {"NPC Spine2 [Spn2]", "BackShoulderBlades", 6, false},
    {"NPC COM [COM ]", "PelvisWallFrontR", 11, false},
};
// PPB legacy_werewolf deliberately has no named roles. These are the actual
// NIF names, including a shared bracket tag on the two sides.
constexpr Target legacy[]{
    {"NPC R Foot [Lft ]", nullptr, 10, false, 0},
    {"NPC L Foot [Lft ]", nullptr, 10, true, 0},
    {"NPC R Foot [Lft ]", nullptr, 10, false, 1},
    {"NPC L Foot [Lft ]", nullptr, 10, true, 1},
    {"NPC R UpperArm [RUar]", nullptr, 2, false, 0},
    {"NPC L UpperArm [RUar]", nullptr, 2, true, 0},
};
Api* discover()
{
    PPBAPI::PpbMessage msg{};
    auto* bus = SKSE::GetMessagingInterface();
    if (bus) bus->Dispatch(msg.kGetTouchInterface, &msg, sizeof(msg), "PPB");
    return msg.GetApiFunction ? static_cast<Api*>(msg.GetApiFunction(1)) : nullptr;
}

// This SDK's hkStringPtr::data() applies a 32-bit complement to a 64-bit
// address. Clear the managed bit at pointer width, under the manager lock.
constexpr std::uintptr_t untag(std::uintptr_t p)
{
    return p & ~std::uintptr_t{static_cast<unsigned>(RE::hkStringPtr::kManaged)};
}
static_assert(untag(0x1234567887654321ULL) == 0x1234567887654320ULL);
static_assert(untag(0x1234567887654320ULL) == 0x1234567887654320ULL);
static_assert(!untag(0));
const char* boneName(const RE::hkStringPtr& name)
{
    std::uintptr_t stored{};
    static_assert(sizeof(stored) == sizeof(name));
    std::memcpy(&stored, &name, sizeof(stored));
    return reinterpret_cast<const char*>(untag(stored));
}

// poseLocal is a cache. It can already include ragdoll blending. Never
// relabel it as TRACK_POSE, which is only available during drive evaluation.
Json graphPose(RE::Actor& actor)
{
    RE::BSTSmartPointer<RE::BSAnimationGraphManager> manager;
    Json out{{"source", "poseLocal"}, {"status", "unavailable"}, {"before", Frame()}};
    if (!actor.GetAnimationGraphManager(manager) || !manager) return out;
    auto& data = manager->GetRuntimeData();
    RE::BSSpinLockGuard lock(data.updateLock);
    if (data.activeGraph >= manager->graphs.size()) return out;
    auto* graph = manager->graphs[data.activeGraph].get();
    if (!graph || graph->holder != &actor) return out;
    const auto& character = graph->characterInstance;
    const auto* skeleton = character.setup ? character.setup->animationSkeleton.get() : nullptr;
    if (!skeleton || !character.poseLocal) return out;
    const auto n = character.numPoseLocal;
    out["count"] = n;
    out["graph"] = data.activeGraph;
    if (n <= 0 || n > 1024 || skeleton->bones.size() != n ||
        skeleton->parentIndices.size() != n || skeleton->referencePose.size() != n) return out;
    static constexpr const char* wanted[]{
        "NPC COM [COM ]", "NPC Pelvis [Pelv]", "NPC L Thigh [LThg]", "NPC R Thigh [RThg]",
        "NPC Spine [Spn0]", "NPC Spine1 [Spn1]", "NPC Spine2 [Spn2]",
        "NPC R Clavicle [RClv]", "NPC L Clavicle [LClv]",
        "NPC R UpperArm [RUar]", "NPC L UpperArm [LUar]",
        "NPC R UpperarmTwist1 [RUt1]", "NPC L UpperarmTwist1 [LUt1]",
        "NPC R UpperarmTwist2 [RUt2]", "NPC L UpperarmTwist2 [LUt2]",
    };
    auto read = [](const RE::hkQsTransform& value) {
        alignas(16) float q[4];
        _mm_store_ps(q, value.rotation.vec.quad);
        return Json{{"translation", ActorHavok::Vector(value.translation)}, {"xyzw", q}};
    };
    auto& bones = out["bones"] = Json::object();
    for (int i = 0; i < n; ++i) {
        const auto& text = skeleton->bones[i].name;
        const auto* name = boneName(text);
        if (name && name != text.c_str()) out["sdkStringTruncated"] = true;
        if (!name) continue;
        if (std::none_of(std::begin(wanted), std::end(wanted),
                        [&](const char* w) { return !std::strcmp(name, w); })) continue;
        int parent = skeleton->parentIndices[i];
        if (bones.contains(name) || parent < -1 || parent >= i) return out;
        const auto* p = parent >= 0 ? boneName(skeleton->bones[parent].name) : "";
        if (!p) return out;
        bones[name] = Json{{"index", i}, {"parent", p},
                           {"pose", read(character.poseLocal[i])},
                           {"reference", read(skeleton->referencePose[i])}};
    }
    out["after"] = Frame();
    if (!bones.empty() && out["after"] == out["before"]) out["status"] = "observed";
    return out;
}

// For legacy nodes PPBT's exact tag lookup can miss a body found by
// CapFix's stem lookup. Mark any reconstruction. A separate check compares
// the predicted world bounds to the stock shape's own virtual GetAabbImpl.
Json point(const RE::hkTransform& xf, const RE::hkVector4& v, float scale)
{
    auto q = xf.translation.quad;
    const auto& r = xf.rotation;
    q = _mm_add_ps(q, _mm_mul_ps(r.col0.quad, _mm_shuffle_ps(v.quad, v.quad, 0x00)));
    q = _mm_add_ps(q, _mm_mul_ps(r.col1.quad, _mm_shuffle_ps(v.quad, v.quad, 0x55)));
    q = _mm_add_ps(q, _mm_mul_ps(r.col2.quad, _mm_shuffle_ps(v.quad, v.quad, 0xAA)));
    alignas(16) float out[4];
    _mm_store_ps(out, _mm_mul_ps(q, _mm_set1_ps(scale)));
    return Json::array({out[0], out[1], out[2]});
}

struct Probe {
#if MORPHBENCH_PPB3_INPUT
    static void Reset() { ppb_test::reset(); }
    static void OnMessage(Message& msg)
    {
        if (msg.type != SKSE::MessagingInterface::kDataLoaded) return;
        // Run after every listener has completed kDataLoaded, before arming.
        if (auto* tasks = SKSE::GetTaskInterface()) tasks->AddTask([] {
            auto* api = discover();
            if (api && api->GetBuildNumber() == 20112) ppb_test::install();
        });
    }
#endif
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
        if (auto* file = base->GetFile(0)) {
            out["basePlugin"] = file->fileName;
            out["baseLocalId"] = base->GetLocalFormID();
        }
        out["build"] = build;
        out["driven"] = api->IsDriven(id);
        out["ready"] = false;
        if (build != 20112) return "unsupported_ppbt_build";
        if (!api->IsAdultActor(id)) return "expected_adult_witness";
        char path[512]{};
        api->GetSkeleton(id, path, sizeof(path));
        out["skeleton"] = path;
        const auto* race = view.actor.GetRace();
        const bool beast = race && race->GetFormID() == 0x000CDD84;
        const auto targets = beast ? std::span<const Target>(legacy) : std::span<const Target>(selected);
        out["race"] = race ? race->GetFormID() : 0;
        auto& nodes = out["nodes"] = Json::object();
        auto& rows = out["capsules"] = Json::array();
        const float scale = RE::bhkWorld::GetWorldScaleInverse();
        if (!std::isfinite(scale) || scale <= 0) return "world_scale";
        out["unitsPerMetre"] = scale;
        // Lock order is deliberately disjoint from the animation graph.
        if (!beast) out["animation"] = graphPose(view.actor);
#if MORPHBENCH_PPB3_INPUT
        auto lease = beast ? ppb_test::Lease{} : ppb_test::arm(view, out["animation"]);
#endif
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
        for (const auto& t : targets) {
            auto* node = lookup(t.bone);
            bool left = t.left;
            const int idx = t.role ? api->ChildOfRole(id, t.slot, t.role, &left) : t.child;
            const int count = api->ChildCount(id, t.slot);
            auto& row = rows.emplace_back(Json{{"node", t.bone}, {"role", t.role ? Json(t.role) : Json(nullptr)}, {"slot", t.slot},
                {"left", left}, {"index", idx}, {"bound", count}, {"ok", false}});
            if (!node || left != t.left || idx < 0 || (t.role && idx >= count)) continue;
            auto* name = api->CapsuleRole(id, t.slot, left, idx);
            if (t.role ? (!name || std::strcmp(name, t.role) != 0) : name != nullptr) continue;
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
            const auto& xf = body->motion.motionState.transform;
            row["body"] = ActorHavok::BodyWorld(xf, scale);
            RE::hkAabb bounds{};
            cap->GetAabbImpl(xf, 0.f, bounds);
            row["bounds"] = Json{{"min", ActorHavok::Vector(bounds.min, scale)},
                                  {"max", ActorHavok::Vector(bounds.max, scale)}};
            float a[3]{}, b[3]{}, radius{};
            const bool ask = idx < count || (idx == 0 && count == 0);
            if (ask && api->ReadCapsule(id, t.slot, t.left, idx, a, b, &radius)) {
                row["worldSource"] = "PPBT";
                row["a"] = a;
                row["b"] = b;
                row["radius"] = radius;
            } else if (!t.role) {
                row["worldSource"] = "Havok";
                row["ppbtFailure"] = ask ? "no_reading" : "outside_reported_bound";
                row["a"] = point(xf, cap->vertexA, scale);
                row["b"] = point(xf, cap->vertexB, scale);
                row["radius"] = cap->radius * scale;
            } else {
                continue;
            }
            row["ok"] = true;
            ++valid;
        }
        out["window"] = ActorHavok::PoseWindow(before, boundary(), true);
        out["ready"] = valid == targets.size();
#if MORPHBENCH_PPB3_INPUT
        if (!beast) out["drive"] = ppb_test::result(lease, out["animation"], out["window"]);
#endif
        return nullptr;
    }
};
}
AUTOTEST_PLUGIN(Probe)
