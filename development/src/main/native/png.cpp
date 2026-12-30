#include "viewer.hpp"
#include "analysis.hpp"
#include <NifFile.hpp>
#include <sstream>
#include <set>
#include <numbers>
#define NOMINMAX
#include <windows.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <shlwapi.h>

namespace mb {
namespace {
using Microsoft::WRL::ComPtr;
void check(HRESULT hr) {
    if(FAILED(hr)) throw std::runtime_error("PNG codec failed");
}
struct Apartment {
    Apartment(){check(CoInitializeEx(nullptr,COINIT_MULTITHREADED));}
    ~Apartment(){CoUninitialize();}
};
std::string encode(UINT w,UINT h,std::vector<BYTE>& pixels) {
    Apartment apartment;
    ComPtr<IWICImagingFactory> factory;
    check(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&factory)));
    ComPtr<IStream> stream;
    stream.Attach(SHCreateMemStream(nullptr,0));
    if(!stream) throw std::bad_alloc();
    ComPtr<IWICBitmapEncoder> encoder;
    check(factory->CreateEncoder(GUID_ContainerFormatPng,nullptr,&encoder));
    check(encoder->Initialize(stream.Get(),WICBitmapEncoderNoCache));
    ComPtr<IWICBitmapFrameEncode> frame;
    check(encoder->CreateNewFrame(&frame,nullptr));
    check(frame->Initialize(nullptr));
    check(frame->SetSize(w,h));
    auto format=GUID_WICPixelFormat24bppBGR;
    check(frame->SetPixelFormat(&format));
    if(format!=GUID_WICPixelFormat24bppBGR) throw std::runtime_error("unsupported pixel format");
    check(frame->WritePixels(h,w*3,w*h*3,pixels.data()));
    check(frame->Commit());
    check(encoder->Commit());
    STATSTG info{};
    check(stream->Stat(&info,STATFLAG_NONAME));
    check(stream->Seek({},STREAM_SEEK_SET,nullptr));
    std::string result(info.cbSize.LowPart,0);
    ULONG bytes=0;
    check(stream->Read(result.data(),info.cbSize.LowPart,&bytes));
    if(bytes!=info.cbSize.QuadPart) throw std::runtime_error("short PNG");
    return result;
}
struct Vertex {double x,y,z;};
struct Mesh {
    std::vector<Vertex> points;
    std::vector<nifly::Triangle> faces;
};
struct Raster {
    int w,h;
    std::vector<double> depth;
    std::vector<BYTE> pixels;
    Raster(int width,int height):w(width),h(height),depth(w*h,INFINITY),pixels(w*h*3,32){}
    void draw(Vertex a,Vertex b,Vertex c) {
        const double dx=b.x-a.x,dy=b.y-a.y,gx=c.x-a.x,gy=c.y-a.y;
        const double area=dx*gy-dy*gx;
        if(std::abs(area)<1e-9) return;
        const auto xmin=int(std::min({a.x,b.x,c.x})),xmax=int(std::max({a.x,b.x,c.x}));
        const auto ymin=int(std::min({a.y,b.y,c.y})),ymax=int(std::max({a.y,b.y,c.y}));
        double nx=dy*(c.z-a.z)-(b.z-a.z)*gy,ny=(b.z-a.z)*gx-dx*(c.z-a.z);
        double shade=.28+.72*std::abs(.32*nx+.48*ny+.81*area)/std::hypot(nx,ny,area);
        for(int y=ymin;y<=ymax;++y) for(int x=xmin;x<=xmax;++x) {
            double u=((x+.5-a.x)*gy-(y+.5-a.y)*gx)/area;
            double v=((y+.5-a.y)*dx-(x+.5-a.x)*dy)/area;
            if(u<0 || v<0 || u+v>1) continue;
            double z=a.z+u*(b.z-a.z)+v*(c.z-a.z);
            int i=y*w+x;
            if(z>=depth.at(i)) continue;
            depth[i]=z;
            pixels[i*3]=BYTE(241*shade);
            pixels[i*3+1]=BYTE(214*shade);
            pixels[i*3+2]=BYTE(189*shade);
        }
    }
};
}
std::string render_png(const std::filesystem::path& nif,const std::filesystem::path& tri,const nlohmann::json& options) {
    auto w=options.value("width",800),h=options.value("height",1000);
    if(w<16||h<16||w>4096||h>4096) throw std::invalid_argument("invalid dimensions");
    auto yaw=options.value("yaw",0.)*std::numbers::pi/180;
    auto pitch=options.value("pitch",0.)*std::numbers::pi/180;
    auto values=options.value("morphs",std::map<std::string,float>{});
    std::set<std::string> used;
    std::istringstream input(read_input(nif).bytes,std::ios::binary);
    nifly::NifFile file;
    if(file.Load(input)!=0) throw std::invalid_argument("invalid NIF");
    std::vector<ShapeFields> fields;
    if(!tri.empty()) fields=read_trip(read_input(tri).bytes);
    std::vector<Mesh> meshes;
    double x0=INFINITY,y0=INFINITY,x1=-INFINITY,y1=-INFINITY;
    for(auto* shape:file.GetShapes()) {
        auto* verts=file.GetVertsForShape(shape);
        if(!verts || verts->empty()) throw std::invalid_argument("missing geometry");
        std::vector<Point> base;
        for(auto p:*verts) base.push_back({p.x,p.y,p.z});
        std::vector<Layer> layers;
        for(auto& group:fields) if(group.name==shape->name.get()) for(auto& f:group.fields)
            if(values.contains(f.name)) {
                used.insert(f.name);
                layers.push_back({f,values.at(f.name)});
            }
        auto& mesh=meshes.emplace_back();
        shape->GetTriangles(mesh.faces);
        for(auto [x,y,z]:deform(base,layers)) {
            double r=x*sin(yaw)+y*cos(yaw);
            Vertex p{y*sin(yaw)-x*cos(yaw),r*sin(pitch)-z*cos(pitch),-r*cos(pitch)-z*sin(pitch)};
            if(!std::isfinite(p.x+p.y+p.z)) throw std::invalid_argument("invalid projection");
            x0=std::min(x0,p.x); y0=std::min(y0,p.y);
            x1=std::max(x1,p.x); y1=std::max(y1,p.y);
            mesh.points.push_back(p);
        }
    }
    if(used.size()!=values.size()) throw std::invalid_argument("unknown morph");
    if(x1<=x0 || y1<=y0) throw std::invalid_argument("empty projection");
    double scale=.92*std::min(w/(x1-x0),h/(y1-y0));
    Raster image(w,h);
    for(auto& mesh:meshes) {
        for(auto& p:mesh.points) {
            p.x=w*.5+(p.x-(x0+x1)*.5)*scale;
            p.y=h*.5+(p.y-(y0+y1)*.5)*scale;
            p.z*=scale;
        }
        for(auto t:mesh.faces) image.draw(mesh.points.at(t.p1),mesh.points.at(t.p2),mesh.points.at(t.p3));
    }
    return encode(w,h,image.pixels);
}
}
