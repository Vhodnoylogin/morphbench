#include "physics_frames.hpp"
#include "scene.hpp"
#include "session.hpp"
#include "addon.hpp"
#define NOMINMAX
#include <windows.h>
#include "export.hpp"
#include "physics/ppb/settings.hpp"
#include "physics/ppb/tuning.hpp"
#include "config_fields.hpp"
#include <iostream>

namespace {
int usage() {
    std::cerr << "usage: Morphbench scene file.nif [--weights] [--out new.json]\n"
                 "       Morphbench fsmp-frames skeleton.nif skeleton.hkx joints.json|source.xml [--mesh body.nif] [--out new.json]\n"
                 "       Morphbench havok skeleton.nif [--hkx skeleton.hkx] [--out new.json]\n"
                 "       Morphbench cbpc skeleton.nif config.txt weight [--out new.json]\n"
                 "       Morphbench export-ppb skeleton.nif --bone name --out new.txt\n"
                 "       Morphbench export-fsmp|export-cbpc chains.json --out new-file\n"
                 "       Morphbench ppb-settings profile.json\n"
                 "       Morphbench ppb-fields tuning.txt | edit-ppb tuning.txt changes.json --out new.txt\n"
                 "       Morphbench config-fields source.xml|source.txt [--out new.json]\n"
                 "       Morphbench edit-config source.xml|source.txt changes.json --out new-file\n"
                 "       Morphbench serve model.nif [--tri body.tri] [--ru] [--port number]\n"
                 "       Morphbench web|payload|png model.nif [--tri body.tri] [--ru] --out new-file\n"
                 "       Morphbench rig|tri input [--out new.json]\n"
                 "       Morphbench edit-nif|edit-tri input request.json --out new-file\n";
    return 2;
}
}

int wmain(int argc, wchar_t** argv) {
    if(argc==1 || ((argc==2 || (argc==4 && std::wstring_view(argv[2])==L"--check" && *argv[3])) && std::wstring_view(argv[1])==L"window")) {
        wchar_t path[32768];
        auto size=GetModuleFileNameW(nullptr,path,32768);
        if(!size || size>=32768) return 1;
        return mb::window(std::filesystem::path(path).parent_path()/"viewer",argc==4?argv[3]:L"");
    }
    if(argc < 3) return usage();
    std::wstring_view cmd(argv[1]);
    try {
        if(cmd==L"addon" && argc==3) {
            std::cout<<mb::read_addon(mb::read_input(argv[2])).meta.dump()<<std::endl;
            return 0;
        }
        if (cmd==L"web" || cmd==L"payload" || cmd==L"serve" || cmd==L"png") {
            wchar_t path[32768];
            auto len=GetModuleFileNameW(nullptr,path,32768);
            if (!len || len>=32768) throw std::runtime_error("missing application path");
            std::vector<std::filesystem::path> packages;
            bool ru=false;
            unsigned short port=0;
            std::filesystem::path tri,out,options,manifest,skeleton,slots,mapping,store;
            for(int i=3;i<argc;++i) {
                std::wstring_view arg=argv[i];
                if(arg==L"--tri" && tri.empty() && i+1<argc) tri=argv[++i];
                else if(arg==L"--out" && out.empty() && i+1<argc) out=argv[++i];
                else if(arg==L"--skeleton" && cmd!=L"png" && skeleton.empty() && i+1<argc) skeleton=argv[++i];
                else if(arg==L"--hkx" && cmd!=L"png" && mapping.empty() && i+1<argc) mapping=argv[++i];
                else if(arg==L"--slots" && cmd!=L"png" && slots.empty() && i+1<argc) slots=argv[++i];
                else if(arg==L"--addon-store" && cmd==L"serve" && store.empty() && i+1<argc) store=argv[++i];
                else if(arg==L"--addon" && cmd==L"serve" && i+1<argc) packages.emplace_back(argv[++i]);
                else if(arg==L"--catalog" && cmd==L"serve" && manifest.empty() && i+1<argc) manifest=argv[++i];
                else if(arg==L"--port" && cmd==L"serve" && i+1<argc) {
                    std::wstring value=argv[++i];
                    if(value.empty() || value.size()>5 || value.find_first_not_of(L"0123456789")!=std::wstring::npos || std::stoi(value)>65535) return usage();
                    port=static_cast<unsigned short>(std::stoi(value));
                }
                else if(arg==L"--options" && cmd==L"png" && options.empty() && i+1<argc) options=argv[++i];
                else if(arg==L"--ru" && !ru) ru=true;
                else return usage();
            }
            if(cmd!=L"payload" && out.empty()!=(cmd==L"serve")) return usage();
            if(cmd==L"png") {
                auto cfg=options.empty()?nlohmann::json::object():nlohmann::json::parse(mb::read_input(options).bytes);
                mb::write_new(out,mb::render_png(argv[2],tri,cfg));
                return 0;
            }
            auto assets=std::filesystem::path(path).parent_path()/"viewer"/(ru?"ru.json":"en.json");
            if(cmd==L"serve") {
                auto models=mb::catalog(argv[2],tri,manifest);
                models.front().skeleton=skeleton;
                models.front().slots=slots;
                models.front().hkx=mapping;
                mb::serve(assets,models,port,{},{},packages,store);
                return 0;
            }
            auto data=mb::payload(assets,mb::Model{"",argv[2],tri,skeleton,slots,mapping});
            if(out.empty()) return (std::cout<<data.dump()<<std::endl)?0:1;
            mb::write_new(out,cmd==L"web"?mb::viewer_html(assets,data):data.dump());
            return 0;
        }
        if(cmd==L"ppb-settings" && argc==3) {
            auto profile=nlohmann::json::parse(mb::read_input(argv[2]).bytes);
            auto source=mb::import_document({{"kind","ppb"},{"text",profile.at("tuning")}});
            std::cout<<mb::PpbSettings::resolve(source.at("document").at("controls"),
                profile.at("settings"),profile.at("choices")).dump()<<std::endl;
            return 0;
        }
        if(cmd==L"export-ppb") {
            if(argc!=7 || std::wstring_view(argv[3])!=L"--bone" || std::wstring_view(argv[5])!=L"--out") return usage();
            auto name=std::filesystem::path(argv[4]).u8string();
            mb::write_new(argv[6],mb::ppb_source(mb::inspect_scene(argv[2],false,true),
                std::string(name.begin(),name.end())));
            return 0;
        }
        if (cmd==L"export-fsmp" || cmd==L"export-cbpc") {
            if (argc!=5 || std::wstring_view(argv[3])!=L"--out" || !*argv[4]) return usage();
            auto request=nlohmann::json::parse(mb::read_input(argv[2]).bytes);
            auto& rows=request.at("rows");
            auto& config=request.at("config");
            auto result=cmd==L"export-fsmp"?mb::fsmp_xml(rows,config):mb::cbpc_files(rows,config).dump(2);
            mb::write_new(argv[4],result);
            return 0;
        }
        bool xml=false;
        bool ppb=cmd==L"ppb-fields" || cmd==L"edit-ppb";
        if(ppb) cmd=cmd==L"ppb-fields"?L"config-fields":L"edit-config";
        if(cmd==L"edit-config" || cmd==L"config-fields") {
            auto ext=std::filesystem::path(argv[2]).extension();
            xml=!ppb && _wcsicmp(ext.c_str(),L".xml")==0;
            if(!xml && _wcsicmp(ext.c_str(),L".txt")!=0) return usage();
        }
        if (cmd == L"edit-nif" || cmd == L"edit-tri" || cmd==L"edit-config") {
            if (argc!=6 || std::wstring_view(argv[4])!=L"--out" || !*argv[5]) return usage();
            auto request=nlohmann::json::parse(mb::read_input(argv[3]).bytes);
            auto input=mb::read_input(argv[2]);
            auto result=cmd==L"edit-config"?mb::edit_config(input,xml,request,ppb):
                mb::apply_edits(std::move(input),request,cmd==L"edit-nif");
            mb::write_new(argv[5],result);
            return 0;
        }
        const bool physics=cmd==L"fsmp-frames" || cmd==L"cbpc";
        if (physics && argc<5) return usage();
        if (!physics && cmd!=L"config-fields" && cmd!=L"havok" && cmd!=L"scene" && cmd!=L"rig" && cmd!=L"tri") return usage();
        bool weights = false;
        std::filesystem::path out,hkx,mesh;
        for (int i = physics?5:3; i < argc; ++i) {
            std::wstring_view arg = argv[i];
            if (arg == L"--weights" && !weights && cmd==L"scene") weights = true;
            else if (arg==L"--mesh" && cmd==L"fsmp-frames" && mesh.empty() && i+1<argc && *argv[i+1]) mesh=argv[++i];
            else if (arg==L"--hkx" && cmd==L"havok" && hkx.empty() && i+1<argc && *argv[i+1]) hkx=argv[++i];
            else if (arg == L"--out" && out.empty() && i+1 < argc && *argv[i+1]) out = argv[++i];
            else return usage();
        }
        nlohmann::json result;
        if(cmd==L"config-fields") result=mb::config_fields(mb::read_input(argv[2]),xml,ppb);
        else if (cmd==L"havok") {
            mb::Input source;
            if (!hkx.empty()) source=mb::read_input(hkx);
            result=mb::havok(mb::inspect_scene(argv[2],false,true),hkx.empty()?nullptr:&source);
        } else if (physics) {
            auto scene=mb::inspect_scene(argv[2],false);
            auto source=mb::read_input(argv[3]);
            if (cmd==L"cbpc") {
                size_t end;
                auto weight=std::stod(argv[4],&end);
                if (end!=std::wstring_view(argv[4]).size()) return usage();
                result=mb::contacts(scene,source,weight);
            } else {
                auto input=mb::read_input(argv[4]);
                auto joints=_wcsicmp(std::filesystem::path(argv[4]).extension().c_str(),L".xml")==0
                    ?mb::fsmp_joints(input):nlohmann::json::parse(input.bytes);
                result=mb::physics_frames(scene,source,joints,mesh.empty()?nlohmann::json(nullptr):
                    mb::inspect_scene(mesh,false),argv[4]);
                result["sourceSha256"]=input.sha256;
                result["requests"]=std::move(joints);
            }
        } else result=cmd==L"scene" ? mb::inspect_scene(argv[2], weights)
                   : cmd==L"rig" ? mb::inspect_rig(mb::read_input(argv[2]))
                                  : mb::inspect_tri(mb::read_input(argv[2]));
        auto report = result.dump() + "\n";
        if (!out.empty()) mb::write_new(out, report);
        else std::cout << report;
        return std::cout ? 0 : 1;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
