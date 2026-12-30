#include "physics_frames.hpp"
#include "frame.hpp"
#include <charconv>
#include <limits>
#define NOMINMAX
#include <windows.h>
#include <shlwapi.h>
#include <xmllite.h>
#include <wrl/client.h>

namespace mb {
namespace {
using nlohmann::json;
using Microsoft::WRL::ComPtr;
void checked(HRESULT hr) {
    if (hr!=S_OK) throw std::invalid_argument("invalid FSMP XML");
}
std::wstring attribute(IXmlReader* reader,const wchar_t* name) {
    checked(reader->MoveToAttributeByName(name,nullptr));
    const wchar_t* text=nullptr;
    UINT length=0;
    checked(reader->GetValue(&text,&length));
    std::wstring result(text,length);
    checked(reader->MoveToElement());
    return result;
}
std::string utf8(const std::wstring& value) {
    auto n=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,value.c_str(),-1,nullptr,0,nullptr,nullptr);
    if (n<2) throw std::invalid_argument("empty XML value");
    std::string out(n,0);
    if (!WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,value.c_str(),-1,out.data(),n,nullptr,nullptr))
        throw std::invalid_argument("invalid XML string");
    out.pop_back();
    return out;
}
double scalar(IXmlReader* reader,const wchar_t* axis) {
    auto value=utf8(attribute(reader,axis));
    auto start=value.data(),end=start+value.size();
    if (*start=='+') ++start;
    double v;
    auto [p,err]=std::from_chars(start,end,v);
    if (err!=std::errc() || p!=end || !std::isfinite(v)) throw std::invalid_argument("invalid XML number");
    return v;
}
frame::Vec xyz(IXmlReader* r) {
    return {scalar(r,L"x"),scalar(r,L"y"),scalar(r,L"z")};
}
void basis(IXmlReader* r,frame::Matrix& m) {
    auto [x,y,z]=xyz(r);
    double w=scalar(r,L"w");
    double n=std::sqrt(x*x+y*y+z*z+w*w);
    if(!std::isfinite(n) || !n) throw std::invalid_argument("invalid quaternion");
    x/=n;y/=n;z/=n;w/=n;
    m[0]={1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),m[0][3]};
    m[1]={2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),m[1][3]};
    m[2]={2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y),m[2][3]};
}
}
namespace {
json parse_system(const Input& xml,bool validateOnly) {
    if(xml.bytes.size()>UINT_MAX) throw std::length_error("large XML");
    ComPtr<IStream> stream;
    stream.Attach(SHCreateMemStream(reinterpret_cast<const BYTE*>(xml.bytes.data()),static_cast<UINT>(xml.bytes.size())));
    if(!stream) throw std::bad_alloc();
    ComPtr<IXmlReader> reader;
    checked(CreateXmlReader(__uuidof(IXmlReader),reinterpret_cast<void**>(reader.GetAddressOf()),nullptr));
    checked(reader->SetProperty(XmlReaderProperty_DtdProcessing,DtdProcessing_Prohibit));
    checked(reader->SetInput(stream.Get()));
    json rows=json::array(),row;
    frame::Matrix local{};
    XmlNodeType type;
    HRESULT hr;
    bool system=false, inFrame=false, hasBasis=false, hasOrigin=false;
    while((hr=reader->Read(&type))==S_OK) {
        if(validateOnly) {
            if(type==XmlNodeType_Element) {
                UINT level;
                checked(reader->GetDepth(&level));
                if(level==0) {
                    const wchar_t* root;
                    checked(reader->GetQualifiedName(&root,nullptr));
                    system=std::wstring_view(root)==L"system";
                }
            }
            continue;
        }
        if(type!=XmlNodeType_Element && type!=XmlNodeType_EndElement) continue;
        const wchar_t* tag;
        UINT depth;
        checked(reader->GetDepth(&depth));
        checked(reader->GetQualifiedName(&tag,nullptr));
        std::wstring_view name(tag);
        if(type==XmlNodeType_EndElement) {
            if(name==L"frameInA" || name==L"frameInB") inFrame=false;
            if(name==L"generic-constraint" && !row.is_null()) {
                if(!row.contains("source")) throw std::invalid_argument("missing explicit frame");
                row["local"]=local;
                rows.push_back(std::move(row));
                row=nullptr;
            }
            continue;
        }
        if(depth==0) system=name==L"system";
        if(name==L"generic-constraint" && depth!=1) throw std::invalid_argument("nested joint");
        if(depth==1 && name==L"generic-constraint") {
            if(reader->IsEmptyElement()) throw std::invalid_argument("empty joint");
            row={{"a",utf8(attribute(reader.Get(),L"bodyA"))},{"b",utf8(attribute(reader.Get(),L"bodyB"))}};
            local={{{1,0,0,0},{0,1,0,0},{0,0,1,0},{0,0,0,1}}};
            hasBasis=hasOrigin=inFrame=false;
        } else if(!row.is_null() && depth==2) {
            if(name==L"frameInA" || name==L"frameInB") {
                if(row.contains("source")) throw std::invalid_argument("ambiguous joint");
                row["source"]=name==L"frameInA"?"frameInA":"frameInB";
                inFrame=!reader->IsEmptyElement();
            } else if(name==L"linearLowerLimit" || name==L"linearUpperLimit" ||
                      name==L"angularLowerLimit" || name==L"angularUpperLimit") {
                auto key=utf8(std::wstring(name));
                if(row.contains(key)) throw std::invalid_argument("ambiguous limit");
                row[key]=xyz(reader.Get());
            }
        } else if(inFrame && depth==3) {
            if(name==L"origin" && !hasOrigin) {
                auto point=xyz(reader.Get());
                for(int i=0;i<3;++i) local[i][3]=point[i];
                hasOrigin=true;
            } else if(name==L"basis" && !hasBasis) {
                basis(reader.Get(),local);
                hasBasis=true;
            } else throw std::invalid_argument("unsupported joint frame");
        }
    }
    if(hr!=S_FALSE || !system) throw std::invalid_argument("invalid FSMP system");
    return rows;
}
}
json fsmp_joints(const Input& xml) { return parse_system(xml,false); }
void validate_xml(const Input& xml) { parse_system(xml,true); }
}
