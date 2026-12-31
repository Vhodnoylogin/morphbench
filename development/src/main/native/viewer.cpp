#include "viewer.hpp"
#include "scene.hpp"
#include "analysis.hpp"
#include <NifFile.hpp>
#include <Skin.hpp>
#include <algorithm>
#include <cmath>
#include <set>
#include <sstream>
#define NOMINMAX
#include <windows.h>
#include <wincrypt.h>

namespace mb {
namespace {
using nlohmann::json;
using std::string;
template<class T> string encode(const std::vector<T>& values) {
    if (values.empty()) return {};
    if (values.size()>MAXDWORD/sizeof(T)) throw std::length_error("vertex buffer too large");
    auto size=static_cast<DWORD>(values.size()*sizeof(T));
    constexpr DWORD flags=CRYPT_STRING_BASE64|CRYPT_STRING_NOCRLF;
    DWORD length=0;
    auto ptr=reinterpret_cast<const BYTE*>(values.data());
    if (!CryptBinaryToStringA(ptr,size,flags,nullptr,&length)) throw std::runtime_error("base64 length");
    string result(length,0);
    if (!CryptBinaryToStringA(ptr,size,flags,result.data(),&length)) throw std::runtime_error("base64");
    result.resize(length);
    return result;
}
string filename(const std::filesystem::path& p) {
    auto s=p.filename().u8string();
    return string(s.begin(),s.end());
}
json target(const string& name,const std::vector<Point>& v) {
    auto a=v.front(),b=a;
    for(auto& p:v) for(int i=0;i<3;++i) {
        a[i]=std::min(a[i],p[i]);
        b[i]=std::max(b[i],p[i]);
    }
    Point centre{};
    float radius=0;
    for(int i=0;i<3;++i) centre[i]=(a[i]+b[i])/2;
    for(auto& p:v) {
        float d=0;
        for(int i=0;i<3;++i) d+=(p[i]-centre[i])*(p[i]-centre[i]);
        radius=std::max(radius,d);
    }
    return {{"name",name},{"centre",centre},{"radius",std::sqrt(radius)}};
}
template<class Index>
void field_data(json& data,const string& shape,const Field& f,const std::vector<Point>& base,const Topology& topology) {
    if(f.rows.empty()) return;
    std::vector<Index> indices;
    std::vector<Point> offsets;
    float top=0;
    for (auto& delta:f.rows) {
        if(delta.index>=base.size()) throw std::invalid_argument("morph index outside mesh");
        indices.push_back(static_cast<Index>(delta.index));
        offsets.push_back(delta.xyz);
        for(float x:delta.xyz) top=std::max(top,std::abs(x));
    }
    if(top==0) return;
    float scale=top/32767.f;
    double step=scale?double(scale):double(top)/32767;
    std::vector<int16_t> packed;
    bool exact=true;
    for(auto& row:offsets) for(float x:row) {
        auto q=static_cast<int16_t>(std::clamp(std::nearbyint(x/step),-32767.,32767.));
        packed.push_back(q);
        exact&=static_cast<float>(q*step)==x;
    }
    auto kind=sizeof(Index)==2?"u16":"u32";
    auto& d=data["deltas"][f.name][shape];
    d={{"indices",encode(indices)},{"indexType",kind},{"count",indices.size()},
       {"scale",step},{"offsets",encode(packed)}};
    if(!exact) d["exactOffsets"]=encode(offsets);
    const Layer layer{f,1};
    auto moved=deform(base,std::span(&layer,1));
    auto analysis=analyze(topology,base,moved);
    std::vector<float> strain(base.size());
    for(auto& e:analysis.edges) {
        strain[e.a]=std::max(strain[e.a],e.strain);
        strain[e.b]=std::max(strain[e.b],e.strain);
    }
    top=*std::max_element(strain.begin(),strain.end());
    if(top<=1e-6f) return;
    indices.clear();
    std::vector<uint8_t> values;
    for(size_t i=0;i<strain.size();++i) if(strain[i]>0) {
        indices.push_back(static_cast<Index>(i));
        values.push_back(static_cast<uint8_t>(std::nearbyint(255.f*strain[i]/top)));
    }
    data["strain"][f.name][shape]={{"indices",encode(indices)},{"indexType",kind},
        {"count",indices.size()},{"max",top},{"values",encode(values)}};
}
}
json payload(const std::filesystem::path& assets,const Model& model) {
    const auto& nif=model.nif;
    const auto& tri=model.tri;
    auto data=json::parse(read_input(assets).bytes);
    if(nif.empty()) return data;
    auto src=read_input(nif);
    std::istringstream stream(std::move(src.bytes),std::ios::binary);
    nifly::NifFile file;
    if(file.Load(stream)!=0) throw std::invalid_argument("invalid NIF");
    data["fileVisibility"]=file_visibility(file);
    data["fileVisibility"]["source"]=filename(nif);
    std::vector<ShapeFields> fields;
    json triName=nullptr,kind=nullptr;
    data["morphSource"]={{"nifSha256",src.sha256},{"triSha256",nullptr}};
    if(!tri.empty()) {
        auto morph=read_input(tri);
        fields=read_trip(morph.bytes);
        data["morphSource"]["triSha256"]=morph.sha256;
        triName=filename(tri);
        kind="TRIP";
    }
    json identities=json::object(),channels=json::object();
    std::set<string> names,bones,morphs;
    size_t count=0;
    for(auto* shape:file.GetShapes()) {
        auto name=shape->name.get();
        if(!names.insert(name).second) throw std::invalid_argument("duplicate shape");
        auto* verts=file.GetVertsForShape(shape);
        if(!verts || verts->empty()) throw std::invalid_argument("missing geometry");
        std::vector<Point> base;
        for(auto& v:*verts) base.push_back({v.x,v.y,v.z});
        count+=base.size();
        std::vector<nifly::Triangle> tris;
        shape->GetTriangles(tris);
        std::vector<Triangle> faces;
        for(auto& t:tris) faces.push_back({t.p1,t.p2,t.p3});
        auto topology=Topology::build(base,faces);
        if(!tri.empty()) {
            static_assert(sizeof(Point)==12 && sizeof(Triangle)==12);
            identities[name]={{"vertices",base.size()},{"triangles",faces.size()},{"block",file.GetBlockID(shape)},
                {"positions",sha256(std::as_bytes(std::span(base)))},{"topology",sha256(std::as_bytes(std::span(faces)))}};
            channels[name]=json::array();
        }
        bool compact=base.size()<65536;
        static_assert(sizeof(nifly::Triangle)==6);
        json row={{"name",name},{"vertices",encode(base)},{"vertexCount",base.size()},
                  {"triangles",compact?encode(tris):encode(faces)},{"indexType",compact?"u16":"u32"},
                  {"addonFrame",{{"shapeBlock",file.GetBlockID(shape)},{"nifSha256",src.sha256}}}};
        std::vector<int16_t> key(base.size(),-1);
        std::vector<float> best(base.size());
        std::vector<string> order,held;
        if(auto* skin=file.GetHeader().GetBlock<nifly::NiBoneContainer>(shape->SkinInstanceRef())) {
            uint32_t i=0;
            for(auto& ref:skin->boneRefs) {
                auto* node=file.GetHeader().GetBlock(ref);
                if(!node || i>INT16_MAX) throw std::invalid_argument("invalid bone palette");
                order.push_back(node->name.get());
                bones.insert(order.back());
                std::unordered_map<uint16_t,float> weights;
                file.GetShapeBoneWeights(shape,i,weights);
                for(auto [v,w]:weights) if(w>best.at(v)) {
                    key[v]=static_cast<int16_t>(i);
                    best[v]=w;
                }
                ++i;
            }
        }
        std::vector<size_t> used(order.size());
        for(auto k:key) if(k>=0) ++used[k];
        for(size_t i=0;i<order.size();++i) if(used[i]>=data.at("settings").at("boneMinVertices").get<size_t>()) held.push_back(order[i]);
        row["boneKey"]=encode(key);
        row["boneNames"]=order;
        row["heldBones"]=held;
        data["shapes"].push_back(std::move(row));
        data["targets"]["shapes"].push_back(target(name,base));
        for(auto& group:fields) if(group.name==name) for(auto& f:group.fields) {
            channels[name].push_back(f.name);
            morphs.insert(f.name);
            if(compact) field_data<uint16_t>(data,name,f,base,topology);
            else field_data<uint32_t>(data,name,f,base,topology);
        }
    }
    for(const auto& group:fields) if(!names.contains(group.name)) data["unmatchedShapes"].push_back(group.name);
    if(!tri.empty() && morphs.empty()) throw std::invalid_argument("no matching morph shapes");
    auto& shapes=data.at("shapes");
    std::sort(shapes.begin(),shapes.end(),[](const json& a,const json& b){return a.at("name")<b.at("name");});
    if(!tri.empty()) data["fieldSource"]={{"fields",channels},{"identity",{{"format","morphbench.fields"},
        {"version",1},{"basis","built"},{"sources",data["morphSource"]},{"shapes",identities}}}};
    data["morphs"]=morphs;
    data["names"]["nif"]=filename(nif);
    data["names"]["tri"]=triName;
    data["summary"]={{"nif",filename(nif)},{"tri",triName},{"triKind",kind},{"shapes",names.size()},
        {"vertices",count},{"bones",bones.size()},{"morphs",morphs.size()},{"skeleton",nullptr},
        {"ragdoll",nullptr},{"colliders",0}};
    attach_slots(data,model.skeleton,model.slots,model.hkx);
    auto canonical=std::filesystem::absolute(nif).lexically_normal().make_preferred().wstring();
    int size=LCMapStringEx(LOCALE_NAME_INVARIANT,LCMAP_LOWERCASE,canonical.c_str(),-1,nullptr,0,nullptr,nullptr,0);
    std::wstring lower(size,L'\0');
    if(!size || !LCMapStringEx(LOCALE_NAME_INVARIANT,LCMAP_LOWERCASE,canonical.c_str(),-1,lower.data(),size,nullptr,nullptr,0))
        throw std::runtime_error("invalid NIF path");
    lower.pop_back();
    auto bytes=std::filesystem::path(lower).u8string();
    data["physics"]["nifIdentity"]={{"id",sha256(std::as_bytes(std::span(bytes)))},{"name",filename(nif)}};
    data["morphBinding"]=data.at("morphSource");
    data["morphBinding"]["status"]=tri.empty()?"none":"explicit";
    mesh_guides(data,describe_graph(file));
    return data;
}
string viewer_html(const std::filesystem::path& assets,const json& data) {
    auto path=assets;
    auto html=read_input(path.replace_extension(".html")).bytes;
    constexpr std::string_view token="__MB_DATA__";
    auto pos=html.find(token);
    if(pos==string::npos) throw std::invalid_argument("missing viewer slot");
    auto bytes=data.dump();
    string result=html.substr(0,pos);
    result.reserve(html.size()+bytes.size());
    for(auto c:bytes) {
        if(c=='<') result+="\\u003c";
        else result+=c;
    }
    result.append(html,pos+token.size());
    return result;
}
}
