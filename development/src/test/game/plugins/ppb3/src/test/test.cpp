#include <cstdint>
#include "../main/TrackInfo.h"
#include <limits>

int main()
{
    using namespace ppb_test;
    Master layout{160, 3};
    Header good{2, 2, 64, 48, 1.0f, {}, Output::TrackType::kQsTransform};
    if (!dense(layout, good, 2) || dense(layout, good, 1)) return 1;
    if (dense({159, 3}, good, 2) || dense({160, 4}, good, 2) || dense({160, -2}, good, 2)) return 2;
    Header reduced = good;
    reduced.numData = 1;
    if (!dense(layout, reduced, 2) || !present(reduced, 0) || present(reduced, 1) || present(reduced, -1)) return 4;
    reduced.numData = 0;
    if (dense(layout, reduced, 2)) return 5;
    auto rejects = [&](auto member, auto value) {
        auto test = good;
        test.*member = value;
        return !dense(layout, test, 2);
    };
    return rejects(&Header::capacity, 1) && rejects(&Header::numData, -1) &&
        rejects(&Header::dataOffset, -16) && rejects(&Header::dataOffset, 48) &&
        rejects(&Header::elementSizeBytes, 16) && rejects(&Header::onFraction, 0.f) &&
        rejects(&Header::flags, Output::TrackFlag::kSparse) &&
        rejects(&Header::type, Output::TrackType::kReal) &&
        rejects(&Header::onFraction, std::numeric_limits<float>::quiet_NaN()) ? 0 : 3;
}
