#include "ppb.hpp"
#include <charconv>
#include <cmath>
#include <set>

namespace mb {
using nlohmann::json;
using std::string;
using View=std::string_view;
namespace {
std::optional<double> number(View token) {
    if(token.starts_with('+')) {
        token.remove_prefix(1);
        if(token.starts_with('-')) return {};
    }
    if(token.empty()) return {};
    double v=0;
    auto [p,ec]=std::from_chars(token.data(),token.data()+token.size(),v);
    if(ec!=std::errc{} || p!=token.data()+token.size() || !std::isfinite(v) ||
       std::abs(v)>std::numeric_limits<float>::max() || (v!=0 && float(v)==0)) return {};
    return v;
}
const std::set<View> controls={"capMirrorL","capMirrorComputedTol","capAutoFit","pelvisFollow",
    "bodyFollowThighTop","bodyFollowWaist","bodyFollowShoulder","rigWorld","rigWorldRoom",
    "rigWorldPlayerBody","pcwOthers","pcwCreatures","pcwOne"};
bool candidate(View key) {
    if(!key.starts_with("cap")) return false;
    for(auto end:{"Enable","AX","AY","AZ","BX","BY","BZ","R"})
        if(key.ends_with(end)) return true;
    return false;
}
}
std::vector<Assignment> ppb_scan(View text) {
    std::vector<Assignment> rows;
    constexpr View space=" \t\v\f\r";
    size_t count=0;
    for(size_t pos=0,lineNo=1;pos<text.size();++lineNo) {
        auto end=std::min(text.size(),text.find('\n',pos));
        auto line=text.substr(pos,end-pos);
        auto base=pos;
        pos=end+1;
        auto start=line.find_first_not_of(space);
        if(start==View::npos) continue;
        auto split=std::min(line.size(),line.find_first_of(space,start));
        auto key=line.substr(start,split-start);
        if(!controls.contains(key) && !candidate(key) && !(lineNo==1 && key.starts_with("\xef\xbb\xbf"))) continue;
        auto begin=std::min(line.size(),line.find_first_not_of(space,split));
        auto last=std::min(line.size(),line.find_first_of(" \t\v\f\r#;",begin));
        auto cap=ppb_key(key);
        auto v=number(line.substr(begin,last-begin));
        if(cap && v && ++count>20000) throw std::length_error("PPB field count");
        rows.push_back({key,cap,v,lineNo,base+begin,base+last});
    }
    return rows;
}
void ppb_document(json& doc) {
    const auto& text=doc.at("text").get_ref<const string&>();
    auto& caps=doc["capsules"]=json::array();
    auto& fields=doc.at("fields");
    auto& settings=doc["controls"]=json::object();
    doc["runtime_resolved"]=false;
    doc["provenance"]={{"repository","https://github.com/Telord72612/Precision-Physic-Bodies"},
                       {"commit","7cd6f23075cc5ade981e73fce4fee007d1a3bc1e"}};
    std::set<std::pair<string,string>> warned;
    auto warn=[&](string code,string message,string group="",size_t line=0) {
        if(!warned.emplace(code,group).second) return;
        json w={{"code",code},{"message",message}};
        if(!group.empty()) w["group"]=group;
        if(line) w["line"]=line;
        doc["warnings"].push_back(std::move(w));
    };
    warn("ppb_source_only","PPB source values only.");
    warn("ppb_runtime_unresolved","Actor rules, existing shapes and scale may change the result.");
    std::map<string,size_t> groups,last;
    size_t byte=0,ch=0;
    for(auto& row:ppb_scan(text)) {
        while(byte<row.begin) if((text[byte++]&0xc0)!=0x80) ++ch;
        auto end=ch+row.end-row.begin;
        string key(row.key);
        if(!row.capsule) {
            if(controls.contains(key)) {
                auto& item=settings[key];
                if(row.value) item={{"value",*row.value},{"line",row.line},{"start",ch},{"end",end},
                    {"editable",false},{"ambiguous",item.is_object() && item.value("ambiguous",false)}};
                else {
                    if(item.is_null()) item={{"value",nullptr},{"line",row.line}};
                    item["ambiguous"]=true;
                }
            } else if(key.starts_with("\xef\xbb\xbf")) warn("ppb_bom","First command has a BOM.","",row.line);
            else warn("ppb_unsupported_key","Unregistered capsule key preserved.","",row.line);
            continue;
        }
        auto [slot,param,index,paired]=*row.capsule;
        string label=key.substr(0,key.size()-param.size());
        auto [it,created]=groups.emplace(label,caps.size());
        auto id="g"+std::to_string(it->second);
        if(created) {
            json group={{"id",id},{"label",label},{"slot",slot},{"index",index}};
            doc["groups"].push_back(group);
            doc["records"].push_back({{"id","r"+std::to_string(it->second)},{"type","raw"},{"group",id},
                {"label",label},{"range_supported",false},{"interpretation","PPB source values only."}});
            group.update(json{{"group",id},{"fields",json::object()},{"occurrences",json::object()},{"issues",json::array()},
                {"child_index",slot=="Hand" && index?index-1:index},
                {"shape_scope",index?"list_child":slot=="Hand"?"single":"single_or_list_child"},
                {"frame","body-local"},{"units","game_units"},{"supported",true},{"source_supported",true},
                {"runtime_resolved",false},{"mirror",{{"paired",paired},{"axis","x"},{"radius","same"},
                    {"policy","hkx_or_x"},{"runtime_resolved",false}}}});
            caps.push_back(std::move(group));
        }
        auto& cap=caps[it->second];
        if(!row.value) {
            if(cap["issues"].empty()) cap["issues"].push_back("numeric_syntax");
            warn("ppb_malformed","Malformed numeric value prevents transfer.",id,row.line);
            continue;
        }
        string fid="f"+std::to_string(fields.size());
        if(last.contains(key)) {
            auto& previous=fields.at(last.at(key));
            previous["active"]=false;
            previous["superseded_by"]=fid;
            warn("ppb_last_wins","Last valid assignment wins.",id,row.line);
        }
        last[key]=fields.size();
        fields.push_back({{"id",fid},{"group",id},{"parameter",param},{"label",param},{"key",key},
            {"value",*row.value},{"line",row.line},{"active",true},{"start",ch},{"end",end}});
        cap["fields"][param]=fid;
        cap["occurrences"][param].push_back(fid);
    }
    for(auto& c:caps) {
        auto& f=c["fields"];
        auto get=[&](const char* key)->json {return f.contains(key)?f.at(key):json(nullptr);};
        auto& missing=c["missing"]=json::array();
        for(auto name:{"Enable","AX","AY","AZ","BX","BY","BZ","R"}) if(!f.contains(name)) missing.push_back(name);
        c["geometry"]={{"p1",{get("AX"),get("AY"),get("AZ")}},{"p2",{get("BX"),get("BY"),get("BZ")}},
                       {"radius",get("R")},{"enabled",get("Enable")}};
        c["complete"]=missing.empty();
        bool valid=missing.empty() && c["issues"].empty();
        c["geometry_supported"]=valid;
        if(!missing.empty()) warn("ppb_incomplete","Missing values cannot be inferred.",c["id"]);
        if(f.contains("R") && fields.at(last.at(c.at("label").get<string>()+"R")).at("value")<=0) {
            c["issues"].push_back("nonpositive_radius");
            warn("ppb_nonpositive_radius","Radius must be positive for transfer.",c["id"]);
            valid=false;
        }
        c["transfer_supported"]=valid;
        if(c["slot"]=="Hand") warn("ppb_hand_index","Hand C1 selects list child zero.",c["id"]);
    }
    if(settings.contains("capMirrorL")) warn("ppb_mirror","Mirroring depends on HKX or local X.");
    if(settings.contains("capAutoFit")) warn("ppb_autofit","Auto-fit can change endpoints.");
}
}
