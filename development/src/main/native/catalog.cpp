#include "viewer.hpp"
#include <charconv>
#include <map>

namespace mb {
namespace {
using nlohmann::json;
using std::string;
using std::string_view;
namespace fs=std::filesystem;
string decode(string_view value) {
    string text;
    for(size_t i=0;i<value.size();++i) {
        if(value[i]=='%') {
            if(value.size()-i<3) throw std::invalid_argument("short escape");
            unsigned n=0;
            auto p=value.data()+i+1;
            if(std::from_chars(p,p+2,n,16).ptr!=p+2 || n==0) throw std::invalid_argument("invalid escape");
            text.push_back(char(n));
            i+=2;
        } else text.push_back(value[i]=='+'?' ':value[i]);
    }
    return text;
}
}
std::string selected_name(std::string& path) {
    auto pos=path.find('?');
    if(pos==string::npos) return {};
    std::map<string,string> params;
    string_view rest(path);
    rest.remove_prefix(pos+1);
    while(!rest.empty()) {
        auto end=rest.find('&');
        auto pair=rest.substr(0,end);
        auto eq=pair.find('=');
        if(eq==string::npos || !params.emplace(decode(pair.substr(0,eq)),decode(pair.substr(eq+1))).second)
            throw std::invalid_argument("invalid query");
        if(end==string::npos) break;
        rest.remove_prefix(end+1);
    }
    path.resize(pos);
    return params["name"];
}
std::vector<Model> catalog(const fs::path& nif,const fs::path& tri,const fs::path& manifest) {
    auto filename=nif.filename().u8string();
    std::vector<Model> models{{string(filename.begin(),filename.end()),nif,tri,{},{},{}}};
    if(manifest.empty()) return models;
    auto entries=json::parse(read_input(manifest).bytes);
    if(!entries.is_array()) throw std::invalid_argument("expected model array");
    for(auto& entry:entries) {
        auto name=entry.at("name").get<string>();
        if(name.empty() || std::any_of(models.begin(),models.end(),[&](auto& model){return model.name==name;}))
            throw std::invalid_argument("missing or duplicate model name");
        auto resolve=[&](const string& key) {
            auto text=entry.at(key).get<string>();
            return manifest.parent_path()/std::u8string(text.begin(),text.end());
        };
        models.push_back({name,resolve("nif"),entry.contains("tri")?resolve("tri"):fs::path{},
            entry.contains("skeleton")?resolve("skeleton"):fs::path{},entry.contains("slots")?resolve("slots"):fs::path{},
            entry.contains("hkx")?resolve("hkx"):fs::path{}});
    }
    return models;
}
}
