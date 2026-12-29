#pragma once
// This optional, test-only observer samples the stock PPB 3 input. Nothing
// in this header is part of the MorphBench application or an exported mod.
#include "TrackInfo.h"
#include <RE/H/hkbBehaviorGraph.h>
#include <RE/H/hkbRagdollDriver.h>
#include <SKSE/Trampoline.h>
#include <array>
#include <mutex>

namespace ppb_test {
using namespace autotest::plugin;
using Next = void(*)(RE::hkbRagdollDriver*, float, const void*, Output*);
inline Next next{};
inline const char* phase = "disabled";
inline constexpr const char* sceneBones[] = {"NPC COM [COM ]", "NPC Pelvis [Pelv]"};

struct Key {
    std::uint32_t id{}, handle{}, cell{};
    std::uint64_t epoch{};
    int count{};
    std::array<int, 15> indices{};
    bool operator==(const Key&) const = default;
};

struct Sample {
    std::uint64_t begin{}, end{};
    std::uint32_t before{}, after{};
    Master master{};
    Header header{};
    std::array<RE::hkQsTransform, 15> pose{};
    std::array<RE::NiTransform, 2> scene{};
    bool hasPose{}, hasScene{};
};
static_assert(sizeof(RE::hkQsTransform) == 48);

// Keep only value copies, never an SDK ActorView or an engine pointer.
// Epoch, frame and a sequence around the Havok traversal are separate checks.
struct Slot {
    Key key{};
    std::uint64_t generation{}, sequence{};
    bool active{};
    Sample last{};
};
inline Slot slots[2]{};
inline std::mutex gate;
inline std::atomic<bool> listening{};
inline std::uint64_t generation{};

inline void reset()
{
    std::scoped_lock lock(gate);
    listening.store(false);
    for (auto& s : slots) s = {};
}

struct Lease {
    int slot{-1};
    std::uint64_t generation{}, sequence{};
};

inline Lease arm(const ActorView& v, const Json& animation)
{
    const auto form = v.actor.GetFormID();
    if (!next || !animation.contains("bones") || animation.at("status") != "observed") return {};
    auto* file = v.actor.GetFile(0);
    const auto local = v.actor.GetLocalFormID();
    if (!file || _stricmp(file->fileName, "test_MorphbenchHumanColliders.esp") ||
        (local != 0x900 && local != 0x901)) return {};
    Key key{form, v.handle, v.cell.GetFormID(), v.epoch, animation.at("count").get<int>()};
    const auto& bones = animation.at("bones");
    if (bones.size() != key.indices.size()) return {};
    int i{};
    for (const auto& bone : bones) key.indices[i++] = bone.at("index").get<int>();
    int slot = static_cast<int>(local - 0x900);
    std::scoped_lock lock(gate);
    auto& s = slots[slot];
    if (s.key != key) s = Slot{key, ++generation};
    listening.store(true);
    return {slot, s.generation, s.sequence};
}

inline Lease begin(RE::hkbRagdollDriver* driver, Sample& sample, const Output* output)
{
    if (!listening.load() || !driver || !driver->character) return {};
    auto* character = driver->character;
    auto* behavior = character->behaviorGraph.get();
    if (!behavior || !behavior->userData) return {};
    // Same actor mapping as PPBHook.cpp::GetActorFromDriver. Cross-check
    // the embedded instance before accessing the holder.
    auto* graph = reinterpret_cast<RE::BShkbAnimationGraph*>(behavior->userData);
    if (&graph->characterInstance != character || character->ragdollDriver.get() != driver) return {};
    auto* actor = graph->holder;
    if (!actor) return {};
    const auto id = actor->GetFormID();
    const auto local = id & 0xffffffu;
    if (local != 0x900 && local != 0x901) return {};
    int index = static_cast<int>(local - 0x900);
    Key k;
    Lease lease;
    {
        std::scoped_lock lock(gate);
        auto& s = slots[index];
        if (!s.key.id || s.key.id != id) return {};
        k = s.key;
        lease = {index, s.generation, ++s.sequence};
        s.active = true;
    }
    sample.begin = MonotonicNs();
    sample.before = Frame();
    auto* cell = actor->GetParentCell();
    if (!cell || cell->GetFormID() != k.cell || actor->GetHandle().native_handle() != k.handle ||
        character->numPoseLocal != k.count) return lease;
    if (const auto* bytes = pose(output, k.count, sample.master, sample.header)) {
        for (std::size_t i = 0; i < k.indices.size(); ++i) {
            auto j = k.indices[i];
            if (!present(sample.header, j)) return lease;
            std::memcpy(&sample.pose[i], bytes + j * sizeof(RE::hkQsTransform), sizeof(RE::hkQsTransform));
        }
        sample.hasPose = true;
    }
    if (auto* root = actor->Get3D(false)) {
        for (std::size_t i = 0; i < sample.scene.size(); ++i) {
            auto* n = root->GetObjectByName(RE::BSFixedString(sceneBones[i]));
            if (!n) return lease;
            sample.scene[i] = n->world;
        }
        sample.hasScene = true;
    }
    return lease;
}

inline void collect(RE::hkbRagdollDriver* driver, float dt, const void* ctx, Output* out)
{
    Sample input{};
    Lease lease;
    try { lease = begin(driver, input, out); } catch (...) {}
    next(driver, dt, ctx, out);
    if (lease.slot < 0) return;
    input.after = Frame();
    input.end = MonotonicNs();
    std::scoped_lock lock(gate);
    auto& s = slots[lease.slot];
    if (lease.generation == s.generation && lease.sequence == s.sequence) {
        s.last = input;
        s.active = false;
    }
}

inline Json result(Lease lease, const Json& animation, const Json& window)
{
    Json out{{"source", "PPB.preDrive"}, {"status", phase}};
    if (lease.slot < 0) return out;
    Slot s;
    {
        std::scoped_lock lock(gate);
        s = slots[lease.slot];
    }
    out["sequence"] = s.sequence;
    out["generation"] = s.generation;
    if (!s.sequence) return out;
    if (s.generation != lease.generation || s.sequence != lease.sequence || s.active) {
        out["status"] = "crossed_drive";
        return out;
    }
    const auto& v = s.last;
    const auto& h = v.header;
    out.update({{"startNs", v.begin}, {"endNs", v.end}, {"frameBefore", v.before}, {"frameAfter", v.after},
                {"count", h.numData}, {"capacity", h.capacity}, {"size", h.elementSizeBytes},
                {"flags", static_cast<int>(h.flags)}, {"type", static_cast<int>(h.type)},
                {"offset", h.dataOffset}, {"fraction", h.onFraction}, {"bytes", v.master.numBytes},
                {"tracks", v.master.numTracks}, {"status", "incomplete"}});
    if (!v.before || v.before != v.after || !v.begin || v.begin >= v.end ||
        v.end > window.at("startNs").get<std::uint64_t>()) return out;
    if (v.hasScene) {
        for (std::size_t i = 0; i < v.scene.size(); ++i)
            out["nodes"][sceneBones[i]] = ActorHavok::NodeWorld(v.scene[i]);
    }
    if (!v.hasPose) return out;
    int i = 0;
    for (const auto& [name, bone] : animation.at("bones").items()) {
        const auto& p = v.pose[i++];
        alignas(16) float q[4];
        _mm_store_ps(q, p.rotation.vec.quad);
        out["pose"][name] = {{"index", bone.at("index")}, {"translation", ActorHavok::Vector(p.translation)},
                             {"xyzw", q}};
    }
    out["status"] = "observed";
    return out;
}

// PPB's documented SKSE drive chain (Hooks.cpp, InstallPreDriveHook).
// Accept only the stock VR runtime, PPBT build and PPB as the next link.
// Do not attempt to adapt to any unknown chain or an unmodified game call.
inline bool ppbHead(std::uintptr_t address)
{
    namespace win = REX::W32;
    auto* ppb = win::GetModuleHandleW(L"PPB.dll");
    if (!ppb) return false;
    auto page = [](const void* p, win::MEMORY_BASIC_INFORMATION& m) {
        return win::VirtualQuery(p, &m, sizeof(m)) == sizeof(m) && m.state == MEM_COMMIT &&
            (m.protect == PAGE_EXECUTE_READ || m.protect == PAGE_EXECUTE_READWRITE);
    };
    auto* link = reinterpret_cast<const std::byte*>(address);
    win::MEMORY_BASIC_INFORMATION m{};
    if (!page(link, m)) return false;
    if (m.allocationBase == ppb) return true;
    if (address - reinterpret_cast<std::uintptr_t>(m.baseAddress) + 14 > m.regionSize ||
        std::memcmp(link, "\xFF\x25\0\0\0\0", 6)) return false;
    const void* target{};
    std::memcpy(&target, link + 6, sizeof(target));
    return target && page(target, m) && m.allocationBase == ppb;
}

inline void install()
{
    if (next) return;
    phase = "unsupported_runtime";
    if (!REL::Module::IsVR() || REL::Module::get().version() != SKSE::RUNTIME_VR_1_4_15) return;
    phase = "unexpected_chain";
    const auto site = REL::Module::get().base() + 0xB266AB;
    const auto* call = reinterpret_cast<const std::byte*>(site);
    if (call[0] != std::byte{0xe8}) return;
    std::int32_t offset{};
    std::memcpy(&offset, call + 1, sizeof(offset));
    const auto previous = site + 5 + offset;
    if (!ppbHead(previous)) return;
    SKSE::AllocTrampoline(14);
    next = reinterpret_cast<Next>(previous);
    auto saved = SKSE::GetTrampoline().write_call<5>(site, &collect);
    next = reinterpret_cast<Next>(saved);
    phase = "armed";
}
}
