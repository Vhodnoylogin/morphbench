#include "config_fields.hpp"
#include "cbpc.hpp"
#include "export.hpp"
#include <charconv>
#include <cmath>
#include <map>
#include <set>

namespace mb {
namespace {
using nlohmann::json;
using View=std::string_view;
struct FieldSpan {
    size_t begin,end;
    bool radius=false;
    size_t joint=0;
    std::string_view tag{},attribute{};
};
using Fields=std::vector<FieldSpan>;
constexpr View ws=" \t\n\r";
void numeric(Fields& fields,View bytes,size_t pos,size_t end,View separators,bool single=false) {
    auto size=fields.size();
    while(pos<end) {
        pos=bytes.find_first_not_of(separators,pos);
        if(pos>=end) break;
        auto finish=std::min(end,bytes.find_first_of(separators,pos));
        auto start=bytes.data()+pos;
        bool plus=*start=='+';
        if(plus) ++start;
        double value;
        auto [p,ec]=std::from_chars(start,bytes.data()+finish,value);
        if(ec!=std::errc() || p!=bytes.data()+finish || !std::isfinite(value) ||
           (plus && *start=='-') || (single && size!=fields.size())) {
            fields.resize(size);
            return;
        }
        fields.push_back({pos,finish});
        pos=finish;
    }
}
Fields xml_fields(const Input& input) {
    validate_xml(input);
    View s=input.bytes;
    if(s.find('\0')!=View::npos) throw std::invalid_argument("expected UTF-8 XML");
    const std::set<View> identities={"name","bodyA","bodyB","extends","template","file","shape","a","b","bone","frameRef"};
    const std::set<View> labels={"useLinearReferenceFrameA","tag","can-collide-with-tag","no-collide-with-tag",
                                 "can-collide-with-bone","no-collide-with-bone","disable-tag"};
    std::vector<View> tags;
    size_t joint=0;
    Fields fields;
    auto need=[](size_t pos) {
        if(pos==View::npos) throw std::invalid_argument("invalid XML span");
        return pos;
    };
    for(size_t i=s.find('<');i<s.size();) {
        if(s[i]!='<') {
            auto end=s.find('<',i);
            if(!tags.empty() && !labels.contains(tags.back()))
                numeric(fields,s,i,std::min(end,s.size())," \t\r\n,");
            i=end;
            continue;
        }
        auto rest=s.substr(i);
        if(rest.starts_with("<!--")) {i=need(s.find("-->",i+4))+3;continue;}
        if(rest.starts_with("<![CDATA[")) {i=need(s.find("]]>",i+9))+3;continue;}
        if(rest.starts_with("<?")) {i=need(s.find("?>",i+2))+2;continue;}
        if(rest.starts_with("</")) {
            if(tags.empty()) throw std::invalid_argument("unbalanced XML");
            tags.pop_back();
            i=need(s.find('>',i+2))+1;
            continue;
        }
        auto end=need(s.find_first_of(" \t\n\r/>",i+1));
        tags.push_back(s.substr(i+1,end-i-1));
        if(tags.size()==2 && tags.back()=="generic-constraint") ++joint;
        i=end;
        for (;;) {
            i=need(s.find_first_not_of(ws,i));
            if(s[i]=='>') {++i;break;}
            if(s[i]=='/') {tags.pop_back();i+=2;break;}
            auto split=need(s.find_first_of(" \r\n\t=",i));
            auto key=s.substr(i,split-i);
            auto quote=need(s.find_first_of("\"'",split));
            i=need(s.find(s[quote],quote+1))+1;
            if(!identities.contains(key)) {
                auto count=fields.size();
                numeric(fields,s,quote+1,i-1,ws,true);
                if(fields.size()!=count) {
                    auto& field=fields.back();
                    field.tag=tags.back();
                    field.attribute=key;
                    if(tags.size()>=3 && tags[1]=="generic-constraint") field.joint=joint;
                }
            }
        }
    }
    return fields;
}
Fields txt_fields(const Input& input) {
    auto doc=cbpc::parse(input.bytes);
    Fields fields;
    std::set<size_t> contacts;
    for(auto& c:doc.contacts) {
        contacts.insert(c.line);
        for(size_t i=0;i<c.components.size();++i) {
            auto& v=c.components[i];
            fields.push_back({v.start,v.start+v.length,i%4==3});
        }
    }
    View s=input.bytes;
    bool symbolic=false;
    size_t pos=s.starts_with("\xef\xbb\xbf")?3:0;
    for(size_t line=1;pos<s.size();++line) {
        auto end=s.find_first_of("\r\n",pos);
        auto start=s.find_first_not_of(" \t",pos);
        pos=end==View::npos?s.size():end+1;
        if(pos<s.size() && s[end]=='\r' && s[pos]=='\n') ++pos;
        if(start>=end || contacts.contains(line) || s[start]==';') continue;
        end=std::min({end,s.size(),s.find('#',start)});
        if(start>=end) continue;
        if(s[start]=='[') {
            auto last=s.rfind(']',end-1);
            if(last==View::npos || last<start) {symbolic=true;continue;}
            std::string key(s.substr(start+1,last-start-1));
            for(auto& ch:key) if(ch>='A' && ch<='Z') ch+='a'-'A';
            symbolic=key=="configmap" || key=="affectednodes" || key=="playernodes" || key=="collidernodes";
        } else if(!symbolic && View("+-0123456789.").find(s[start])==View::npos) {
            auto split=s.find_first_of(" \t=",start);
            if(split<end) numeric(fields,s,split,end," \t,|=");
        } else if(!symbolic) {
            // Untyped numeric records include CBPC weapon triangles.
            numeric(fields,s,start,end," \t,&|:");
        }
    }
    std::sort(fields.begin(),fields.end(),[](auto& a,auto& b){return a.begin<b.begin;});
    return fields;
}
Fields ppb_fields(View text) {
    Fields fields;
    constexpr View space=" \t\v\f\r";
    for(size_t pos=0;pos<text.size();) {
        auto end=std::min(text.size(),text.find('\n',pos));
        auto line=text.substr(pos,end-pos);
        auto base=pos;
        pos=end+1;
        auto start=line.find_first_not_of(space);
        if(start==View::npos) continue;
        auto split=line.find_first_of(space,start);
        if(split==View::npos) continue;
        auto key=line.substr(start,split-start);
        if(!ppb_key(key)) continue;
        auto begin=line.find_first_not_of(space,split);
        if(begin==View::npos) continue;
        auto last=std::min(line.size(),line.find_first_of(" \t\v\f\r#;",begin));
        auto token=line.substr(begin,last-begin);
        if(token.starts_with('+')) {
            token.remove_prefix(1);
            if(token.starts_with('-')) continue;
        }
        if(token.empty()) continue;
        double v=0;
        auto [p,ec]=std::from_chars(token.data(),token.data()+token.size(),v);
        if(ec!=std::errc{} || p!=token.data()+token.size() || !std::isfinite(v) ||
           std::abs(v)>std::numeric_limits<float>::max() || (v!=0 && float(v)==0)) continue;
        if(fields.size()>=20000) throw std::length_error("PPB field count");
        fields.push_back({base+begin,base+last,key.ends_with('R'),0,key,{}});
    }
    return fields;
}
}
json config_fields(const Input& input,bool xml,bool ppb) {
    auto fields=ppb?ppb_fields(input.bytes):xml?xml_fields(input):txt_fields(input);
    json rows=json::array();
    for(auto& f:fields) {
        json row={{"offset",f.begin},{"token",input.bytes.substr(f.begin,f.end-f.begin)},{"radius",f.radius}};
        if(!f.tag.empty()) {
            row["label"]=ppb?std::string(f.tag):std::string(f.tag)+"."+std::string(f.attribute);
            if(f.joint) row["joint"]=f.joint;
        }
        rows.push_back(std::move(row));
    }
    return {{"sourceSha256",input.sha256},{"fields",std::move(rows)}};
}
std::string edit_config(const Input& input,bool xml,const json& job,bool ppb) {
    if(job.at("sourceSha256")!=input.sha256 || !job.at("changes").is_array() || job.at("changes").empty())
        throw std::invalid_argument("missing changes or stale source");
    auto fields=ppb?ppb_fields(input.bytes):xml?xml_fields(input):txt_fields(input);
    std::map<size_t,double> changes;
    for(auto& op:job.at("changes")) {
        if(!op.at("field").is_number_unsigned() || !op.at("value").is_number())
            throw std::invalid_argument("invalid numeric edit");
        auto i=op.at("field").get<size_t>();
        double v=op.at("value").get<double>();
        if(!std::isfinite(v) || std::abs(v)>std::numeric_limits<float>::max() || (fields.at(i).radius && v<0) ||
           (ppb && ((v!=0 && float(v)==0) || (fields.at(i).radius && v<=0))) ||
           !changes.emplace(i,v).second) throw std::invalid_argument("invalid field value or duplicate");
    }
    std::string result;
    size_t pos=0;
    for(auto [i,v]:changes) {
        auto& span=fields.at(i);
        result.append(input.bytes,pos,span.begin-pos);
        char buf[64];
        auto [end,ec]=std::to_chars(buf,buf+sizeof buf,v);
        if(ec!=std::errc()) throw std::runtime_error("numeric output overflow");
        result.append(buf,end);
        pos=span.end;
    }
    result.append(input.bytes,pos);
    if(xml) validate_xml({result,{}});
    return result;
}
}
