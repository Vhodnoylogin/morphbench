#include "nif_edit.hpp"
#include <NifFile.hpp>
#include <bhk.hpp>
#include <cmath>
#include <cstring>
#include <numbers>
#include <sstream>
#include <unordered_set>

namespace mb::patch {
namespace {
using namespace nifly;
void require(bool ok, const char* reason) {
    if (!ok) throw std::invalid_argument(reason);
}
template<class T> T read(const char* ptr) {
    T value;
    std::memcpy(&value, ptr, sizeof value);
    return value;
}
void put(char* dst, double value) {
    require(std::isfinite(value) && std::abs(value) <= std::numeric_limits<float>::max(), "invalid float");
    float v = static_cast<float>(value);
    std::memcpy(dst, &v, sizeof v);
}
void axes(char* ptr, const Axis& values, double factor = 1) {
    for (int i=0;i<3;++i)
        if (values[i]) put(ptr+4*i, *values[i]/factor);
}
void rotate(char* ptr, const std::array<double,3>& angles) {
    if (angles == std::array<double,3>{}) return;
    double m[3][3];
    for (int i=0;i<3;++i)
        for (int j=0;j<3;++j) m[i][j]=read<float>(ptr+4*(3*i+j));
    for (int i=0;i<3;++i) {
        auto& a=m[i]; auto& b=m[(i+1)%3]; auto& c=m[(i+2)%3];
        double norm=0;
        for (int j=0;j<3;++j) {
            int k=(j+1)%3, l=(j+2)%3;
            norm+=a[j]*a[j];
            require(std::abs(b[k]*c[l]-b[l]*c[k]-a[j])<1e-4, "not a right-handed frame");
        }
        require(std::abs(norm-1)<1e-4,"non-unit basis");
    }
    for (int i=2;i>=0;--i) {
        double t=std::remainder(angles[i],360.)*std::numbers::pi/180.;
        int j=(i+1)%3, k=(i+2)%3;
        for (auto& row:m) {
            double x=row[j], y=row[k];
            row[j]=x*std::cos(t)+y*std::sin(t);
            row[k]=y*std::cos(t)-x*std::sin(t);
        }
    }
    for (auto& row:m) for (double v:row) { put(ptr,v); ptr+=4; }
}

class Layout {
    NifFile file;
    NiHeader& header;
    std::vector<char*> starts;
    std::vector<unsigned> owners;
    std::unordered_set<Id> edited;
public:
    explicit Layout(std::string& bytes) : header(file.GetHeader()) {
        std::istringstream stream(bytes,std::ios::binary);
        NiHeader raw;
        NiIStream input(&stream,&raw);
        raw.Get(input);
        require(stream.good() && (raw.GetVersion().IsSSE() || raw.GetVersion().IsSK()) && raw.GetVersion().User()==12,"unsupported NIF");
        size_t offset=static_cast<size_t>(stream.tellg());
        for (Id i=0;i<raw.GetNumBlocks();++i) {
            auto n=raw.GetBlockSize(i);
            require(offset<=bytes.size() && n<=bytes.size()-offset,"short NIF block");
            starts.push_back(bytes.data()+offset);
            offset+=n;
        }
        require(bytes.size()-offset>=4 && (bytes.size()-offset-4)==4ull*read<Id>(bytes.data()+offset),"invalid NIF footer");
        stream.seekg(0);
        require(file.Load(stream)==0 && !file.HasUnknown() && header.GetNumBlocks()==starts.size(),"unsupported NIF graph");
        owners.resize(starts.size());
        for (Id i=0;i<starts.size();++i) {
            std::set<NiRef*> refs;
            auto* block=header.GetBlock<NiObject>(i);
            require(block!=nullptr,"missing block");
            block->GetChildRefs(refs);
            for (auto* ref:refs) if (ref->index<owners.size()) ++owners[ref->index];
        }
    }
    void capsule(const Capsule& c, double units) {
        auto* body=header.GetBlock<bhkRigidBody>(c.body);
        require(body && edited.insert(c.leaf).second,"invalid body or repeated leaf");
        Id root=body->shapeRef.index;
        require(root<owners.size() && owners[root]==1,"shared or missing shape");
        if (c.children.empty()) require(root==c.leaf,"wrong body");
        else {
            auto* list=header.GetBlock<bhkListShape>(root);
            require(list!=nullptr,"expected list");
            std::vector<Id> actual;
            std::unordered_set<Id> unique;
            for (auto& ref:list->subShapeRefs) {
                require(unique.insert(ref.index).second && header.GetBlock<bhkCapsuleShape>(ref.index),"invalid list");
                actual.push_back(ref.index);
            }
            require(actual==c.children && unique.contains(c.leaf),"stale list");
        }
        require(header.GetBlock<bhkCapsuleShape>(c.leaf) && owners.at(c.leaf)==1 &&
                header.GetBlockSize(c.leaf)==48,"invalid capsule");
        auto* p=starts.at(c.leaf);
        if (c.material) std::memcpy(p,&*c.material,4);
        if (c.radius) {
            double r=*c.radius/units;
            require(r>=std::numeric_limits<float>::min(),"invalid radius");
            for (int i:{4,28,44}) put(p+i,r);
        }
        axes(p+16,c.a,units);
        axes(p+32,c.b,units);
    }
    void node(const Node& n) {
        auto* node=header.GetBlock<NiNode>(n.block);
        require(node && node->name.get()==n.name && !n.name.empty() && edited.insert(n.block).second,"wrong node");
        auto* p=starts.at(n.block);
        auto size=header.GetBlockSize(n.block);
        require(size>=68 && read<Id>(p+4)<=(size-68)/4,"short transform");
        p+=16+4*read<Id>(p+4);
        axes(p,n.translation);
        rotate(p+12,n.turnDegrees);
        if (n.scale) {
            require(*n.scale>=std::numeric_limits<float>::min(),"invalid scale");
            put(p+48,*n.scale);
        }
    }
};
}
std::string edit(std::string bytes,double units,const std::vector<Capsule>& caps,const std::vector<Node>& nodes) {
    require(units>0 && std::isfinite(units),"invalid units");
    Layout layout(bytes);
    for (const auto& c:caps) layout.capsule(c,units);
    for (const auto& n:nodes) layout.node(n);
    return bytes;
}
}

