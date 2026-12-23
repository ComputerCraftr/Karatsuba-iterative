#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN
#endif
#ifndef PY_SSIZE_T_CLEAN
#error "PY_SSIZE_T_CLEAN required"
#endif
// Python.h must precede system headers as required by CPython.
// clang-format off
#include <Python.h> // IWYU pragma: keep
// clang-format on
#include "bridge.hpp"
#include "kernel.hpp"
#include <abstract.h>
#include <algorithm>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <dictobject.h>
#include <exception>
#include <exports.h>
#include <longobject.h>
#include <memory>
#include <methodobject.h>
#include <modsupport.h>
#include <moduleobject.h>
#include <object.h>
#include <pycapsule.h>
#include <pyerrors.h>
#include <pyport.h>
#include <pytypedefs.h>
#include <refcount.h>
#include <stdexcept>
#include <utility>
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
    static void little_endian(Words &local_x) {
        if constexpr (std::endian::native == std::endian::big) {
            for (auto &local_v : local_x) {
                auto *local_p = reinterpret_cast<unsigned char *>(&local_v);
                std::reverse(local_p, local_p + sizeof(L));
            }
        }
    }
    static Words unpack(PyObject *value) {
        // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
        if (!PyLong_Check(value)) {
            PyErr_SetString(PyExc_TypeError, "operand must be an integer");
            throw std::invalid_argument("integer required");
        }
        constexpr int flags =
            // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
            Py_ASNATIVEBYTES_LITTLE_ENDIAN | Py_ASNATIVEBYTES_UNSIGNED_BUFFER;
        auto local_n = PyLong_AsNativeBytes(value, nullptr, 0, flags);
        if (local_n < 0) {
            throw std::runtime_error("integer size");
        }
        Words words((size_t(local_n) + sizeof(L) - 1) / sizeof(L));
        auto bytes = Py_ssize_t(words.size() * sizeof(L));
        auto used = PyLong_AsNativeBytes(value, words.data(), bytes, flags);
        if (used < 0 || used > bytes) {
            throw std::runtime_error("integer conversion");
        }
        little_endian(words);
        if (PyLong_IsNegative(value) != 0) {
            // Convert the sign-extended two's complement buffer to magnitude.
            L carry = 1;
            for (auto &local_v : words) {
                local_v = L(~local_v) + carry;
                carry = carry && !local_v;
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
    PyObject *multiply(PyObject *local_x, PyObject *local_y,
                       const char *algorithm) override {
        auto local_a = unpack(local_x), local_b = unpack(local_y);
        return to_integer(engine.run(local_a, local_b, algorithm),
                          PyLong_IsNegative(local_x) !=
                              PyLong_IsNegative(local_y));
    }
    struct Packed {
        std::vector<L> words;
        bool negative;
        std::shared_ptr<L[]> owner;
        kn::View<L> borrowed;
        size_t borrowed_bytes = 0;
        Packed(Words input, bool sign, std::shared_ptr<L[]> pinned = {},
               kn::View<L> span = {}, size_t bytes = 0)
            : words(std::move(input)), negative(sign), owner(std::move(pinned)),
              borrowed(span), borrowed_bytes(bytes) {}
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
        auto *local_p = new Packed{std::move(words), neg != 0};
        PyObject *cap = PyCapsule_New(local_p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete local_p;
        }
        return cap;
    }
    PyObject *integer(PyObject *local_x) override {
        auto *local_p =
            static_cast<Packed *>(PyCapsule_GetPointer(local_x, capsule_name));
        if (local_p == nullptr) {
            return nullptr;
        }
        return to_integer(local_p->view(), local_p->negative);
    }
    PyObject *product(PyObject *local_x, PyObject *local_y) override {
        auto *local_a =
            static_cast<Packed *>(PyCapsule_GetPointer(local_x, capsule_name));
        auto *local_b =
            static_cast<Packed *>(PyCapsule_GetPointer(local_y, capsule_name));
        if ((local_a == nullptr) || (local_b == nullptr)) {
            return nullptr;
        }
        auto *local_p = new Packed{
            engine.run(local_a->view(), local_b->view(), "adaptive"),
            local_a->negative != local_b->negative,
        };
        PyObject *cap = PyCapsule_New(local_p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete local_p;
        }
        return cap;
    }
    PyObject *product_view(PyObject *local_x, PyObject *local_y) override {
        auto *local_a =
            static_cast<Packed *>(PyCapsule_GetPointer(local_x, capsule_name));
        auto *local_b =
            static_cast<Packed *>(PyCapsule_GetPointer(local_y, capsule_name));
        if ((local_a == nullptr) || (local_b == nullptr)) {
            return nullptr;
        }
        auto held = engine.borrow(local_a->view(), local_b->view());
        auto *local_p = held.owner
                      ? new Packed{{},
                                   local_a->negative != local_b->negative,
                                   std::move(held.owner),
                                   held.product,
                                   held.bytes,}
                      : new Packed{engine.run(local_a->view(), local_b->view(), "adaptive", held.missed),
                                   local_a->negative != local_b->negative,};
        PyObject *cap = PyCapsule_New(local_p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete local_p;
        }
        return cap;
    }
    PyObject *limb_count(PyObject *local_x) override {
        auto *local_p =
            static_cast<Packed *>(PyCapsule_GetPointer(local_x, capsule_name));
        return local_p ? PyLong_FromSize_t(local_p->view().size()) : nullptr;
    }
    PyObject *storage_bytes(PyObject *local_x) override {
        auto *local_p =
            static_cast<Packed *>(PyCapsule_GetPointer(local_x, capsule_name));
        return local_p
                   ? PyLong_FromSize_t(
                         local_p->owner ? local_p->borrowed_bytes
                                        : local_p->words.capacity() * sizeof(L))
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
            if (base == (1ULL << 31U)) {
                kn::Wide<L> buffer = 0;
                unsigned used = 0;
                for (Py_ssize_t local_i = 0;
                     // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
                     local_i < PySequence_Fast_GET_SIZE(seq); ++local_i) {
                    auto digit = PyLong_AsUnsignedLongLong(
                        // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
                        PySequence_Fast_GET_ITEM(seq, local_i));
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
                    if (used >= kn::limb_width<L>) {
                        words.push_back(L(buffer));
                        buffer >>= kn::limb_width<L>;
                        used -= kn::limb_width<L>;
                    }
                }
                if (used != 0U && buffer != 0U) {
                    words.push_back(L(buffer));
                }
            } else {
                {
                    // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
                    for (Py_ssize_t local_i = PySequence_Fast_GET_SIZE(seq);
                         local_i-- > 0;) {
                        auto digit = PyLong_AsUnsignedLongLong(
                            // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython.
                            PySequence_Fast_GET_ITEM(seq, local_i));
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
                            carry = value >> kn::limb_width<L>;
                        }
                        if (carry != 0U) {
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
        auto *local_p = new Packed{std::move(words), negative};
        PyObject *cap = PyCapsule_New(local_p, capsule_name, destroy_packed);
        if (cap == nullptr) {
            delete local_p;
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
            PyObject *local_n = PyLong_FromUnsignedLongLong(value);
            if ((local_n == nullptr) ||
                PyDict_SetItemString(result, key.c_str(), local_n) < 0) {
                Py_XDECREF(local_n);
                Py_DECREF(result);
                return nullptr;
            }
            Py_DECREF(local_n);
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
static PyObject *create([[maybe_unused]] PyObject *module_object,
                        PyObject *args) {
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
    if (capacity < 0 || max_bytes < 0) {
        PyErr_SetString(PyExc_ValueError, "negative cache capacity");
        return nullptr;
    }
    try {
        Base *local_s = nullptr;
        switch (bits) {
        case 32:
            local_s = new Session<uint32_t>(
                static_cast<size_t>(capacity), floor, cutoff, hash,
                static_cast<size_t>(max_bytes), min_limbs, admission, split,
                depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#if KARATSUBA_HAVE64
        case 64:
            local_s = new Session<uint64_t>(
                static_cast<size_t>(capacity), floor, cutoff, hash,
                static_cast<size_t>(max_bytes), min_limbs, admission, split,
                depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#else
        case 64:
            local_s = new Session<uint32_t>(
                static_cast<size_t>(capacity), floor, cutoff, hash,
                static_cast<size_t>(max_bytes), min_limbs, admission, split,
                depth, min_work, gate_root_limbs != 0, direct_limb != 0);
            break;
#endif
        default:
            PyErr_SetString(PyExc_ValueError, "unsupported limb width");
            return nullptr;
        }
        PyObject *cap = PyCapsule_New(local_s, "karatsuba.session", destroy);
        if (cap == nullptr) {
            delete local_s;
        }
        return cap;
    } catch (const std::exception &local_e) {
        PyErr_SetString(PyExc_RuntimeError, local_e.what());
        return nullptr;
    }
}
static PyObject *multiply([[maybe_unused]] PyObject *module_object,
                          PyObject *args) {
    PyObject *cap, *local_x, *local_y;
    const char *algorithm;
    if (PyArg_ParseTuple(args, "OOOs", &cap, &local_x, &local_y, &algorithm) ==
        0) {
        return nullptr;
    }
    auto *local_s = get(cap);
    if (local_s == nullptr) {
        return nullptr;
    }
    try {
        return local_s->multiply(local_x, local_y, algorithm);
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
        }
        return nullptr;
    }
}
static PyObject *pack([[maybe_unused]] PyObject *module_object,
                      PyObject *args) {
    PyObject *cap, *local_x;
    if (PyArg_ParseTuple(args, "OO", &cap, &local_x) == 0) {
        return nullptr;
    }
    auto *local_s = get(cap);
    if (local_s == nullptr) {
        return nullptr;
    }
    try {
        return local_s->pack(local_x);
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
        }
        return nullptr;
    }
}
static PyObject *integer([[maybe_unused]] PyObject *module_object,
                         PyObject *args) {
    PyObject *cap, *local_x;
    if (PyArg_ParseTuple(args, "OO", &cap, &local_x) == 0) {
        return nullptr;
    }
    auto *local_s = get(cap);
    try {
        return (local_s != nullptr) ? local_s->integer(local_x) : nullptr;
    } catch (const std::exception &local_e) {
        PyErr_SetString(PyExc_RuntimeError, local_e.what());
        return nullptr;
    }
}
static PyObject *product([[maybe_unused]] PyObject *module_object,
                         PyObject *args) {
    PyObject *cap, *local_x, *local_y;
    if (PyArg_ParseTuple(args, "OOO", &cap, &local_x, &local_y) == 0) {
        return nullptr;
    }
    auto *local_s = get(cap);
    if (local_s == nullptr) {
        return nullptr;
    }
    try {
        return local_s->product(local_x, local_y);
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
        }
        return nullptr;
    }
}
static PyObject *product_view([[maybe_unused]] PyObject *module_object,
                              PyObject *args) {
    PyObject *cap, *local_x, *local_y;
    if (PyArg_ParseTuple(args, "OOO", &cap, &local_x, &local_y) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    if (session == nullptr) {
        return nullptr;
    }
    try {
        return session->product_view(local_x, local_y);
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
        }
        return nullptr;
    }
}
static PyObject *limb_count([[maybe_unused]] PyObject *module_object,
                            PyObject *args) {
    PyObject *cap, *local_x;
    if (PyArg_ParseTuple(args, "OO", &cap, &local_x) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    return (session != nullptr) ? session->limb_count(local_x) : nullptr;
}
static PyObject *storage_bytes([[maybe_unused]] PyObject *module_object,
                               PyObject *args) {
    PyObject *cap, *local_x;
    if (PyArg_ParseTuple(args, "OO", &cap, &local_x) == 0) {
        return nullptr;
    }
    auto *session = get(cap);
    return (session != nullptr) ? session->storage_bytes(local_x) : nullptr;
}
static PyObject *from_limbs([[maybe_unused]] PyObject *module_object,
                            PyObject *args) {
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
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
        }
        return nullptr;
    }
}
static PyObject *clear([[maybe_unused]] PyObject *module_object,
                       PyObject *cap) {
    auto *local_s = get(cap);
    if (local_s == nullptr) {
        return nullptr;
    }
    try {
        local_s->clear();
        Py_RETURN_NONE;
    } catch (const std::exception &local_e) {
        PyErr_SetString(PyExc_RuntimeError, local_e.what());
        return nullptr;
    }
}
static PyObject *freeze([[maybe_unused]] PyObject *module_object,
                        PyObject *cap) {
    auto *local_s = get(cap);
    if (local_s == nullptr) {
        return nullptr;
    }
    try {
        local_s->freeze();
        Py_RETURN_NONE;
    } catch (const std::exception &local_e) {
        PyErr_SetString(PyExc_RuntimeError, local_e.what());
        return nullptr;
    }
}
static PyObject *stats([[maybe_unused]] PyObject *module_object,
                       PyObject *cap) {
    auto *local_s = get(cap);
    try {
        return (local_s != nullptr) ? local_s->stats() : nullptr;
    } catch (const std::exception &local_e) {
        PyErr_SetString(PyExc_RuntimeError, local_e.what());
        return nullptr;
    }
}
static PyObject *direct([[maybe_unused]] PyObject *module_object,
                        PyObject *args) {
    PyObject *local_x, *local_y;
    unsigned bits, cutoff;
    const char *mode;
    if (PyArg_ParseTuple(args, "OOIIs", &local_x, &local_y, &bits, &cutoff,
                         &mode) == 0) {
        return nullptr;
    }
    try {
#if KARATSUBA_HAVE64
        if (bits == 64) {
            return Session<uint64_t>(0, 0, cutoff, 64, 0, 0, "Always",
                                     "AdaptiveMask", 0)
                .multiply(local_x, local_y, mode);
        }
#endif
        return Session<uint32_t>(0, 0, cutoff, 64, 0, 0, "Always",
                                 "AdaptiveMask", 0)
            .multiply(local_x, local_y, mode);
    } catch (const std::exception &local_e) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, local_e.what());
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
    // NOLINTNEXTLINE(bugprone-signed-bitwise): CPython macro uses signed flags.
    PyModuleDef_HEAD_INIT,
    "_native",
    nullptr,
    -1,
    methods,
    nullptr,
    nullptr,
    nullptr,
    nullptr,
};
// CPython requires this exact extension initialization symbol.
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__native();
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__native() { return PyModule_Create(&module); }
