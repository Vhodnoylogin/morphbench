#pragma once
#include "frame.hpp"
#include <array>
#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

namespace mb::cbpc {
struct Scalar { size_t start, length; float value; };
struct Contact {
    std::string node, context;
    size_t line, ends;
    std::vector<Scalar> components;
};
struct Document {
    std::vector<Contact> contacts;
    std::vector<size_t> unsupported;
};
using Point = std::array<float,4>;
struct Change { size_t contact, component; float value; };
Document parse(std::string_view source);
std::vector<Point> local(const Contact&,float weight);
std::vector<std::array<double,4>> world(const Contact&,float weight,const frame::Matrix& node);
std::string replace(std::string_view source,const std::vector<Change>& changes);
}
