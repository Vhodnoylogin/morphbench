#pragma once
#include "export.hpp"
#include <charconv>
#include <cmath>
#include <stdexcept>

namespace mb::exports {
using nlohmann::json;
using std::string;
inline double number(const json& v) {
    if (!v.is_number() || !std::isfinite(v.get<double>()))
        throw std::invalid_argument("expected a finite physics parameter");
    return v.get<double>();
}
inline string format(double v,bool fixed=false) {
    if (!std::isfinite(v)) throw std::invalid_argument("physics parameter overflow");
    char buffer[384];
    auto [end,err]=std::to_chars(buffer,buffer+sizeof buffer,v,
        fixed?std::chars_format::fixed:std::chars_format::general,fixed?3:6);
    if (err!=std::errc()) throw std::runtime_error("format error");
    if(fixed) {
        while (end>buffer && end[-1]=='0') --end;
        if (end>buffer && end[-1]=='.') --end;
    }
    return {buffer,end};
}
inline string name(const json& v) {
    auto text=v.get<string>();
    if (text.empty() || std::any_of(text.begin(),text.end(),[](unsigned char c){return c<32;}))
        throw std::invalid_argument("invalid physics name");
    return text;
}
inline const json& array(const json& value) {
    if (!value.is_array()) throw std::invalid_argument("expected array");
    return value;
}
inline const json& triple(const json& value) {
    if (array(value).size()!=3) throw std::invalid_argument("expected XYZ");
    return value;
}
}
