#include "addon_store.hpp"
#define NOMINMAX
#include <windows.h>

namespace mb {
namespace {
using std::string;
using nlohmann::json;
namespace fs=std::filesystem;
void check(bool value) {
    if(!value) throw std::runtime_error("plugin store conflict or invalid package");
}
json read_state(const fs::path& folder) {
    auto path=folder/L"native-state.json";
    if(!fs::exists(path)) return {{"version",1},{"plugins",json::object()}};
    check(fs::file_size(path)<=1048576);
    auto data=json::parse(read_input(path).bytes);
    check(data.at("version")==1 && data.at("plugins").is_object());
    return data;
}
struct Lock {
    HANDLE handle;
    explicit Lock(const fs::path& folder) : handle(CreateFileW((folder/L"native.lock").c_str(),
        GENERIC_WRITE,0,nullptr,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr)) {
        check(handle!=INVALID_HANDLE_VALUE);
    }
    ~Lock(){CloseHandle(handle);}
};
}
AddonStore::AddonStore(const fs::path& root,const std::vector<fs::path>& packages)
    :folder(root),state(read_state(folder)) {
    for(auto& [id,config]:state.at("plugins").items()) {
        auto hash=config.at("sha256").get<string>();
        check(hash.size()==64 && hash.find_first_not_of("0123456789abcdef")==string::npos);
        auto archive=folder/(hash+".zip");
        check(fs::file_size(archive)<=16777216);
        auto input=read_input(archive);
        check(input.sha256==hash);
        auto plugin=read_addon(input);
        check(plugin.meta.at("id")==id);
        plugin.meta["enabled"]=config.at("enabled").get<bool>();
        entries.emplace(id,std::move(plugin));
    }
    for(auto& package:packages) {
        check(fs::file_size(package)<=16777216);
        auto plugin=read_addon(read_input(package));
        auto id=plugin.meta.at("id").get<string>();
        check(entries.emplace(id,std::move(plugin)).second);
    }
}
json AddonStore::list() const {
    json rows=json::array();
    for(auto& [id,plugin]:entries) rows.push_back(plugin.meta);
    auto dir=folder.u8string();
    return {{"directory",string(dir.begin(),dir.end())},{"addons",rows},{"discoveryErrors",json::array()}};
}
const Addon& AddonStore::enabled(const string& id) const {
    const auto& addon=entries.at(id);
    check(addon.meta.at("enabled")==true);
    return addon;
}
void AddonStore::save(json next,const Input* input) {
    fs::create_directories(folder);
    Lock lock(folder);
    check(state==read_state(folder));
    auto bytes=next.dump();
    check(bytes.size()<=1048576);
    fs::path created;
    try {
        if(input) {
            auto archive=folder/(input->sha256+".zip");
            if(!fs::exists(archive)) {
                write_new(archive,input->bytes);
                created=archive;
            }
            check(fs::file_size(archive)==input->bytes.size() && read_input(archive).sha256==input->sha256);
        }
        auto temp=folder/(L"state-"+std::to_wstring(GetCurrentProcessId())+L"-"+std::to_wstring(GetTickCount64())+L".tmp");
        write_new(temp,bytes);
        if(!MoveFileExW(temp.c_str(),(folder/L"native-state.json").c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)) {
            DeleteFileW(temp.c_str());
            throw std::runtime_error("plugin state write failed");
        }
    } catch(...) {
        if(!created.empty()) DeleteFileW(created.c_str());
        throw;
    }
    state=std::move(next);
}
json AddonStore::upload(string bytes,bool update) {
    Input input{std::move(bytes),{}};
    input.sha256=sha256(std::as_bytes(std::span(input.bytes)));
    auto plugin=read_addon(input);
    auto id=plugin.meta.at("id").get<string>();
    check(update==entries.contains(id));
    if(update) check(state.at("plugins").contains(id) && !entries.at(id).meta.at("enabled").get<bool>());
    plugin.meta["enabled"]=false;
    auto next=state;
    next["plugins"][id]={{"sha256",input.sha256},{"enabled",false}};
    save(std::move(next),&input);
    entries[id]=std::move(plugin);
    return entries.at(id).meta;
}
json AddonStore::toggle(const json& request) {
    auto id=request.at("id").get<string>();
    auto value=request.at("enabled").get<bool>();
    check(request.size()==2 && entries.contains(id));
    if(state.at("plugins").contains(id)) {
        auto next=state;
        next["plugins"][id]["enabled"]=value;
        save(std::move(next));
    }
    entries.at(id).meta["enabled"]=value;
    return list();
}
}
