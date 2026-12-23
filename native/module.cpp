#define PY_SSIZE_T_CLEAN
#include "bridge.hpp"
#include <Python.h>
#include <algorithm>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace kn = karatsuba_native;
struct Base {
    virtual ~Base() = default;
    virtual PyObject *multiply(PyObject *, PyObject *, const char *) = 0;
    virtual PyObject *pack(PyObject *) = 0;
    virtual PyObject *integer(PyObject *) = 0;
    virtual PyObject *product(PyObject *, PyObject *) = 0;
    virtual PyObject *product_view(PyObject *, PyObject *) = 0;
    virtual PyObject *limb_count(PyObject *) = 0;
    virtual PyObject *storage_bytes(PyObject *) = 0;
    virtual PyObject *from_limbs(PyObject *, unsigned long long, bool) = 0;
    virtual PyObject *stats() = 0;
    virtual void clear() = 0;
    virtual void freeze() = 0;
};
template <class L> struct Session final : Base {
    kn::Engine<L> engine;
    Session(size_t capacity, unsigned floor, unsigned cutoff, unsigned hash,
            size_t max_bytes, unsigned min_limbs, const char *admission,
            const char *split, unsigned depth, unsigned long long min_work = 0,
            bool gate_root_limbs = false, bool direct_limb = false)
        : engine(capacity, floor, cutoff, hash) {
        engine.max_bytes = max_bytes;
        engine.min_admit_limbs = min_limbs;
        engine.min_work = min_work;
        engine.gate_root_limbs = gate_root_limbs;
        engine.direct_limb = direct_limb;
        engine.admission = admission;
        engine.split_mode = split;
        engine.max_depth = depth;
    }
    using Words = std::vector<L>;
    static void little_endian(Words &x) {
        if constexpr (std::endian::native == std::endian::big) {
            for (auto &v : x) {
                auto *p = reinterpret_cast<unsigned char *>(&v);
                std::reverse(p, p + sizeof(L));
            }
        }
    }
    static Words unpack(PyObject *value) {
        if (!PyLong_Check(value)) {
            PyErr_SetString(PyExc_TypeError, "operand must be an integer");
            throw std::invalid_argument("integer required");
        }
        constexpr int flags =
            Py_ASNATIVEBYTES_LITTLE_ENDIAN | Py_ASNATIVEBYTES_UNSIGNED_BUFFER;
        auto n = PyLong_AsNativeBytes(value, nullptr, 0, flags);
        if (n < 0) {
            throw std::runtime_error("integer size");
        }
        Words words((size_t(n) + sizeof(L) - 1) / sizeof(L));
        auto bytes = Py_ssize_t(words.size() * sizeof(L));
        auto used = PyLong_AsNativeBytes(value, words.data(), bytes, flags);
        if (used < 0 || used > bytes) {
            throw std::runtime_error("integer conversion");
        }
        little_endian(words);
        if (PyLong_IsNegative(value) != 0) {
            // Convert the sign-extended two's complement buffer to magnitude.
            L carry = 1;
            for (auto &v : words) {
                v = L(~v) + carry;
                carry = carry && !v;
            }
        }
        kn::trim(words);
        return words;
    }
    static PyObject *to_integer(kn::View<L> words, bool negative) {
        if (words.empty()) {
            return PyLong_FromLong(0);
        }
        Words swapped;
        if constexpr (std::endian::native == std::endian::big) {
            swapped.assign(words.begin(), words.end());
            little_endian(swapped);
        }
        auto *ptr = swapped.empty() ? words.data() : swapped.data();
        PyObject *value = PyLong_FromUnsignedNativeBytes(
            ptr, words.size() * sizeof(L), Py_ASNATIVEBYTES_LITTLE_ENDIAN);
        if ((value != nullptr) && negative) {
            auto *signed_value = PyNumber_Negative(value);
            Py_DECREF(value);
            return signed_value;
        }
        return value;
    }
    PyObject *multiply(PyObject *x, PyObject *y,
                       const char *algorithm) override {
        auto a = unpack(x), b = unpack(y);
        return to_integer(engine.run(a, b, algorithm),
                          PyLong_IsNegative(x) != PyLong_IsNegative(y));
    }
    struct Packed {
        std::vector<L> words;
        bool negative;
        std::shared_ptr<L[]> owner;
        kn::View<L> borrowed;
        size_t borrowed_bytes = 0;
        kn::View<L> view() const {
            return owner ? borrowed : kn::View<L>(words);
        }
    };
    static constexpr const char *capsule_name =
        sizeof(L) == 4 ? "karatsuba.words32" : "karatsuba.words64";
    static void destroy_packed(PyObject *cap) {
        delete static_cast<Packed *>(PyCapsule_GetPointer(cap, capsule_name));
    }
    PyObject *pack(PyObject *value) override {
        auto words = unpack(value);
        int neg = PyLong_IsNegative(value);
        auto *p = new Packed{std::move(words), neg != 0};
        PyObject *cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete p;
        }
        return cap;
    }
    PyObject *integer(PyObject *x) override {
        auto *p = static_cast<Packed *>(PyCapsule_GetPointer(x, capsule_name));
        if (p == nullptr) {
            return nullptr;
        }
        return to_integer(p->view(), p->negative);
    }
    PyObject *product(PyObject *x, PyObject *y) override {
        auto *a = static_cast<Packed *>(PyCapsule_GetPointer(x, capsule_name));
        auto *b = static_cast<Packed *>(PyCapsule_GetPointer(y, capsule_name));
        if ((a == nullptr) || (b == nullptr)) {
            return nullptr;
        }
        auto *p = new Packed{
            engine.run(a->view(), b->view(), "adaptive"),
            a->negative != b->negative,
        };
        PyObject *cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete p;
        }
        return cap;
    }
    PyObject *product_view(PyObject *x, PyObject *y) override {
        auto *a = static_cast<Packed *>(PyCapsule_GetPointer(x, capsule_name));
        auto *b = static_cast<Packed *>(PyCapsule_GetPointer(y, capsule_name));
        if ((a == nullptr) || (b == nullptr)) {
            return nullptr;
        }
        auto held = engine.borrow(a->view(), b->view());
        auto *p = held.owner
                      ? new Packed{{},
                                   a->negative != b->negative,
                                   std::move(held.owner),
                                   held.product,
                                   held.bytes,}
                      : new Packed{engine.run(a->view(), b->view(), "adaptive"),
                                   a->negative != b->negative,};
        PyObject *cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete p;
        }
        return cap;
    }
    PyObject *limb_count(PyObject *x) override {
        auto *p = static_cast<Packed *>(PyCapsule_GetPointer(x, capsule_name));
        return p ? PyLong_FromSize_t(p->view().size()) : nullptr;
    }
    PyObject *storage_bytes(PyObject *x) override {
        auto *p = static_cast<Packed *>(PyCapsule_GetPointer(x, capsule_name));
        return p ? PyLong_FromSize_t(p->owner ? p->borrowed_bytes
                                              : p->words.capacity() * sizeof(L))
                 : nullptr;
    }
    PyObject *from_limbs(PyObject *values, unsigned long long base,
                         bool negative) override {
        if (base < 2 || base > UINT32_MAX) {
            PyErr_SetString(PyExc_ValueError, "invalid packed base");
            return nullptr;
        }
        PyObject *seq = PySequence_Fast(values, "limbs must be a sequence");
        if (seq == nullptr) {
            return nullptr;
        }
        Words words;
        try {
            if (base == (1ULL << 31)) {
                kn::Wide<L> buffer = 0;
                unsigned used = 0;
                for (Py_ssize_t i = 0; i < PySequence_Fast_GET_SIZE(seq); ++i) {
                    auto digit = PyLong_AsUnsignedLongLong(
                        PySequence_Fast_GET_ITEM(seq, i));
                    if (PyErr_Occurred() || digit >= base) {
                        if (PyErr_Occurred() == nullptr) {
                            PyErr_SetString(PyExc_ValueError,
                                            "limb outside packed base");
                        }
                        Py_DECREF(seq);
                        return nullptr;
                    }
                    buffer |= kn::Wide<L>(digit) << used;
                    used += 31;
                    if (used >= kn::W<L>) {
                        words.push_back(L(buffer));
                        buffer >>= kn::W<L>;
                        used -= kn::W<L>;
                    }
                }
                if (used && buffer) {
                    words.push_back(L(buffer));
                }
            } else {
                {
                    for (Py_ssize_t i = PySequence_Fast_GET_SIZE(seq);
                         i-- > 0;) {
                        auto digit = PyLong_AsUnsignedLongLong(
                            PySequence_Fast_GET_ITEM(seq, i));
                        if (PyErr_Occurred() || digit >= base) {
                            if (PyErr_Occurred() == nullptr) {
                                PyErr_SetString(PyExc_ValueError,
                                                "limb outside packed base");
                            }
                            Py_DECREF(seq);
                            return nullptr;
                        }
                        kn::Wide<L> carry = digit;
                        for (auto &word : words) {
                            kn::Wide<L> value =
                                (kn::Wide<L>(word) * base) + carry;
                            word = L(value);
                            carry = value >> kn::W<L>;
                        }
                        if (carry) {
                            words.push_back(L(carry));
                        }
                    }
                }
            }
        } catch (...) {
            Py_DECREF(seq);
            throw;
        }
        Py_DECREF(seq);
        kn::trim(words);
        auto *p = new Packed{std::move(words), negative};
        PyObject *cap = PyCapsule_New(p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete p;
        }
        return cap;
    }
    PyObject *stats() override {
        auto counters = engine.stats();
        PyObject *result = PyDict_New();
        if (result == nullptr) {
            return nullptr;
        }
        for (const auto &[key, value] : counters) {
            PyObject *n = PyLong_FromUnsignedLongLong(value);
            if ((n == nullptr) ||
                PyDict_SetItemString(result, key.c_str(), n) < 0) {
                Py_XDECREF(n);
                Py_DECREF(result);
                return nullptr;
            }
            Py_DECREF(n);
        }
        return result;
    }
    void clear() override { engine.clear(); }
    void freeze() override { engine.admission = "ReadOnly"; }
};
static void destroy(PyObject *cap) {
    delete static_cast<Base *>(PyCapsule_GetPointer(cap, "karatsuba.session"));
}
static Base *get(PyObject *cap) {
    return static_cast<Base *>(PyCapsule_GetPointer(cap, "karatsuba.session"));
}
static PyObject *create(PyObject *, PyObject *args) {
    unsigned bits, floor, cutoff, hash, min_limbs, depth;
    Py_ssize_t capacity, max_bytes;
    const char *admission, *split;
    unsigned long long min_work = 0;
    int gate_root_limbs = 0, direct_limb = 0;
    if (PyArg_ParseTuple(args, "InIIInIssI|Kpp", &bits, &capacity, &floor,
                         &cutoff, &hash, &max_bytes, &min_limbs, &admission,
                         &split, &depth, &min_work, &gate_root_limbs,
                         &direct_limb) == 0) {
        return nullptr;
    }
    try {
        Base *s = nullptr;
        switch (bits) {
        case 32:
            s = new Session<uint32_t>(
                capacity, floor, cutoff, hash, max_bytes, min_limbs, admission,
                split, depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#if KARATSUBA_HAVE64
        case 64:
            s = new Session<uint64_t>(
                capacity, floor, cutoff, hash, max_bytes, min_limbs, admission,
                split, depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#else
        case 64:
            s = new Session<uint32_t>(
                capacity, floor, cutoff, hash, max_bytes, min_limbs, admission,
                split, depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#endif
        default:
            PyErr_SetString(PyExc_ValueError, "unsupported limb width");
            return nullptr;
        }
        PyObject *cap = PyCapsule_New(s, "karatsuba.session", destroy);
        if (cap == nullptr) {
            delete s;
        }
        return cap;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject *multiply(PyObject *, PyObject *args) {
    PyObject *cap, *x, *y;
    const char *algorithm;
    if (PyArg_ParseTuple(args, "OOOs", &cap, &x, &y, &algorithm) == 0) {
        return nullptr;
    }
    auto *s = get(cap);
    if (s == nullptr) {
        return nullptr;
    }
    try {
        return s->multiply(x, y, algorithm);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyObject *pack(PyObject *, PyObject *args) {
    PyObject *cap, *x;
    if (PyArg_ParseTuple(args, "OO", &cap, &x) == 0) {
        return nullptr;
    }
    auto *s = get(cap);
    if (s == nullptr) {
        return nullptr;
    }
    try {
        return s->pack(x);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyObject *integer(PyObject *, PyObject *args) {
    PyObject *cap, *x;
    if (PyArg_ParseTuple(args, "OO", &cap, &x) == 0) {
        return nullptr;
    }
    auto *s = get(cap);
    try {
        return (s != nullptr) ? s->integer(x) : nullptr;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject *product(PyObject *, PyObject *args) {
    PyObject *cap, *x, *y;
    if (PyArg_ParseTuple(args, "OOO", &cap, &x, &y) == 0) {
        return nullptr;
    }
    auto *s = get(cap);
    if (s == nullptr) {
        return nullptr;
    }
    try {
        return s->product(x, y);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyObject *product_view(PyObject *, PyObject *args) {
    PyObject *cap, *x, *y;
    if (PyArg_ParseTuple(args, "OOO", &cap, &x, &y) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    if (session == nullptr) {
        return nullptr;
    }
    try {
        return session->product_view(x, y);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyObject *limb_count(PyObject *, PyObject *args) {
    PyObject *cap, *x;
    if (PyArg_ParseTuple(args, "OO", &cap, &x) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    return (session != nullptr) ? session->limb_count(x) : nullptr;
}
static PyObject *storage_bytes(PyObject *, PyObject *args) {
    PyObject *cap, *x;
    if (PyArg_ParseTuple(args, "OO", &cap, &x) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    return (session != nullptr) ? session->storage_bytes(x) : nullptr;
}
static PyObject *from_limbs(PyObject *, PyObject *args) {
    PyObject *cap, *values;
    unsigned long long base;
    int negative = 0;
    if (PyArg_ParseTuple(args, "OOK|p", &cap, &values, &base, &negative) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    if (session == nullptr) {
        return nullptr;
    }
    try {
        return session->from_limbs(values, base, negative != 0);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyObject *clear(PyObject *, PyObject *cap) {
    auto *s = get(cap);
    if (s == nullptr) {
        return nullptr;
    }
    try {
        s->clear();
        Py_RETURN_NONE;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject *freeze(PyObject *, PyObject *cap) {
    auto *s = get(cap);
    if (s == nullptr) {
        return nullptr;
    }
    try {
        s->freeze();
        Py_RETURN_NONE;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject *stats(PyObject *, PyObject *cap) {
    auto *s = get(cap);
    try {
        return (s != nullptr) ? s->stats() : nullptr;
    } catch (const std::exception &e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject *direct(PyObject *, PyObject *args) {
    PyObject *x, *y;
    unsigned bits, cutoff;
    const char *mode;
    if (PyArg_ParseTuple(args, "OOIIs", &x, &y, &bits, &cutoff, &mode) == 0) {
        return nullptr;
    }
    try {
#if KARATSUBA_HAVE64
        if (bits == 64) {
            return Session<uint64_t>(0, 0, cutoff, 64, 0, 0, "Always",
                                     "AdaptiveMask", 0)
                .multiply(x, y, mode);
        }
#endif
        return Session<uint32_t>(0, 0, cutoff, 64, 0, 0, "Always",
                                 "AdaptiveMask", 0)
            .multiply(x, y, mode);
    } catch (const std::exception &e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, e.what());
        }
        return nullptr;
    }
}
static PyMethodDef methods[] = {
    {"direct", direct, METH_VARARGS, nullptr},
    {"create", create, METH_VARARGS, nullptr},
    {"pack", pack, METH_VARARGS, nullptr},
    {"integer", integer, METH_VARARGS, nullptr},
    {"product", product, METH_VARARGS, nullptr},
    {"product_view", product_view, METH_VARARGS, nullptr},
    {"limb_count", limb_count, METH_VARARGS, nullptr},
    {"storage_bytes", storage_bytes, METH_VARARGS, nullptr},
    {"from_limbs", from_limbs, METH_VARARGS, nullptr},
    {"multiply", multiply, METH_VARARGS, nullptr},
    {"clear", clear, METH_O, nullptr},
    {"freeze", freeze, METH_O, nullptr},
    {"stats", stats, METH_O, nullptr},
    {nullptr, nullptr, 0, nullptr},
};
static PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_native", nullptr, -1, methods,
};
PyMODINIT_FUNC PyInit__native() { return PyModule_Create(&module); }
