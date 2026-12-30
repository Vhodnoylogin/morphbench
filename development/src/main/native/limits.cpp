#include "physics_frames.hpp"
#include "frame.hpp"
#include <numbers>

namespace mb {
using nlohmann::json;
using namespace frame;

json envelope(const json& request,const Matrix& rest) {
    json result={{"origin",column(rest,3)},{"lines",json::array()}};
    auto line=[&](const char* kind,int i,Vec a,Vec b) {
        result["lines"].push_back({{"kind",kind},{"axis",std::string(1,"xyz"[i])},{"a",a},{"b",b}});
    };
    for (std::string kind:{"linear","angular"}) {
        auto low=kind+"LowerLimit",high=kind+"UpperLimit";
        if(!request.contains(low) || !request.contains(high)) continue;
        for (auto& key:{low,high}) {
            auto& v=request.at(key);
            if(!v.is_array() || v.size()!=3) throw std::invalid_argument("expected XYZ limits");
            for(auto& x:v) if (!x.is_number() || std::abs(x.get<double>())>std::numeric_limits<float>::max())
                throw std::invalid_argument("invalid FSMP limit");
        }
        auto lo=request.at(low).get<std::array<float,3>>();
        auto hi=request.at(high).get<std::array<float,3>>();
        bool bounded=true;
        for (int i=0;i<3;++i) {
            double a=lo[i],b=hi[i];
            result[kind].push_back({{"axis",std::string(1,"xyz"[i])},{"lower",a},{"upper",b},
                                {"status",a>b?"unconstrained":a==b?"locked":"limited"}});
            if(a>b) { bounded=false; continue; }
            if(kind=="linear") {
                Vec x{},y{};
                x[i]=a;y[i]=b;
                line("linear_axis",i,transform(rest,x),transform(rest,y));
            } else if(b-a<=2*std::numbers::pi) {
                Vec previous{};
                for(int step=0;step<=24;++step) {
                    double angle=a+(b-a)*step/24;
                    Vec p{};
                    p[(i+1)%3]=std::cos(angle);
                    p[(i+2)%3]=std::sin(angle);
                    auto current=transform(rest,p);
                    if(step) line("angular_glyph",i,previous,current);
                    previous=current;
                }
            } else result["angular_revolution"]=true;
        }
        if(kind=="linear" && bounded) {
            std::array<Vec,8> corners;
            for(int j=0;j<8;++j) {
                Vec v;
                for(int k=0;k<3;++k) v[k]=(j&(4>>k))?hi[k]:lo[k];
                corners[j]=transform(rest,v);
            }
            for(int j=0;j<8;++j) for(int k=0;k<3;++k)
                if(!(j&(4>>k))) line("linear_box",k,corners[j],corners[j|(4>>k)]);
        }
    }
    return result;
}
}
