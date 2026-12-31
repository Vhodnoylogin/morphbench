#include "addon_store.hpp"
#include <charconv>
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include "session.hpp"
#include "config_fields.hpp"
#include <iostream>
#include <sstream>
#include <algorithm>

namespace mb {
namespace {
using std::string;
using std::string_view;
using nlohmann::json;
struct Winsock {
    Winsock(){
        WSADATA data{};
        if(WSAStartup(MAKEWORD(2,2),&data)) throw std::runtime_error("WSAStartup");
    }
    ~Winsock(){WSACleanup();}
};
struct Socket {
    SOCKET fd;
    ~Socket(){if(fd!=INVALID_SOCKET) closesocket(fd);}
    bool send_all(string_view bytes) const {
        while(!bytes.empty()) {
            int n=send(fd,bytes.data(),int(std::min<size_t>(bytes.size(),65536)),0);
            if(n<=0) return false;
            bytes.remove_prefix(n);
        }
        return true;
    }
    void reply(string_view status,string_view mime,string_view body,string_view policy={}) const {
        std::ostringstream head;
        head<<"HTTP/1.1 "<<status<<"\r\nContent-Type: "<<mime<<"\r\nContent-Length: "<<body.size()
            <<"\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff";
        if(policy.empty()) head<<"\r\nX-Frame-Options: DENY\r\nCross-Origin-Resource-Policy: same-origin";
        else head<<"\r\nContent-Security-Policy: "<<policy;
        head<<"\r\nConnection: close\r\n\r\n";
        if(send_all(head.str())) send_all(body);
        shutdown(fd,SD_SEND);
        if(status=="403 Forbidden") {
            DWORD wait=100;
            setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,reinterpret_cast<char*>(&wait),sizeof wait);
            char discard[4096];
            for(int i=0;i<4 && recv(fd,discard,sizeof discard,0)>0;++i) {}
        }
    }
};
string lower(string s) {
    for(char& c:s) if(c>='A' && c<='Z') c=char(c+'a'-'A');
    return s;
}
string route(const Socket& peer,const string& host,string& body) {
    string buffer;
    auto start=GetTickCount64();
    while(buffer.size()<16384 && GetTickCount64()-start<5000) {
        char chunk[2048];
        int n=recv(peer.fd,chunk,sizeof(chunk),0);
        if(n<=0) return {};
        buffer.append(chunk,n);
        if(buffer.find("\r\n\r\n")!=string::npos) break;
    }
    auto boundary=buffer.find("\r\n\r\n");
    if(boundary==string::npos || boundary>16380) return {};
    std::istringstream input(buffer.substr(0,boundary+4));
    string line;
    std::getline(input,line);
    bool post=line.starts_with("POST ");
    size_t prefix=post?5:4;
    if((!post && !line.starts_with("GET ")) || !line.ends_with(" HTTP/1.1\r") || line.size()<prefix+11) return {};
    string path=line.substr(prefix,line.size()-prefix-10);
    std::map<string,string> headers;
    while(std::getline(input,line) && line!="\r") {
        auto i=line.find(':');
        if(i==string::npos || !i || line.back()!='\r') return {};
        line.pop_back();
        string v=line.substr(i+1);
        v.erase(0,v.find_first_not_of(" \t"));
        if(!headers.emplace(lower(line.substr(0,i)),v).second) return {};
    }
    if(headers["host"]!=host || headers.contains("transfer-encoding")) return {};
    if(!post && (path.starts_with("/addon-assets/") || path=="/web/addon-sdk.js"))
        return buffer.size()==boundary+4 && !headers.contains("content-length")?path:string{};
    if((headers.contains("origin") && headers["origin"]!="http://"+host)
        || lower(headers["sec-fetch-dest"])=="iframe"
        || (headers.contains("sec-fetch-site") && headers["sec-fetch-site"]!="none" && headers["sec-fetch-site"]!="same-origin"))
        return {};
    body=buffer.substr(boundary+4);
    if(!post) return body.empty() && !headers.contains("content-length")?path:string{};
    bool upload=path=="/api/addons/install" || path=="/api/addons/update";
    if(headers["origin"]!="http://"+host || lower(headers["content-type"])!=(upload?"application/zip":"application/json")) return {};
    const auto& length=headers["content-length"];
    size_t size=0;
    auto end=length.data()+length.size();
    auto parsed=std::from_chars(length.data(),end,size);
    if(parsed.ec!=std::errc() || parsed.ptr!=end || !size || size>(upload?16777216u:8388608u) || body.size()>size) return {};
    while(body.size()<size) {
        if(GetTickCount64()-start>=10000) return {};
        char chunk[8192];
        int n=recv(peer.fd,chunk,int(std::min(sizeof chunk,size-body.size())),0);
        if(n<=0) return {};
        body.append(chunk,n);
    }
    return path;
}
}
void serve(const std::filesystem::path& assets,const std::vector<Model>& models,unsigned short port,
           std::stop_token stop,std::function<void(unsigned short)> ready,const std::vector<std::filesystem::path>& packages,const std::filesystem::path& store) {
    Winsock app;
    Socket listener{socket(AF_INET,SOCK_STREAM,IPPROTO_TCP)};
    sockaddr_in address{};
    address.sin_family=AF_INET;
    address.sin_port=htons(port);
    address.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    int len=sizeof address;
    BOOL exclusive=TRUE;
    if(listener.fd==INVALID_SOCKET ||
       setsockopt(listener.fd,SOL_SOCKET,SO_EXCLUSIVEADDRUSE,reinterpret_cast<char*>(&exclusive),sizeof exclusive)
       || bind(listener.fd,reinterpret_cast<sockaddr*>(&address),len) || listen(listener.fd,8)
       || getsockname(listener.fd,reinterpret_cast<sockaddr*>(&address),&len))
        throw std::runtime_error("cannot bind loopback listener");
    string host="127.0.0.1:"+std::to_string(ntohs(address.sin_port));
    AddonStore plugins(store.empty()?assets.parent_path().parent_path()/"plugins":store,packages);
    auto sdk=read_input(assets.parent_path()/"addon-sdk.js").bytes;
    json entries=json::array();
    for(auto& m:models) {
        auto slash=m.name.rfind('/');
        auto file=m.tri.filename().u8string();
        entries.push_back({{"index",entries.size()},{"tri",m.tri.empty()?json(nullptr):json(string(file.begin(),file.end()))},
            {"name",m.name},{"nif",m.name},{"folder",slash==string::npos?"":m.name.substr(0,slash)},
            {"file",m.name.substr(slash+1)},{"kind",m.tri.empty()?json(nullptr):json("TRIP")}});
    }
    json env={{"pid",GetCurrentProcessId()},{"native",true},{"readOnly",true},{"root","."}};
    auto load=[&](const Model& m) {
        auto data=payload(assets,m.nif,m.tri);
        attach_slots(data,m.skeleton,m.slots,m.hkx);
        data["summary"]["nif"]=m.name;
        data["server"]={{"catalog",entries},{"root","."},{"withMorphs",false},{"error",nullptr},
            {"environment",env},{"skeletonOverride",nullptr},{"hkxOverride",nullptr}};
        return data;
    };
    auto data=load(models.at(0));
    auto current=models.front().name;
    if(ready) ready(ntohs(address.sin_port));
    else std::cout<<"http://"<<host<<"/"<<std::endl;
    while(!stop.stop_requested()) {
        fd_set incoming{};
        FD_SET(listener.fd,&incoming);
        timeval wait{0,150000};
        int count=select(0,&incoming,nullptr,nullptr,&wait);
        if(count==SOCKET_ERROR) throw std::runtime_error("listener wait failed");
        if(!count) continue;
        Socket peer{accept(listener.fd,nullptr,nullptr)};
        if(peer.fd==INVALID_SOCKET) throw std::runtime_error("accept failed");
        DWORD timeout=3000;
        if(setsockopt(peer.fd,SOL_SOCKET,SO_RCVTIMEO,reinterpret_cast<char*>(&timeout),sizeof timeout)
           || setsockopt(peer.fd,SOL_SOCKET,SO_SNDTIMEO,reinterpret_cast<char*>(&timeout),sizeof timeout)) continue;
        string body;
        auto path=route(peer,host,body);
        constexpr auto mime="application/json; charset=utf-8";
        string name;
        try { name=selected_name(path); }
        catch(const std::invalid_argument&) {peer.reply("400 Bad Request",mime,"{}"); continue;}
        if(path.empty()) peer.reply("403 Forbidden",mime,"{}");
        else if(!body.empty()) {
            if(path=="/api/addons/install" || path=="/api/addons/update" || path=="/api/addons/enabled") {
                try {
                    auto result=path=="/api/addons/enabled"?plugins.toggle(json::parse(body)):
                        plugins.upload(std::move(body),path=="/api/addons/update");
                    peer.reply("200 OK",mime,result.dump());
                } catch(const std::exception&) {
                    peer.reply("422 Unprocessable Content",mime,R"({"error":"Check package, disabled state and registry permissions"})");
                }
                continue;
            }
            if(path=="/api/physics/import") {
                try {peer.reply("200 OK",mime,import_document(json::parse(body)).dump());}
                catch(const std::exception&) {peer.reply("422 Unprocessable Content",mime,R"({"error":"Invalid physics document"})");}
                continue;
            }
            if(path!="/api/workspace/skeleton") {peer.reply("404 Not Found",mime,"{}");continue;}
            try {
                auto model=std::find_if(models.begin(),models.end(),[&](auto& m){return m.name==current;});
                auto bytes=skeleton_export(*model,data,json::parse(body));
                peer.reply("200 OK","application/octet-stream",bytes);
            } catch(const std::exception&) {
                peer.reply("422 Unprocessable Content",mime,R"({"error":"Invalid edits or stale skeleton"})");
            }
        }
        else if(path=="/" || path=="/api/payload" || path=="/api/preview-payload") {
            if(name.empty()) name=current;
            auto model=std::find_if(models.begin(),models.end(),[&](auto& m){return m.name==name;});
            if(model==models.end()) {peer.reply("404 Not Found",mime,"{}"); continue;}
            try {
                if(path=="/api/preview-payload") {
                    peer.reply("200 OK",mime,(name==current?data.dump():load(*model).dump()));
                    continue;
                }
                if(name!=current) {data=load(*model); current=name;}
                if(path=="/") peer.reply("200 OK","text/html; charset=utf-8",viewer_html(assets,data));
                else peer.reply("200 OK",mime,data.dump());
            } catch(const std::exception&) {peer.reply("422 Unprocessable Content",mime,"{}");}
        }
        else if(path=="/api/catalog") peer.reply("200 OK",mime,entries.dump());
        else if(path=="/api/environment") peer.reply("200 OK",mime,env.dump());
        else if(path=="/api/addons") peer.reply("200 OK",mime,plugins.list().dump());
        else if(path=="/web/addon-sdk.js" && !sdk.empty())
            peer.reply("200 OK","application/javascript",sdk,"default-src 'none'; sandbox");
        else if(path.starts_with("/addon-assets/")) {
            try {
                const auto pos=path.find('/',14);
                auto id=path.substr(14,pos-14);
                auto& addon=plugins.enabled(id);
                auto prefix="/addon-assets/"+id+"/"+addon.meta.at("generation").get<string>()+"/";
                if(!path.starts_with(prefix)) throw std::invalid_argument("generation");
                auto key=path.substr(prefix.size());
                auto url="http://"+host+prefix;
                auto policy="default-src 'none'; script-src "+url+" http://"+host+
                    "/web/addon-sdk.js 'unsafe-inline' 'wasm-unsafe-eval'; style-src "+url+
                    " 'unsafe-inline'; img-src "+url+" data:; connect-src 'none'; form-action 'none'; base-uri 'none'; "
                    "frame-src 'none'; object-src 'none'; sandbox allow-scripts";
                peer.reply("200 OK",asset_type(key),addon.files.at(key),policy);
            } catch(const std::exception&) {peer.reply("404 Not Found",mime,"{}");}
        }
        else if(path=="/favicon.ico") peer.reply("204 No Content","image/x-icon","");
        else peer.reply("404 Not Found",mime,"{}");
    }
}
}
