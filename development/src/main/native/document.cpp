#include <set>
#include "config_fields.hpp"
#include "physics/ppb/tuning.hpp"
#include "physics_frames.hpp"
#include "cbpc.hpp"
#include <charconv>
#include <map>

namespace mb {
namespace {
using nlohmann::json;
using std::string;
size_t characters(std::string_view s) {
    return std::count_if(s.begin(),s.end(),[](unsigned char c){return (c&0xc0)!=0x80;});
}
void contacts(json& doc,const std::map<size_t,size_t>& offsets) {
    auto parsed=cbpc::parse(doc.at("text").get_ref<const string&>());
    for(auto& c:parsed.contacts) {
        json sides=json::array();
        bool weighted=c.components.size()==8*c.ends;
        for(size_t s=0;s<1+size_t(weighted);++s) {
            json ends=json::array();
            for(size_t i=0;i<c.ends;++i) {
                json ids=json::array();
                for(size_t j=0;j<4;++j) {
                    auto& scalar=c.components.at((s*c.ends+i)*4+j);
                    auto& f=doc["fields"].at(offsets.at(scalar.start));
                    f["label"]=string(1,"xyzr"[j])+"["+std::to_string(i+1)+"]";
                    f["component"]=j;
                    f["endpoint"]=i;
                    f["weight_endpoint"]=s*100;
                    if(j==3) f["minimum"]=0;
                    ids.push_back(f.at("id"));
                }
                ends.push_back(ids);
            }
            sides.push_back(ends);
        }
        auto& records=doc.at("records");
        auto group=doc["fields"].at(offsets.at(c.components.at(0).start)).at("group");
        records.push_back({{"id","r"+std::to_string(records.size())},{"type","contact"},{"label",c.node},
            {"node",c.node},{"group",group},{"line",c.line},{"shape",c.ends==1?"sphere":"capsule"},
            {"frame",{{"body",c.node},{"source","node"}}},{"weighted",weighted},{"contact_context",c.context},
            {"geometry",{{"low",sides.front()},{"high",sides.back()}}}});
    }
}
void constraints(json& doc,const json& source) {
    auto& text=doc.at("text").get_ref<const string&>();
    json joints;
    try {joints=fsmp_joints({text,{}});}
    catch(const std::invalid_argument&) {
        doc["warnings"].push_back({{"code","unsupported_frame"},{"message","Explicit joint frames required"}});
        return;
    }
    std::vector<std::vector<size_t>> members(joints.size());
    size_t i=0;
    for(auto& f:source.at("fields")) {
        if(f.contains("joint")) members.at(f.at("joint").get<size_t>()-1).push_back(i);
        ++i;
    }
    const bool explicitOnly=text.find("<centerOfMass")==string::npos &&
        text.find("<useLinearReferenceFrameA")==string::npos && text.find("extends=")==string::npos;
    for(size_t j=0;j<joints.size();++j) {
        auto& joint=joints.at(j);
        auto a=joint.at("a").get<string>(),b=joint.at("b").get<string>();
        auto group="joint"+std::to_string(j);
        auto label=a+" -> "+b;
        doc["groups"].push_back({{"id",group},{"label",label}});
        std::map<string,string> ids;
        bool unique=true;
        for(auto index:members[j]) {
            auto& field=doc["fields"].at(index);
            field["group"]=group;
            if(!ids.emplace(field.at("label"),field.at("id")).second) unique=false;
        }
        auto vector=[&](string tag,json fallback) {
            json out=json::array();
            for(char axis:std::string_view("xyzw").substr(0,fallback.size())) {
                auto key=tag+"."+axis;
                out.push_back(ids.contains(key)?json(ids.at(key)):fallback.at(out.size()));
            }
            return out;
        };
        auto frame=joint.at("source").get<string>();
        bool supported=unique && explicitOnly;
        json record={{"id","r"+std::to_string(j)},{"type","limits"},{"group",group},{"label",label},
            {"body_a",a},{"body_b",b},{"range_supported",unique},{"frame_supported",supported},
            {"units",{{"linear","provider_units"},{"angular","radians"}}},
            {"frame",{{"body",frame=="frameInA"?a:b},{"source",frame},
                {"origin",vector("origin",{0,0,0})},{"basis",vector("basis",{0,0,0,1})}}},
            {"linear_reference",supported?json("B"):json(nullptr)}};
        for(string type:{"linear","angular"}) {
            record[type]={{"lower",vector(type+"LowerLimit",{nullptr,nullptr,nullptr})},
                          {"upper",vector(type+"UpperLimit",{nullptr,nullptr,nullptr})}};
            for(string param:{"Stiffness","Damping","Equilibrium"}) {
                auto values=vector(type+param,{nullptr,nullptr,nullptr});
                param.front()=char(param.front()+32);
                record[type+"_"+param+"_fields"]=values;
            }
        }
        doc["records"].push_back(std::move(record));
    }
    auto& groups=doc.at("groups");
    std::set<string> active;
    for(auto& field:doc.at("fields")) active.insert(field.at("group").get<string>());
    groups.erase(std::remove_if(groups.begin(),groups.end(),[&](auto& g){return !active.contains(g.at("id").template get<string>());}),groups.end());
}

}
json import_document(const json& input) {
    const auto& text=input.at("text").get_ref<const string&>();
    auto kind=input.at("kind").get<string>();
    bool xml=kind=="fsmp";
    if((!xml && kind!="cbpc" && kind!="ppb") || characters(text)>2000000 || text.find('\0')!=string::npos)
        throw std::invalid_argument("invalid physics source");
    json doc={{"kind",kind},{"text",text},{"fields",json::array()},{"records",json::array()},
              {"warnings",json::array()},{"groups",json::array()}};
    if(input.contains("sourceName") && !input["sourceName"].is_null()) {
        auto name=input["sourceName"].get<string>();
        if(name.empty() || name=="." || name==".." || characters(name)>255 ||
           name.find_first_not_of(" ")==string::npos || name.find_first_of("<>:\"/\\|?*")!=string::npos ||
           std::any_of(name.begin(),name.end(),[](unsigned char c){return c<32 || c==127;}))
            throw std::invalid_argument("invalid source name");
        doc["sourceName"]=name;
    }
    if(kind=="ppb") {
        ppb_document(doc);
        return {{"document",std::move(doc)}};
    }
    auto source=config_fields({text,{}},xml);
    if(source.at("fields").size()>20000) throw std::length_error("field count");
    size_t byte=0,character=0,line=1,start=0,previous=0;
    std::map<size_t,size_t> offsets;
    string group;
    for(auto& row:source.at("fields")) {
        auto pos=row.at("offset").get<size_t>();
        auto token=row.at("token").get<string>();
        while(byte<pos) {
            if(text[byte]=='\n') {++line;start=byte+1;}
            if((text[byte]&0xc0)!=0x80) ++character;
            ++byte;
        }
        if(line!=previous) {
            previous=line;
            group="g"+std::to_string(doc["groups"].size());
            auto label=text.substr(start,text.find_first_of("\r\n",start)-start);
            if(label.size()>256) label=kind;
            doc["groups"].push_back({{"id",group},{"label",std::to_string(line)+"  "+label}});
        }
        double v=0;
        auto tail=token.data()+token.size();
        auto parsed=std::from_chars(token.data()+(token.front()=='+'),tail,v);
        if(parsed.ec!=std::errc() || parsed.ptr!=tail) throw std::invalid_argument("bad field");
        auto index=doc["fields"].size();
        offsets.emplace(pos,index);
        doc["fields"].push_back({{"id","f"+std::to_string(index)},{"label",row.value("label",token)},{"group",group},
            {"start",character},{"end",character+token.size()},{"value",v},{"line",line}});
    }
    if(!xml) contacts(doc,offsets);
    else constraints(doc,source);
    return {{"document",std::move(doc)}};
}
}
