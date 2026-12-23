#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "bridge.hpp"
#include <algorithm>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace kn = karatsuba_native;
struct Base {
    virtual ~Base() = default;
    virtual PyObject* multiply(PyObject*, PyObject*, const char*) = 0;
    virtual PyObject* pack(PyObject*) = 0;
    virtual PyObject* integer(PyObject*) = 0;
    virtual PyObject* product(PyObject*, PyObject*) = 0;
    virtual PyObject* stats() = 0;
    virtual void clear() = 0;
    virtual void freeze() = 0;
};
template<class L> struct Session final : Base {
    kn::Engine<L> engine;
    Session(size_t capacity, unsigned floor, unsigned cutoff, unsigned hash, size_t max_bytes, unsigned min_limbs, const char* admission, const char* split, unsigned depth) : engine(capacity, floor, cutoff, hash) { engine.max_bytes = max_bytes; engine.min_admit_limbs = min_limbs; engine.admission = admission; engine.split_mode = split; engine.max_depth = depth; }
    static std::vector<L> unpack(PyObject* value) {
        if (!PyLong_Check(value)) { PyErr_SetString(PyExc_TypeError, "operand must be an integer"); throw std::runtime_error("operand must be an integer"); }
        PyObject* magnitude = PyNumber_Absolute(value);
        if (!magnitude) throw std::runtime_error("operand must be an integer");
        PyObject* bits = PyObject_CallMethod(magnitude, "bit_length", nullptr);
        if (!bits) { Py_DECREF(magnitude); throw std::runtime_error("invalid operand"); }
        size_t count = (PyLong_AsSize_t(bits) + 7) / 8;
        Py_DECREF(bits);
        PyObject* data = PyObject_CallMethod(magnitude, "to_bytes", "ns", static_cast<Py_ssize_t>(count), "little");
        Py_DECREF(magnitude);
        if (!data) throw std::runtime_error("cannot convert integer");
        auto* bytes = reinterpret_cast<unsigned char*>(PyBytes_AS_STRING(data));
        std::vector<L> words((count + sizeof(L) - 1) / sizeof(L), 0);
        for (size_t i = 0; i < count; ++i) words[i / sizeof(L)] |= L(bytes[i]) << (8 * (i % sizeof(L)));
        Py_DECREF(data);
        return words;
    }
    PyObject* multiply(PyObject* x, PyObject* y, const char* algorithm) override {
        auto a = unpack(x), b = unpack(y);
        auto c = engine.run(a, b, algorithm);
        std::vector<char> bytes(c.size() * sizeof(L));
        for (size_t i = 0; i < bytes.size(); ++i) bytes[i] = char(c[i / sizeof(L)] >> (8 * (i % sizeof(L))));
        PyObject* raw = PyBytes_FromStringAndSize(bytes.data(), static_cast<Py_ssize_t>(bytes.size()));
        if (!raw) return nullptr;
        PyObject* result = PyObject_CallMethod(reinterpret_cast<PyObject*>(&PyLong_Type), "from_bytes", "Os", raw, "little");
        Py_DECREF(raw);
        if (!result) return nullptr;
        PyObject* zero = PyLong_FromLong(0);
        int nx = PyObject_RichCompareBool(x, zero, Py_LT), ny = PyObject_RichCompareBool(y, zero, Py_LT);
        Py_DECREF(zero);
        if (nx < 0 || ny < 0) { Py_DECREF(result); return nullptr; }
        if (nx != ny) { PyObject* neg = PyNumber_Negative(result); Py_DECREF(result); return neg; }
        return result;
    }
    struct Packed { std::vector<L> words; bool negative; };
    static constexpr const char* capsule_name = sizeof(L) == 4 ? "karatsuba.words32" : "karatsuba.words64";
    static void destroy_packed(PyObject* cap) { delete static_cast<Packed*>(PyCapsule_GetPointer(cap, capsule_name)); }
    PyObject* pack(PyObject* value) override {
        auto words = unpack(value);
        PyObject* zero = PyLong_FromLong(0);
        int neg = PyObject_RichCompareBool(value, zero, Py_LT);
        Py_DECREF(zero);
        if (neg < 0) return nullptr;
        auto* p = new Packed{std::move(words), neg != 0};
        PyObject* cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (!cap) delete p;
        return cap;
    }
    PyObject* integer(PyObject* x) override {
        auto* p = static_cast<Packed*>(PyCapsule_GetPointer(x, capsule_name));
        if (!p) return nullptr;
        std::vector<char> bytes(p->words.size() * sizeof(L));
        for (size_t i = 0; i < bytes.size(); ++i) bytes[i] = char(p->words[i / sizeof(L)] >> (8 * (i % sizeof(L))));
        PyObject* raw = PyBytes_FromStringAndSize(bytes.data(), static_cast<Py_ssize_t>(bytes.size()));
        if (!raw) return nullptr;
        PyObject* result = PyObject_CallMethod(reinterpret_cast<PyObject*>(&PyLong_Type), "from_bytes", "Os", raw, "little");
        Py_DECREF(raw);
        if (result && p->negative) { PyObject* neg = PyNumber_Negative(result); Py_DECREF(result); return neg; }
        return result;
    }
    PyObject* product(PyObject* x, PyObject* y) override {
        auto* a = static_cast<Packed*>(PyCapsule_GetPointer(x, capsule_name));
        auto* b = static_cast<Packed*>(PyCapsule_GetPointer(y, capsule_name));
        if (!a || !b) return nullptr;
        auto* p = new Packed{engine.run(a->words, b->words, "adaptive"), a->negative != b->negative};
        PyObject* cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (!cap) delete p;
        return cap;
    }
    PyObject* stats() override {
        PyObject* result = PyDict_New(); if (!result) return nullptr;
        for (const auto& [key, value] : engine.stats()) {
            PyObject* n = PyLong_FromUnsignedLongLong(value);
            if (!n || PyDict_SetItemString(result, key.c_str(), n) < 0) { Py_XDECREF(n); Py_DECREF(result); return nullptr; }
            Py_DECREF(n);
        }
        return result;
    }
    void clear() override { engine.clear(); }
    void freeze() override { engine.admission = "ReadOnly"; }
};
static void destroy(PyObject* cap) { delete static_cast<Base*>(PyCapsule_GetPointer(cap, "karatsuba.session")); }
static Base* get(PyObject* cap) { return static_cast<Base*>(PyCapsule_GetPointer(cap, "karatsuba.session")); }
static PyObject* create(PyObject*, PyObject* args) {
    unsigned bits, floor, cutoff, hash, min_limbs, depth; Py_ssize_t capacity, max_bytes; const char *admission, *split;
    if (!PyArg_ParseTuple(args, "InIIInIssI", &bits, &capacity, &floor, &cutoff, &hash, &max_bytes, &min_limbs, &admission, &split, &depth)) return nullptr;
    try {
        Base* s = nullptr;
        switch (bits) {
        case 32: s = new Session<uint32_t>(capacity, floor, cutoff, hash, max_bytes, min_limbs, admission, split, depth); break;
#if KARATSUBA_HAVE64
        case 64: s = new Session<uint64_t>(capacity, floor, cutoff, hash, max_bytes, min_limbs, admission, split, depth); break;
#else
        case 64: s = new Session<uint32_t>(capacity, floor, cutoff, hash, max_bytes, min_limbs, admission, split, depth); break;
#endif
        default: PyErr_SetString(PyExc_ValueError, "unsupported limb width"); return nullptr;
        }
        PyObject* cap = PyCapsule_New(s, "karatsuba.session", destroy); if (!cap) delete s; return cap;
    } catch (const std::exception& e) { PyErr_SetString(PyExc_RuntimeError, e.what()); return nullptr; }
}
static PyObject* multiply(PyObject*, PyObject* args) {
    PyObject *cap, *x, *y; const char* algorithm;
    if (!PyArg_ParseTuple(args, "OOOs", &cap, &x, &y, &algorithm)) return nullptr;
    auto* s = get(cap); if (!s) return nullptr;
    try { return s->multiply(x, y, algorithm); } catch (const std::exception& e) { if (!PyErr_Occurred()) PyErr_SetString(PyExc_RuntimeError, e.what()); return nullptr; }
}
static PyObject* pack(PyObject*, PyObject* args) { PyObject *cap, *x; if (!PyArg_ParseTuple(args, "OO", &cap, &x)) return nullptr; auto* s = get(cap); if (!s) return nullptr; try { return s->pack(x); } catch (const std::exception& e) { if (!PyErr_Occurred()) PyErr_SetString(PyExc_RuntimeError, e.what()); return nullptr; } }
static PyObject* integer(PyObject*, PyObject* args) { PyObject *cap, *x; if (!PyArg_ParseTuple(args, "OO", &cap, &x)) return nullptr; auto* s = get(cap); return s ? s->integer(x) : nullptr; }
static PyObject* product(PyObject*, PyObject* args) { PyObject *cap, *x, *y; if (!PyArg_ParseTuple(args, "OOO", &cap, &x, &y)) return nullptr; auto* s = get(cap); if (!s) return nullptr; try { return s->product(x, y); } catch (const std::exception& e) { if (!PyErr_Occurred()) PyErr_SetString(PyExc_RuntimeError, e.what()); return nullptr; } }
static PyObject* clear(PyObject*, PyObject* cap) { auto* s = get(cap); if (!s) return nullptr; s->clear(); Py_RETURN_NONE; }
static PyObject* freeze(PyObject*, PyObject* cap) { auto* s = get(cap); if (!s) return nullptr; s->freeze(); Py_RETURN_NONE; }
static PyObject* stats(PyObject*, PyObject* cap) { auto* s = get(cap); return s ? s->stats() : nullptr; }
static PyMethodDef methods[] = {{"create", create, METH_VARARGS, nullptr}, {"pack", pack, METH_VARARGS, nullptr}, {"integer", integer, METH_VARARGS, nullptr}, {"product", product, METH_VARARGS, nullptr}, {"multiply", multiply, METH_VARARGS, nullptr}, {"clear", clear, METH_O, nullptr}, {"freeze", freeze, METH_O, nullptr}, {"stats", stats, METH_O, nullptr}, {nullptr, nullptr, 0, nullptr}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "_native", nullptr, -1, methods};
PyMODINIT_FUNC PyInit__native() { return PyModule_Create(&module); }
