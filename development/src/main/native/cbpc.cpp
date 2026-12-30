#include "cbpc.hpp"
#include <algorithm>
#include <charconv>
#include <cmath>
#include <map>
#include <stdexcept>

namespace mb::cbpc {
namespace {
using View=std::string_view;
View trim(View s) {
    constexpr View ws=" \t\r\n\v\f";
    auto first=s.find_first_not_of(ws);
    return first==View::npos ? View{} : s.substr(first,s.find_last_not_of(ws)-first+1);
}
std::string lower(View s) {
    std::string result(s);
    for (char& c:result) if (c>='A' && c<='Z') c+='a'-'A';
    return result;
}
bool role(View s) { return s=="affectednodes" || s=="collidernodes" || s=="playernodes"; }
bool numeric(View& s,double& x) {
    if (s.empty()) return false;
    if (s.front()=='+') {
        s.remove_prefix(1);
        if (s.empty() || s.front()=='-') return false;
    }
    auto end=s.data()+s.size();
    auto [p,err]=std::from_chars(s.data(),end,x);
    if (err!=std::errc() || !std::isfinite(x) || std::abs(x)>std::numeric_limits<float>::max()) return false;
    s=View(p,static_cast<size_t>(end-p));
    return true;
}
bool consume(View& s,char c) {
    if (!s.starts_with(c)) return false;
    s=trim(s.substr(1));
    return true;
}
bool shape(View s,const char* base,Contact& out) {
    for (int side=0;side<2;++side) {
        size_t count=0;
        do {
            if (++count>2) return false;
            for (int axis=0;axis<4;++axis) {
                if (axis && !consume(s,',')) return false;
                double x;
                const auto start=s.data();
                if (!numeric(s,x)) return false;
                out.components.push_back({size_t(start-base),size_t(s.data()-start),float(x)});
                s=trim(s);
            }
        } while (consume(s,'&'));
        if (side && count!=out.ends) return false;
        out.ends=count;
        if (s.empty()) return true;
        if (!consume(s,'|')) return false;
    }
    return false;
}
View header(View line,bool& scaled) {
    auto end=line.rfind(']');
    if (end==View::npos || end<2) return {};
    auto name=line.substr(1,end-1);
    int depth=0;
    for (auto c:name) {
        if (c=='[') ++depth;
        if (c==']' && --depth<0) return {};
    }
    if (depth) return {};
    auto tail=trim(line.substr(end+1));
    if (!tail.empty()) {
        double x;
        if (!consume(tail,':') || !numeric(tail,x) || !tail.empty()) return {};
        scaled=x<1;
    }
    return trim(name);
}
}
Document parse(View source) {
    Document out;
    struct Declaration { size_t line; bool collider, duplicate; };
    std::map<View,Declaration> declared;
    View section;
    std::string kind;
    bool scaled=false, scoped=false, actor=false;
    size_t pos=source.starts_with("\xef\xbb\xbf")?3:0;
    for (size_t line=1;pos<source.size();++line) {
        auto next=source.find_first_of("\r\n",pos);
        auto text=source.substr(pos,next-pos);
        pos=next==View::npos?source.size():next+1;
        if (pos<source.size() && source[next]=='\r' && source[pos]=='\n') ++pos;
        text=trim(text.substr(0,text.find('#')));
        if (text.empty() || text.front()==';') continue;
        if (text.front()=='[') {
            section=header(text,scaled);
            kind=lower(section);
            scoped|=role(kind);
            actor|=kind=="options";
        } else if (role(kind)) {
            if (kind=="affectednodes") text=trim(text.substr(0,text.find_first_of(",()")));
            if (text.empty() || (section!="AffectedNodes" && section!="ColliderNodes" && section!="PlayerNodes")) continue;
            auto [it,added]=declared.emplace(text,Declaration{line,kind=="collidernodes",false});
            if (!added) it->second.duplicate=true;
        } else if (!section.empty() && kind!="options" && kind!="configmap" && kind!="extraoptions" &&
                   View("+-.0123456789").find(text.front())!=View::npos) {
            Contact row{std::string(section),scaled?"nondefault_scale_weight":"",line,0,{}};
            if (shape(text,source.data(),row)) out.contacts.push_back(std::move(row));
            else out.unsupported.push_back(line);
        }
    }
    for (auto& row:out.contacts) {
        auto it=declared.find(row.node);
        if (actor) row.context="actor_specific_config";
        else if (!row.context.empty()) continue;
        else if (!scoped) row.context="source_snippet";
        else if (it==declared.end()) row.context="undeclared_node";
        else if (it->second.duplicate) row.context="ambiguous_role";
        else if (it->second.line>row.line) row.context="late_role_declaration";
        else if (it->second.collider && row.node=="NPC Root [Root]") row.context="ground_reference";
        else row.context="declared";
    }
    return out;
}
std::vector<Point> local(const Contact& row,float weight) {
    const auto size=row.ends*4;
    const auto n=row.components.size();
    if (!(weight>=0 && weight<=100) || (row.ends!=1 && row.ends!=2) || (n!=size && n!=2*size))
        throw std::invalid_argument("invalid CBPC input");
    std::vector<Point> result(row.ends);
    float mix=weight*0.01f;
    for (size_t i=0;i<size;++i) {
        float lo=row.components[i].value, hi=row.components[n-size+i].value;
        bool radius=i%4==3;
        if (radius && (lo<0 || hi<0)) throw std::invalid_argument("negative radius");
        float v=radius && weight==100 ? hi : radius && weight==0 ? lo : lo+(hi-lo)*mix;
        if (!std::isfinite(v)) throw std::invalid_argument("invalid CBPC interpolation");
        result[i/4][i%4]=v;
    }
    return result;
}
std::vector<std::array<double,4>> world(const Contact& row,float weight,const frame::Matrix& node) {
    if (row.context!="declared" && row.context!="source_snippet")
        throw std::invalid_argument("withheld CBPC context");
    double scale=frame::scale(node);
    std::vector<std::array<double,4>> points;
    for (auto& p:local(row,weight)) {
        auto v=frame::transform(node,{p[0],p[1],p[2]});
        double radius=scale*p[3];
        if (!std::isfinite(radius)) throw std::overflow_error("radius overflow");
        points.push_back({v[0],v[1],v[2],radius});
    }
    return points;
}
std::string replace(View source,const std::vector<Change>& changes) {
    auto doc=parse(source);
    std::map<size_t,std::pair<size_t,float>> pending;
    for (auto& c:changes) {
        auto& v=doc.contacts.at(c.contact).components.at(c.component);
        if (!std::isfinite(c.value) || (c.component%4==3 && c.value<0) ||
            !pending.emplace(v.start,std::pair{v.length,c.value}).second)
            throw std::invalid_argument("invalid CBPC edit");
    }
    size_t pos=0;
    std::string out;
    out.reserve(source.size());
    for (auto& [offset,item]:pending) {
        out.append(source.substr(pos,offset-pos));
        char buffer[64];
        auto [end,err]=std::to_chars(buffer,buffer+sizeof buffer,item.second);
        if (err!=std::errc()) throw std::runtime_error("invalid CBPC number");
        out.append(buffer,end);
        pos=offset+item.first;
    }
    return out.append(source.substr(pos));
}
}
