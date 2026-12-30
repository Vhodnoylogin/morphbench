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
inline double scale(const Matrix& m,double tolerance=1e-6) {
    for (auto& row:m) for (double x:row)
        if (!std::isfinite(x)) throw std::invalid_argument("nonfinite frame");
    if (m[3]!=std::array<double,4>{0,0,0,1}) throw std::invalid_argument("non-affine frame");
    auto a=column(m,0),b=column(m,1),c=column(m,2);
    auto x=std::sqrt(dot(a,a)),y=std::sqrt(dot(b,b)),z=std::sqrt(dot(c,c));
    auto hi=std::max({x,y,z}),lo=std::min({x,y,z});
    double d=dot(a,cross(b,c));
    if (!(lo>0 && std::isfinite(hi) && std::isfinite(d) && d>0 && hi-lo<=tolerance*hi &&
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

inline Matrix compose(const Matrix& a,const Matrix& b) {
    Matrix result{};
    for (int i=0;i<4;++i) for (int j=0;j<4;++j) {
        for (int k=0;k<4;++k) result[i][j]+=a[i][k]*b[k][j];
        if (!std::isfinite(result[i][j])) throw std::overflow_error("frame overflow");
    }
    return result;
}
inline Matrix relative(const Matrix& node,const Matrix& joint) {
    scale(node);
    Matrix out{};
    out[3][3]=1;
    for (int i=0;i<3;++i) {
        auto v=cross(column(node,(i+1)%3),column(node,(i+2)%3));
        double det=dot(column(node,i),v);
        for (double& component:v) component/=det;
        for (int j=0;j<4;++j) {
            auto p=column(joint,j);
            if(j==3) for(int k=0;k<3;++k) p[k]-=node[k][3];
            out[i][j]=dot(v,p);
        }
    }
    scale(out);
    return out;
}
inline Matrix rigid(Matrix m) {
    scale(m);
    for (int j=0;j<3;++j) {
        auto axis=column(m,j);
        double length=std::sqrt(dot(axis,axis));
        for(int i=0;i<3;++i) m[i][j]/=length;
    }
    return m;
}
}
