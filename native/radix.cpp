#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
using Digits = std::vector<std::uint32_t>;
using Wide = std::uint64_t;
void trim(Digits& a) { while (!a.empty() && a.back() == 0) a.pop_back(); }
Digits add(const Digits& a, const Digits& b, Wide base) {
    Digits out(std::max(a.size(), b.size())); Wide carry = 0;
    for (std::size_t i=0;i<out.size();++i) {
        Wide sum=carry+(i<a.size()?a[i]:0)+(i<b.size()?b[i]:0);
        out[i]=static_cast<std::uint32_t>(sum%base); carry=sum/base;
    }
    if (carry) out.push_back(static_cast<std::uint32_t>(carry));
    return out;
}
void subtract(Digits& a, const Digits& b, Wide base) {
    Wide borrow=0;
    for (std::size_t i=0;i<a.size();++i) {
        Wide sub=(i<b.size()?b[i]:0)+borrow;
        borrow=a[i]<sub;
        a[i]=static_cast<std::uint32_t>(Wide(a[i])+(borrow?base:0)-sub);
    }
    if (borrow) throw std::logic_error("negative magnitude");
    trim(a);
}
void add_shift(Digits& out, const Digits& a, std::size_t shift, Wide base) {
    if (out.size()<a.size()+shift+1) out.resize(a.size()+shift+1);
    Wide carry=0; std::size_t i=0;
    for (;i<a.size();++i) {
        Wide sum=Wide(out[i+shift])+a[i]+carry;
        out[i+shift]=static_cast<std::uint32_t>(sum%base); carry=sum/base;
    }
    while(carry) {
        if(i+shift==out.size()) out.push_back(0);
        Wide sum=Wide(out[i+shift])+carry;
        out[i+shift]=static_cast<std::uint32_t>(sum%base); carry=sum/base; ++i;
    }
}
Digits schoolbook(const Digits& a,const Digits& b, Wide base) {
    if(a.empty()||b.empty()) return {};
    Digits out(a.size()+b.size(),0);
    for(std::size_t i=0;i<a.size();++i) {
        Wide carry=0;
        for(std::size_t j=0;j<b.size();++j) {
            Wide sum=Wide(a[i])*b[j]+out[i+j]+carry;
            out[i+j]=static_cast<std::uint32_t>(sum%base); carry=sum/base;
        }
        out[i+b.size()]=static_cast<std::uint32_t>(carry);
    }
    trim(out); return out;
}
Digits multiply(const Digits& a,const Digits& b, Wide base,std::size_t cutoff) {
    if(std::min(a.size(),b.size())<=std::max<std::size_t>(cutoff,2)) return schoolbook(a,b,base);
    auto m=std::min(a.size(),b.size())/2;
    Digits a0(a.begin(),a.begin()+m),a1(a.begin()+m,a.end());
    Digits b0(b.begin(),b.begin()+m),b1(b.begin()+m,b.end());
    trim(a0);trim(a1);trim(b0);trim(b1);
    auto low=multiply(a0,b0,base,cutoff), high=multiply(a1,b1,base,cutoff);
    auto middle=multiply(add(a0,a1,base),add(b0,b1,base),base,cutoff);
    subtract(middle,low,base);subtract(middle,high,base);
    Digits out;add_shift(out,low,0,base);add_shift(out,middle,m,base);add_shift(out,high,2*m,base);
    trim(out);return out;
}
bool read_digits(PyObject* object, Wide base, Digits& out) {
    PyObject* sequence=PySequence_Fast(object,"expected packed limb sequence");
    if(!sequence) return false;
    const auto size=PySequence_Fast_GET_SIZE(sequence);out.reserve(static_cast<std::size_t>(size));
    for(Py_ssize_t i=0;i<size;++i) {
        auto value=PyLong_AsUnsignedLongLong(PySequence_Fast_GET_ITEM(sequence,i));
        if(PyErr_Occurred() || value>=base) {
            if(!PyErr_Occurred()) PyErr_SetString(PyExc_ValueError,"packed limb outside base");
            Py_DECREF(sequence);return false;
        }
        out.push_back(static_cast<std::uint32_t>(value));
    }
    Py_DECREF(sequence);trim(out);return true;
}
PyObject* py_multiply(PyObject*,PyObject* args) {
    PyObject *x,*y; unsigned long long base; unsigned cutoff; const char* mode;
    if(!PyArg_ParseTuple(args,"OOKIs",&x,&y,&base,&cutoff,&mode)) return nullptr;
    if(base<2 || base>UINT32_MAX || cutoff==0) { PyErr_SetString(PyExc_ValueError,"invalid packed base or cutoff");return nullptr; }
    std::string_view algorithm(mode);
    if(algorithm!="karatsuba" && algorithm!="schoolbook") { PyErr_SetString(PyExc_ValueError,"unsupported packed algorithm");return nullptr; }
    Digits a,b;if(!read_digits(x,base,a)||!read_digits(y,base,b)) return nullptr;
    try {
        auto result=algorithm=="schoolbook"?schoolbook(a,b,base):multiply(a,b,base,cutoff);
        auto* tuple=PyTuple_New(static_cast<Py_ssize_t>(result.size()));if(!tuple)return nullptr;
        for(std::size_t i=0;i<result.size();++i) {
            auto* item=PyLong_FromUnsignedLong(result[i]);
            if(!item){Py_DECREF(tuple);return nullptr;}
            PyTuple_SET_ITEM(tuple,static_cast<Py_ssize_t>(i),item);
        }
        return tuple;
    } catch(const std::exception& e) {PyErr_SetString(PyExc_RuntimeError,e.what());return nullptr;}
}
PyMethodDef methods[]={{"multiply",py_multiply,METH_VARARGS,"Multiply packed radix limbs."},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_radix",nullptr,-1,methods};
}
PyMODINIT_FUNC PyInit__radix() {return PyModule_Create(&module);}
