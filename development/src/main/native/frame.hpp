#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>

namespace mb::frame {
using Vec = std::array<double,3>;
using Matrix = std::array<std::array<double,4>,4>;
inline double dot(const Vec& a,const Vec& b) {
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
}
inline Vec cross(const Vec& a,const Vec& b) {
    return {a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};
}
inline Vec column(const Matrix& m,size_t i) { return {m[0][i],m[1][i],m[2][i]}; }
inline double scale(const Matrix& m) {
    for (auto& row:m) for (double x:row)
        if (!std::isfinite(x)) throw std::invalid_argument("nonfinite frame");
    if (m[3]!=std::array<double,4>{0,0,0,1}) throw std::invalid_argument("non-affine frame");
    auto a=column(m,0),b=column(m,1),c=column(m,2);
    auto x=std::sqrt(dot(a,a)),y=std::sqrt(dot(b,b)),z=std::sqrt(dot(c,c));
    auto hi=std::max({x,y,z}),lo=std::min({x,y,z});
    double d=dot(a,cross(b,c));
    if (!(lo>0 && std::isfinite(hi) && std::isfinite(d) && d>0 && hi-lo<=1e-6*hi &&
          std::abs(dot(a,b))<=1e-6*x*y && std::abs(dot(a,c))<=1e-6*x*z && std::abs(dot(b,c))<=1e-6*y*z))
        throw std::invalid_argument("unsupported node frame");
    return x;
}
inline Vec transform(const Matrix& m,const Vec& v,bool position=true) {
    Vec result;
    for (int i=0;i<3;++i) {
        const auto& row=m[i];
        result[i]=(position?row[3]:0)+(row[0]*v[0]+row[1]*v[1]+row[2]*v[2]);
        if (!std::isfinite(result[i])) throw std::overflow_error("world coordinate overflow");
    }
    return result;
}
}
