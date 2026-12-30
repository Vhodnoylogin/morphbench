#include "export_common.hpp"
#include <set>

namespace mb {
using namespace exports;
namespace {
string escape(const string& text,bool attr=true) {
    string out;
    for (auto c:text) {
        switch(c) {
        case '&': out+="&amp;";break;
        case '<': out+="&lt;";break;
        case '>': out+="&gt;";break;
        case '"': out+=attr?"&quot;":"\"";break;
        default: out+=c;
        }
    }
    return out;
}
string xyz(string tag,const json& values) {
    auto& v=triple(values);
    return "\t\t<"+tag+" x=\""+format(number(v[0]))+"\" y=\""+format(number(v[1]))+
        "\" z=\""+format(number(v[2]))+"\"/>\n";
}
string element(string tag,double value) {
    return "\t\t<"+tag+">"+format(value)+"</"+tag+">\n";
}
string identity(string tag) {
    return "\t\t<"+tag+">\n\t\t\t<basis x=\"0\" y=\"0\" z=\"0\" w=\"1\"/>\n"
           "\t\t\t<origin x=\"0\" y=\"0\" z=\"0\"/>\n\t\t</"+tag+">\n";
}
string bone(const string& node,double mass,const json& cfg) {
    double i=number(cfg.at("smpInertia"));
    string out="\t<bone name=\""+escape(node)+"\">\n"+element("mass",mass)+
               xyz("inertia",{i,i,i})+identity("centerOfMassTransform");
    for(auto [tag,key]:std::initializer_list<std::pair<string,string>>{
        {"linearDamping","LinearDamping"},{"angularDamping","AngularDamping"},{"gravity-factor","GravityFactor"},
        {"friction","Friction"},{"rollingFriction","RollingFriction"},{"restitution","Restitution"},
        {"margin-multiplier","MarginMultiplier"}})
        out+=element(tag,number(cfg.at("smp"+key)));
    return out+"\t</bone>\n";
}
string joint(const string& child,const string& parent,const json& cfg) {
    if(child==parent) throw std::invalid_argument("self joint");
    string out="\t<generic-constraint bodyA=\""+escape(child)+"\" bodyB=\""+escape(parent)+"\">\n"+
        identity("frameInB")+"\t\t<useLinearReferenceFrameA>false</useLinearReferenceFrameA>\n";
    for(string axis:{"linear","angular"}) {
        for(string suffix:{"LowerLimit","UpperLimit"})
            out+=xyz(axis+suffix,cfg.at(string(axis=="linear"?"smpLinear":"smpAngular")+suffix));
    }
    for(string suffix:{"Stiffness","Damping","Equilibrium"}) {
        for(string axis:{"linear","angular"}) {
            string key=suffix=="Damping"?"smpConstraint":"smp";
            key+=axis=="linear"?"Linear":"Angular";
            if(axis=="linear" && suffix=="Equilibrium") out+=xyz("linearEquilibrium",{0,0,0});
            else out+=xyz(axis+suffix,cfg.at(key+suffix));
        }
    }
    return out+"\t</generic-constraint>\n";
}
std::vector<string> names(const json& row,const char* key) {
    std::vector<string> result;
    if(row.contains(key) && !row.at(key).is_null())
        for(auto& entry:array(row.at(key))) result.push_back(name(entry));
    return result;
}
}
string fsmp_xml(const json& rows,const json& cfg) {
    string out="<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<system>\n";
    std::vector<string> parts;
    std::set<string> seen;
    for(auto& row:array(rows)) {
        if(!row.at("fit").get<bool>()) continue;
        auto anchors=names(row,"anchors"),tail=names(row,"tail");
        string outside=row.contains("parent") && !row.at("parent").is_null()?row.at("parent").get<string>():"";
        std::vector<std::pair<string,string>> links;
        for(auto& l:array(row.at("links"))) {
            for(auto& shape:array(l.at("shapes"))) {
                auto part=name(shape);
                if(seen.insert(part).second) parts.push_back(part);
            }
            auto node=name(l.at("bone"));
            if(std::find(tail.begin(),tail.end(),node)!=tail.end()) continue;
            links.emplace_back(node,l.contains("parent") && !l.at("parent").is_null()?l.at("parent").get<string>():"");
        }
        if(anchors.empty()) {
            auto count=number(cfg.at("smpStaticLinks"));
            if(count<1 && outside.empty()) count=1;
            for(auto& l:links) {
                if(count<1) break;
                anchors.push_back(l.first);
                --count;
            }
            if(anchors.empty() && !outside.empty()) anchors.push_back(name(outside));
        }
        for(auto& anchor:anchors) out+="\t<bone name=\""+escape(anchor)+"\"/>\n";
        std::set<string> fixed(anchors.begin(),anchors.end());
        double mass=number(cfg.at("smpMass"));
        for(auto& [child,parent]:links) if(!fixed.contains(child)) {
            out+=bone(child,mass,cfg);
            mass*=number(cfg.at("smpMassTaper"));
        }
        for(auto& [child,parent]:links) if(!fixed.contains(child)) {
            if(parent.empty()) parent=outside.empty()?anchors.at(0):outside;
            out+=joint(child,name(parent),cfg);
        }
    }
    for(auto& part:parts) {
        auto text=escape(part,false);
        out+="\t<per-vertex-shape name=\""+escape(part)+"\">\n"+element("margin",number(cfg.at("smpMargin")))+
            "\t\t<tag>"+text+"</tag>\n\t\t<no-collide-with-tag>"+text+"</no-collide-with-tag>\n\t</per-vertex-shape>\n";
    }
    return out+"</system>\n";
}
}
