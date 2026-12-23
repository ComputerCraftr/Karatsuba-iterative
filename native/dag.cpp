// Finite substitution products. Only two successive symbol layers are live.
#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN
#endif
// Python.h must come first and owns the supported CPython ABI includes.
#include <Python.h> // IWYU pragma: keep

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <exports.h>
#include <limits>
#include <longobject.h>
#include <methodobject.h>
#include <modsupport.h>
#include <moduleobject.h>
#include <new>
#include <pyerrors.h>
// CPython defines Py_ssize_t in different public headers on Windows and Unix.
#ifdef _WIN32
#include <pyconfig.h>
#else
#include <pyport.h>
#endif
#include <pytypedefs.h>
#include <refcount.h>
#include <stdexcept>
#include <tupleobject.h>
#include <vector>

namespace {
using Digit = std::uint32_t;
using Wide = std::uint64_t;
using Word = std::vector<Digit>;
struct Part {
    Word limbs;
    std::size_t length = 0;
};

Word read(PyObject *obj, Wide limit) {
    if (!PyTuple_Check(obj)) {
        throw std::invalid_argument("expected tuple");
    }
    Word out;
    for (Py_ssize_t index = 0; index < PyTuple_GET_SIZE(obj); ++index) {
        auto digit = PyLong_AsUnsignedLongLong(PyTuple_GET_ITEM(obj, index));
        if ((PyErr_Occurred() != nullptr) || digit >= limit) {
            throw std::invalid_argument("invalid digit or symbol");
        }
        out.push_back(static_cast<Digit>(digit));
    }
    return out;
}

// dest += source * scalar * packed_base^offset. Each step is at most
// (packed_base-1)^2 + 2(packed_base-1) = packed_base^2-1, including both
// destination and carry.
void accumulate(Word &dest, const Word &source, std::size_t offset, Wide scalar,
                Wide packed_base) {
    if ((scalar == 0U) || source.empty()) {
        return;
    }
    if (offset > dest.max_size() - source.size()) {
        throw std::length_error("word too long");
    }
    dest.resize(std::max(dest.size(), offset + source.size()));
    Wide carry = 0;
    std::size_t index = 0;
    for (; index < source.size() || (carry != 0U); ++index) {
        if (offset + index == dest.size()) {
            dest.push_back(0);
        }
        Wide term = carry + dest[offset + index] +
                    (index < source.size() ? scalar * source[index] : 0);
        dest[offset + index] = static_cast<Digit>(term % packed_base);
        carry = term / packed_base;
    }
}

PyObject *run(PyObject * /*self*/, PyObject *args) {
    PyObject *scalar, *seed, *rules, *coding;
    Py_ssize_t depth;
    unsigned long long base;
    if (PyArg_ParseTuple(args, "KnOOOO", &base, &depth, &scalar, &seed, &rules,
                         &coding) == 0) {
        return nullptr;
    }
    try {
        if (base < 2 || base > UINT32_MAX || depth < 0 ||
            !PyTuple_Check(rules)) {
            throw std::invalid_argument("invalid radix, depth or rules");
        }
        Wide packed_base = 1;
        Word powers;
        while (packed_base <= UINT32_MAX / base) {
            powers.push_back(static_cast<Digit>(packed_base));
            packed_base *= base;
        }
        const auto digits = read(coding, base);
        if (digits.size() !=
            static_cast<std::size_t>(PyTuple_GET_SIZE(rules))) {
            throw std::invalid_argument("missing symbol coding");
        }
        const auto input = read(seed, digits.size());
        const auto factor = read(scalar, packed_base);
        std::vector<Word> substitutions;
        std::vector<Part> layer(digits.size());
        for (std::size_t index = 0; index < digits.size(); ++index) {
            substitutions.push_back(
                read(PyTuple_GET_ITEM(rules, index), digits.size()));
            layer[index].length = 1;
            accumulate(layer[index].limbs, factor, 0, digits[index],
                       packed_base);
        }
        auto join = [&](const Word &word) {
            Part result;
            // Traverse from the right so each suffix offset is known once.
            for (auto it = word.rbegin(); it != word.rend(); ++it) {
                const auto &child = layer[*it];
                if (child.length >
                    std::numeric_limits<std::size_t>::max() - result.length) {
                    throw std::overflow_error("digit length overflow");
                }
                accumulate(result.limbs, child.limbs,
                           result.length / powers.size(),
                           powers[result.length % powers.size()], packed_base);
                result.length += child.length;
            }
            return result;
        };
        for (Py_ssize_t level = 0; level < depth; ++level) {
            std::vector<Part> next;
            next.reserve(substitutions.size());
            for (const auto &word : substitutions) {
                next.push_back(join(word));
            }
            layer.swap(next);
        }
        auto result = join(input);
        auto *limbs = PyTuple_New(static_cast<Py_ssize_t>(result.limbs.size()));
        if (limbs == nullptr) {
            return nullptr;
        }
        for (std::size_t index = 0; index < result.limbs.size(); ++index) {
            auto *term = PyLong_FromUnsignedLong(result.limbs[index]);
            if (term == nullptr) {
                Py_DECREF(limbs);
                return nullptr;
            }
            PyTuple_SET_ITEM(limbs, static_cast<Py_ssize_t>(index), term);
        }
        return Py_BuildValue("NK", limbs,
                             static_cast<unsigned long long>(result.length));
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    } catch (const std::overflow_error &error) {
        PyErr_SetString(PyExc_OverflowError, error.what());
    } catch (const std::exception &error) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_ValueError, error.what());
        }
    }
    return nullptr;
}
// Boundary conversion between CPython integers and base 2^31. At most
// 30 residual bits plus one byte (or seven bits plus one limb) are live.
PyObject *pack31(PyObject * /*self*/, PyObject *value) {
    if (!PyLong_Check(value) || (PyLong_IsNegative(value) != 0)) {
        PyErr_SetString(PyExc_ValueError, "expected a nonnegative integer");
        return nullptr;
    }
    constexpr int flags =
        Py_ASNATIVEBYTES_LITTLE_ENDIAN | Py_ASNATIVEBYTES_UNSIGNED_BUFFER;
    auto byte_count = PyLong_AsNativeBytes(value, nullptr, 0, flags);
    if (byte_count < 0) {
        return nullptr;
    }
    try {
        std::vector<unsigned char> bytes(static_cast<std::size_t>(byte_count));
        if (PyLong_AsNativeBytes(value, bytes.data(), byte_count, flags) < 0) {
            return nullptr;
        }
        Word out;
        Wide buffer = 0;
        unsigned live = 0;
        for (Wide byte : bytes) {
            buffer |= byte << live;
            live += 8;
            if (live >= 31) {
                out.push_back(static_cast<Digit>(buffer & 0x7fffffffU));
                buffer >>= 31U;
                live -= 31;
            }
        }
        if (buffer != 0U) {
            out.push_back(static_cast<Digit>(buffer));
        }
        while (!out.empty() && (out.back() == 0U)) {
            out.pop_back();
        }
        auto *result = PyTuple_New(static_cast<Py_ssize_t>(out.size()));
        if (result == nullptr) {
            return nullptr;
        }
        for (std::size_t index = 0; index < out.size(); ++index) {
            auto *term = PyLong_FromUnsignedLong(out[index]);
            if (term == nullptr) {
                Py_DECREF(result);
                return nullptr;
            }
            PyTuple_SET_ITEM(result, static_cast<Py_ssize_t>(index), term);
        }
        return result;
    } catch (...) {
        return PyErr_NoMemory();
    }
}
PyObject *unpack31(PyObject * /*self*/, PyObject *value) {
    try {
        auto limbs = read(value, Wide(1) << 31U);
        if (limbs.empty()) {
            return PyLong_FromLong(0);
        }
        std::vector<unsigned char> bytes;
        Wide buffer = 0;
        unsigned live = 0;
        for (Wide limb : limbs) {
            buffer |= limb << live;
            live += 31;
            while (live >= 8) {
                bytes.push_back(static_cast<unsigned char>(buffer));
                buffer >>= 8U;
                live -= 8;
            }
        }
        if (live != 0U) {
            bytes.push_back(static_cast<unsigned char>(buffer));
        }
        return PyLong_FromUnsignedNativeBytes(bytes.data(), bytes.size(),
                                              Py_ASNATIVEBYTES_LITTLE_ENDIAN);
    } catch (const std::invalid_argument &error) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_ValueError, error.what());
        }
        return nullptr;
    } catch (...) {
        return PyErr_NoMemory();
    }
}
PyMethodDef methods[] = {
    {"pack31", pack31, METH_O, "Pack a magnitude in binary limbs."},
    {"unpack31", unpack31, METH_O, "Decode a magnitude from binary limbs."},
    {"run", run, METH_VARARGS, "Evaluate a packed substitution product."},
    {nullptr, nullptr, 0, nullptr},
};
PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    "_dag",
    nullptr,
    -1,
    methods,
    nullptr,
    nullptr,
    nullptr,
    nullptr,
};
} // namespace
// CPython requires PyInit_ followed by the exact module name.
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__dag();
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__dag() { return PyModule_Create(&module); }
