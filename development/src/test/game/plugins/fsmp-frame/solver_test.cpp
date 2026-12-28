// Reproduce the RF11/RF12 link with one RF22 contact per substep, and a separate P1 joint.
// Inputs are in Skyrim game units, relative to the original RF11 centre.
// The observed RF12 centre is reserved for the final check.
#include <btBulletDynamicsCommon.h>
#include <BulletDynamics/ConstraintSolver/btGeneric6DofSpring2Constraint.h>

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace {
using V = btVector3;

struct Pose {
    V origin;
    V x, y, z; // rows

    btTransform transform() const {
        return btTransform(btMatrix3x3(x.x(), x.y(), x.z(), y.x(), y.y(), y.z(), z.x(), z.y(), z.z()), origin);
    }
};

struct Body {
    Pose pose;
    V velocity, angular;
};

struct Contact {
    V onFinger, onReceiver, normalOnReceiver;
    float distance;
};

struct Example {
    const char* edition;
    float dt, scale, mass, inertia;
    Pose frameA, frameB;
    Body base, receiver, finger;
    int steps;
    Contact contacts[2];
    V observed;
};

// 20261226-005315-65d4fc, sample 9. Frame offsets from 20261226-020623-2a8300.
const Example se{
    "SE", 0.0169999991f, 1.02999973f, 0.0600999296f, 0.115927234f,
    {{0, 1.96456858e-06f, 1.94952786f},
     {1, -8.20236536e-08f, -1.69703426e-07f},
     {3.62031365e-08f, 0.967168748f, -0.254134983f},
     {1.84976926e-07f, 0.254134983f, 0.967168748f}},
    {{0, 0, 0},
     {1, 0, 0},
     {0, 1, 0},
     {0, 0, 1}},
    // RF11
    {{{0, 0, 0},
      {-0.711995244f, -0.664899945f, 0.225767255f},
      {-0.646890759f, 0.496042013f, -0.579201818f},
      {0.273121208f, -0.558435678f, -0.783297062f}},
     {-0.54572612f, 3.73391557f, 1.09145224f}, {0.0724720433f, 0.0843076184f, 0.0289771277f}},
    // RF12
    {{{-0.744293213f, -1.22436523f, -0.968261719f},
      {-0.820557117f, -0.514695585f, 0.24854514f},
      {-0.444875419f, 0.302116811f, -0.843096256f},
      {0.358848244f, -0.802380204f, -0.476879478f}},
     {0.6502105f, 3.00334525f, -0.496484816f}, {-1.46758866f, 0.547093868f, -0.852489591f}},
    // RF22
    {{{2.22424316f, -0.7109375f, -2.75537109f},
      {-0.844299555f, -0.516897142f, 0.141334891f},
      {-0.476105273f, 0.602529824f, -0.640532255f},
      {0.245930791f, -0.608091354f, -0.754813075f}},
     {-0.811408579f, 4.16475201f, 0.832950413f}, {0.148717821f, 0.104317188f, -0.000232800885f}},
    1, {
        {{0.795257568f, -0.963378906f, -1.88818359f},
         {1.13024902f, -0.998535156f, -2.11279297f},
         {0.829510808f, -0.0401910432f, -0.557042718f}, -0.218436703f},
    },
    {-0.773468018f, -1.14477539f, -0.969726562f}
};

// 20261225-143003-cf2f66, sample 9. Frame offsets from 20261226-020032-8655d0.
const Example vr{
    "VR", 0.0293333326f, 0.999999762f, 0.054999955f, 0.0999998599f,
    {{0.0449218638f, 0.00341796782f, 1.37158179f},
     {0.999953628f, 0.00596239837f, 0.00756602176f},
     {-0.00394192245f, 0.969925523f, -0.243370041f},
     {-0.00878954679f, 0.243328914f, 0.969904006f}},
    {{0, 0, 0},
     {1, 0, 0},
     {0, 1, 0},
     {0, 0, 1}},
    // RF11
    {{{0, 0, 0},
      {0.771981537f, -0.36342448f, 0.521504641f},
      {-0.571597934f, -0.755803227f, 0.319432616f},
      {0.278065264f, -0.544687092f, -0.79119885f}},
     {0.782359779f, 0.399502873f, 0.299627155f}, {0.00720452797f, -0.00155002531f, 0.0324660316f}},
    // RF12
    {{{0.895019531f, -0.70703125f, -0.48828125f},
      {0.64586401f, -0.216056317f, 0.732242644f},
      {-0.55304569f, -0.793602347f, 0.253644735f},
      {0.526308f, -0.568783641f, -0.632048249f}},
     {-0.333839118f, 0.753100455f, -0.422675073f}, {-0.203405321f, 0.0284077525f, 0.228337407f}},
    // RF22
    {{{0.130371094f, 2.06445312f, -2.77880859f},
      {0.625546932f, -0.542455018f, 0.560743749f},
      {-0.73792094f, -0.644726038f, 0.199501574f},
      {0.253305495f, -0.538582146f, -0.803595304f}},
     {0.549316466f, 0.266335249f, 0.199751437f}, {-0.0682231188f, 0.0800891817f, -0.00385264517f}},
    2, {
        {{0.669921875f, 0.794921875f, -1.92236328f},
         {0.617675781f, 0.931640625f, -2.07519531f},
         {-0.336468548f, 0.635195792f, -0.695208848f}, -0.128360093f},
        {{0.752929688f, 0.931640625f, -1.79394531f},
         {0.736816406f, 1.09765625f, -1.94824219f},
         {-0.202560425f, 0.737312853f, -0.644468009f}, -0.12658456f},
    },
    {0.925292969f, -0.697265625f, -0.489257812f}
};

enum class Mode { measured, withoutContact, withoutContactCorrection };

struct Result {
    float error, excess;
};

void place(btRigidBody& body, int index, const Body& source) {
    body.setCollisionFlags(index == 1 ? 0 : btCollisionObject::CF_KINEMATIC_OBJECT);
    body.setActivationState(DISABLE_DEACTIVATION);
    body.setWorldTransform(source.pose.transform());
    body.setInterpolationWorldTransform(source.pose.transform());
    body.setLinearVelocity(source.velocity);
    body.setAngularVelocity(source.angular);
    body.updateInertiaTensor();
    body.setCompanionId(-1);
    body.setWorldArrayIndex(index);
}

btContactSolverInfo settings(Mode mode) {
    btContactSolverInfo info;
    info.m_friction = 0;
    info.m_splitImpulse = true;
    info.m_splitImpulsePenetrationThreshold = -.01f;
    info.m_erp2 = mode == Mode::withoutContactCorrection ? 0 : .15f;
    info.m_globalCfm = .001f;
    info.m_restitutionVelocityThreshold = .2f;
    info.m_solverMode = SOLVER_SIMD;
    info.m_leastSquaresResidualThreshold = .0001f;
    info.m_numIterations = 16;
    info.m_erp = .2f;
    return info;
}

void spring(btGeneric6DofSpring2Constraint& link, int i, float k, float damping) {
    link.setStiffness(i, k, true);
    link.setDamping(i, damping, true);
    link.setEquilibriumPoint(i, 0);
    link.enableSpring(i, true);
    if (i < 3) {
        link.setParam(BT_CONSTRAINT_STOP_ERP, .2f, i);
        link.setParam(BT_CONSTRAINT_STOP_CFM, 0, i);
        link.setParam(BT_CONSTRAINT_ERP, .9f, i);
        link.setParam(BT_CONSTRAINT_CFM, 0, i);
    }
}

template <std::size_t N>
void advance(btCollisionObject* (&all)[N], btRigidBody& live, float h) {
    for (auto object : all) {
        auto& body = *static_cast<btRigidBody*>(object);
        btTransform next;
        btTransformUtil::integrateTransform(body.getWorldTransform(), body.getLinearVelocity(),
                                            body.getAngularVelocity(), h, next);
        if (object == &live) live.proceedToTransform(next);
        else body.setWorldTransform(next);
    }
}

Result replay(const Example& e, Mode mode) {
    btEmptyShape empty;
    btSphereShape shape(.98f * e.scale);
    btRigidBody base(0, nullptr, &empty), finger(0, nullptr, &shape);
    btRigidBody live(e.mass, nullptr, &shape, V(e.inertia, e.inertia, e.inertia));
    btCollisionObject* all[] = { &base, &live, &finger };
    place(base, 0, e.base);
    place(live, 1, e.receiver);
    place(finger, 2, e.finger);
    live.setGravity(V(0, 0, -9.8f / .01425f * .05f));
    live.applyGravity();
    live.setDamping(.45f, .45f);

    const auto a = e.frameA.transform(), b = e.frameB.transform();
    btGeneric6DofSpring2Constraint link(base, live, a, b, RO_XYZ);
    const float limit = .28f * e.scale;
    const V linear(limit, limit, limit), angular(.12f, .12f, .12f);
    link.setLinearLowerLimit(-linear);
    link.setLinearUpperLimit(linear);
    link.setAngularLowerLimit(-angular);
    link.setAngularUpperLimit(angular);
    for (int i = 0; i < 6; ++i) {
        const float k = i < 3 ? e.scale * e.scale * e.scale : .5f * std::pow(e.scale, 5.f);
        spring(link, i, k, .45f);
    }

    auto info = settings(mode);
    btSequentialImpulseConstraintSolver solver;
    solver.prepareSolve(3, 1);
    for (int s = 0; s < e.steps; ++s) {
        const auto h = btMin(e.dt - s / 60.f, 1.f / 60.f);
        if (!(h > 0)) throw std::runtime_error("Bad substep");
        info.m_timeStep = h;
        live.applyDamping(h);
        btPersistentManifold manifold(&finger, &live, 0, .02f, 1.e18f);
        if (mode != Mode::withoutContact) {
            const auto& p = e.contacts[s];
            btManifoldPoint pt(finger.getWorldTransform().invXform(p.onFinger),
                               live.getWorldTransform().invXform(p.onReceiver),
                               p.normalOnReceiver, p.distance);
            pt.m_positionWorldOnA = p.onFinger;
            pt.m_positionWorldOnB = p.onReceiver;
            pt.m_combinedFriction = .25f;
            pt.m_combinedRestitution = 0;
            pt.m_combinedRollingFriction = 0;
            manifold.addManifoldPoint(pt);
        }
        btPersistentManifold* pair = &manifold;
        btTypedConstraint* constraint = &link;
        solver.solveGroup(all, 3, &pair, manifold.getNumContacts() != 0,
                          &constraint, 1, info, nullptr, nullptr);
        advance(all, live, h);
    }
    solver.allSolved(info, nullptr);
    const V local = (base.getWorldTransform() * a).invXform((live.getWorldTransform() * b).getOrigin());
    const auto maxAxis = std::max({btFabs(local.x()), btFabs(local.y()), btFabs(local.z())});
    return {live.getWorldTransform().getOrigin().distance(e.observed), std::max(0.f, maxAxis - limit)};
}

// SE 20261228-022147-b8c216, PostStep 143. Isolated right P1 link, no contacts.
// PreStep inputs only. Both local frames come from MorphBench 0.11.0 + XML COM.
// PostStep origin and displacement are reserved as independent acceptance data.
Result replayP1(float gravityFactor, bool withCentre) {
    const Body parent{
        {{-2536.48022f, 1518.24658f, 7063.11377f},
         {-.346880078f, .543256521f, .764556408f},
         {-.932461321f, -.28748858f, -.218783289f},
         {.100945726f, -.788810909f, .606289744f}},
        {2.72663999f, -3.4735651f, 10.9355659f}, {-.00458628545f, -.126708776f, .0865038335f}};
    const Body moving{
        {{-2533.64136f, 1517.06372f, 7053.72754f},
         {-.346779227f, .542381048f, .765223503f},
         {-.932503223f, -.287136436f, -.219067186f},
         {.100905687f, -.789541245f, .605345011f}},
        {3.93543959f, -3.87045121f, 12.4141655f}, {-.00468373206f, -.126571402f, .0779541358f}};
    const Pose pivot{{0, 0, 0},
                     {.992817521f, .0574035545f, .104967621f},
                     {.0574035545f, .541221328f, -.838918533f},
                     {-.104967621f, .838918533f, .534038849f}};
    const V centre(-2.63282709e-6f, 1.32919884f, 1.49439991f);
    const auto a = pivot.transform();
    auto b = a;
    b.setOrigin(V(0, -1, 0) - (withCentre ? centre : V(0, 0, 0)));

    btEmptyShape empty;
    btRigidBody base(0, nullptr, &empty), live(.05f, nullptr, &empty, V(.100f, .107f, .108f));
    btCollisionObject* all[] = {&base, &live};
    place(base, 0, parent);
    place(live, 1, moving);
    live.setGravity(V(0, 0, -9.8f / .01425f * gravityFactor));
    live.applyGravity();
    live.setDamping(.4f, .4f);
    btGeneric6DofSpring2Constraint link(base, live, a, b, RO_XYZ);
    link.setLinearLowerLimit(V(-.18f, -.18f, -10.f));
    link.setLinearUpperLimit(V(.18f, .18f, .7f));
    link.setAngularLowerLimit(V(0, 0, 0));
    link.setAngularUpperLimit(V(0, 0, 0));
    const float k[] = {18, 20, 4.1f, 72, 72, 72};
    for (int i = 0; i < 6; ++i)
        spring(link, i, k[i], i == 2 ? .8f : .65f);

    auto info = settings(Mode::measured);
    info.m_timeStep = 1.f / 60.f;
    live.applyDamping(info.m_timeStep);
    btSequentialImpulseConstraintSolver solver;
    solver.prepareSolve(2, 0);
    btTypedConstraint* constraint = &link;
    solver.solveGroup(all, 2, nullptr, 0, &constraint, 1, info, nullptr, nullptr);
    advance(all, live, info.m_timeStep);
    solver.allSolved(info, nullptr);

    const V observed(-2533.57666f, 1517.00366f, 7053.93066f);
    const V local = (base.getWorldTransform() * a).invXform((live.getWorldTransform() * b).getOrigin());
    return {live.getWorldTransform().getOrigin().distance(observed), -local.y() - .18f};
}
} // namespace

int main() {
    bool ok = true;
    for (const Example* e : {&se, &vr}) {
        const auto measured = replay(*e, Mode::measured);
        const auto removed = replay(*e, Mode::withoutContact);
        const auto uncorrected = replay(*e, Mode::withoutContactCorrection);
        std::cout << std::setprecision(7) << e->edition << " error " << measured.error
                  << " GU, axis excess " << measured.excess << " GU, without contact "
                  << removed.error << " GU error, without penetration correction "
                  << uncorrected.error << " GU error\n";
        // A single step retains the displacement accumulated during earlier contacts.
        ok &= measured.error < .002f && measured.excess > .5f
            && removed.error > .1f && removed.excess < measured.excess
            && uncorrected.error > .02f;
    }
    const auto p1 = replayP1(1, true);
    const auto weightless = replayP1(0, true);
    const auto unshifted = replayP1(1, false);
    std::cout << "SE P1 error " << p1.error << " GU, Y excess " << p1.excess << " GU, without gravity "
              << weightless.error << " GU error, without COM " << unshifted.error << " GU error\n";
    ok &= p1.error < .001f && std::abs(p1.excess - .08926423f) < .001f
        && weightless.error > .1f && unshifted.error > .2f;
    return ok ? 0 : 1;
}
