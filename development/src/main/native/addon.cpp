#include "addon.hpp"
#include <miniz.h>
#include <set>

namespace mb {
namespace {
using std::string;
using nlohmann::json;
void require(bool ok) {if(!ok) throw std::invalid_argument("Invalid SDK v1 package");}
string lower(string name) {
    for(auto& c:name) if(c>='A' && c<='Z') c=char(c+32);
    return name;
}
struct Zip {
    mz_zip_archive reader{};
    explicit Zip(const string& bytes) {
        require(bytes.size()<=16777216 && mz_zip_reader_init_mem(&reader,bytes.data(),bytes.size(),0));
    }
    ~Zip(){mz_zip_reader_end(&reader);}
};
void valid_path(const string& path) {
    require(!path.empty() && path.size()<1024 && path.find_first_of("\\:*?\"<>|%#")==string::npos);
    for(unsigned char c:path) require(c>=32 && c!=127);
    size_t start=0;
    while(start<path.size()) {
        auto end=path.find('/',start);
        auto part=path.substr(start,end-start);
        require(!part.empty() && part.back()!='.' && part.back()!=' ');
        if(end==string::npos) break;
        start=end+1;
    }
}
json metadata(const std::map<string,string>& files) {
    const auto& bytes=files.at("addon.json");
    require(bytes.size()<=65536);
    std::set<string> keys;
    auto meta=json::parse(bytes,[&](int,json::parse_event_t event,json& token){
        if(event==json::parse_event_t::key) require(keys.insert(token.get<string>()).second);
        return true;
    });
    require(meta.is_object() && meta.at("apiVersion").is_number_integer() && meta.at("apiVersion")==1);
    if(meta.contains("description")) require(meta.at("description").is_string());
    require(meta.size()==(meta.contains("description")?6:5));
    for(auto key:{"name","version","id","entry"}) {
        auto v=meta.at(key).get<string>();
        require(v.find_first_not_of(" ")!=string::npos);
        for(unsigned char c:v) require(c>=32 && c!=127);
    }
    auto id=meta.at("id").get<string>();
    require(id.size()<=64 && id[0]>='a' && id[0]<='z' &&
        id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-")==string::npos);
    auto entry=meta.at("entry").get<string>();
    require(files.contains(entry) && lower(entry).ends_with(".html"));
    return meta;
}
}
string asset_type(string name) {
    static const std::map<string,string> mime={{"js","application/javascript"},{"css","text/css"},{"html","text/html"},
        {"json","application/json"},{"svg","image/svg+xml"},{"png","image/png"},{"jpg","image/jpeg"},{"jpeg","image/jpeg"}};
    auto dot=name.rfind('.');
    require(dot!=string::npos);
    return mime.at(lower(name.substr(dot+1)));
}
Addon read_addon(const Input& input) {
    Zip zip(input.bytes);
    auto n=mz_zip_reader_get_num_files(&zip.reader);
    require(n<=256);
    Addon addon;
    std::set<string> names;
    size_t total=0;
    for(mz_uint i=0;i<n;++i) {
        mz_zip_archive_file_stat stat{};
        require(mz_zip_reader_file_stat(&zip.reader,i,&stat));
        string path=stat.m_filename;
        require(mz_zip_reader_get_filename(&zip.reader,i,nullptr,0)==path.size()+1);
        valid_path(path);
        require(names.insert(lower(path)).second && !stat.m_is_encrypted && stat.m_is_supported);
        unsigned type=(stat.m_external_attr>>16)&0170000;
        if(stat.m_is_directory) {require(type==0 || type==0040000);continue;}
        require(!type || type==0100000);
        asset_type(path);
        require(stat.m_uncomp_size<=4194304 && stat.m_comp_size<=input.bytes.size() &&
                stat.m_uncomp_size<=200*stat.m_comp_size);
        total+=static_cast<size_t>(stat.m_uncomp_size);
        require(total<=16777216);
        auto& content=addon.files[path];
        content.resize(static_cast<size_t>(stat.m_uncomp_size));
        require(mz_zip_reader_extract_to_mem(&zip.reader,i,content.data(),content.size(),0));
    }
    addon.meta=metadata(addon.files);
    addon.meta["generation"]=input.sha256.substr(0,32);
    addon.meta["enabled"]=true;
    addon.meta["compatible"]=true;
    return addon;
}
}
