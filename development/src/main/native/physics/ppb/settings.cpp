#include "settings.hpp"
#include "tuning.hpp"
#include <charconv>
#include <cmath>
#include <map>

namespace mb {
namespace {
using View=std::string_view;
using std::string;
constexpr View whitespace=" \r\n\t\v\f";
constexpr std::pair<View,View> channels[]={
    {"bFurniture","rigWorldRoom"},{"bOtherPeople","pcwOthers"},
    {"bCreatures","pcwCreatures"},{"bYourBody","rigWorldPlayerBody"}
};
View trim(View s,View chars=whitespace) {
    auto start=s.find_first_not_of(chars);
    return start==View::npos?View{}:s.substr(start,s.find_last_not_of(chars)-start+1);
}
string lower(View s) {
    string out(s);
    for(auto& c:out) if(c>='A' && c<='Z') c+='a'-'A';
    return out;
}
std::optional<bool> toggle(View input,bool choice) {
    auto s=lower(trim(trim(trim(input),"\"")));
    if(s=="yes" || s=="true" || s=="on" || (!choice && s=="default")) return true;
    if(s=="no" || s=="false" || s=="off") return false;
    std::replace(s.begin(),s.end(),',','.');
    auto token=trim(View(s).substr(0,s.find_last_not_of('%')+1));
    if(token.starts_with('+')) token.remove_prefix(1);
    if(token.empty() || token.find('e')!=View::npos || (token.starts_with('-') && s.starts_with('+'))) return {};
    double v=0;
    auto [end,err]=std::from_chars(token.data(),token.data()+token.size(),v);
    if(err!=std::errc() || end!=token.data()+token.size() || !std::isfinite(v) ||
       (choice && v!=0 && v!=1)) return {};
    return v!=0;
}
View setting(View name) {
    auto key=lower(trim(name));
    if(key=="bprivateworlds") return "bPrivateWorlds";
    for(auto [label,unused]:channels) if(lower(label)==key) return label;
    return {};
}
}
void PpbSettings::tune(const Json& records) {
    for(auto [key,initial]:ppb_defaults) {
        controls[key]=initial;
        if(!records.contains(key)) continue;
        auto& item=records.at(key);
        if(item.at("ambiguous")==true)
            notes.push_back({{"code","invalid_control"},{"key",key},{"line",item.at("line")}});
        else controls[key]=item.at("value").get<float>();
    }
}
void PpbSettings::apply_ini(const string& filename,const Json& text,bool choice) {
    View source=text.get_ref<const string&>();
    if(source.size()>2000000 || source.find('\0')!=View::npos) throw std::invalid_argument("invalid_text");
    while(source.starts_with("\xef\xbb\xbf")) source.remove_prefix(3);
    for(size_t n=1;!source.empty();++n) {
        auto end=std::min(source.size(),source.find_first_of("\r\n"));
        auto line=source.substr(0,end);
        source.remove_prefix(end);
        if(!source.empty()) source.remove_prefix(source.starts_with("\r\n")?2:1);
        line=line.substr(0,line.find_first_of(";#"));
        auto split=line.find('=');
        if(split==View::npos) continue;
        auto key=setting(line.substr(0,split));
        if(key.empty()) continue;
        auto enabled=toggle(line.substr(split+1),choice);
        if(!enabled) {
            notes.push_back({{"code",choice?"invalid_choice":"setting_default"},{"key",key},{"file",filename},{"line",n}});
            if(choice) continue;
        }
        values[key]={{"enabled",enabled.value_or(true)},{"file",filename},{"line",n}};
    }
}
PpbSettings::Json PpbSettings::result(bool hasSettings) {
    auto off=[&](View key){return values.contains(key) && values.at(key).at("enabled")==false;};
    bool disabled=off("bPrivateWorlds");
    if(!disabled && (hasSettings || values.contains("bPrivateWorlds"))) controls["rigWorld"]=1;
    Json active=Json::object();
    for(auto [key,field]:channels) {
        if(off(key)) controls[field]=0;
        active[key]=controls.at(field);
    }
    Json worlds={{"settings",values},{"disabled",disabled},{"requested",!disabled && controls.at("rigWorld")>0.5},
                 {"channels",active}};
    return {{"controls",controls},{"worlds",worlds},{"notes",notes}};
}
PpbSettings::Json PpbSettings::resolve(const Json& tuning,const Json& settings,const Json& choices) {
    if(!choices.is_object() || choices.size()>128) throw std::invalid_argument("invalid_settings");
    PpbSettings profile;
    profile.tune(tuning);
    std::map<string,string> ordered;
    for(auto& [file,text]:choices.items()) {
        auto key=lower(file);
        if(!key.ends_with(".ini") || file.find_first_of("/\\:")!=string::npos ||
           file.find('\0')!=string::npos || !ordered.emplace(key,file).second)
            throw std::invalid_argument("invalid_file");
    }
    for(auto& [key,file]:ordered) profile.apply_ini(file,choices.at(file),true);
    if(!settings.is_null()) profile.apply_ini("PPB_Settings.ini",settings,false);
    return profile.result(!settings.is_null());
}
}
