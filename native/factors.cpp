#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN
#endif
#include <Python.h> // IWYU pragma: keep
#include <abstract.h>
#include <algorithm>
#include <bit>
#include <boolobject.h>
#include <cstddef>
#include <cstdint>
#include <exports.h>
#include <listobject.h>
#include <longobject.h>
#include <methodobject.h>
#include <modsupport.h>
#include <moduleobject.h>
#include <new>
#include <object.h>
#include <pyerrors.h>
// CPython defines Py_ssize_t in different public headers on Windows and Unix.
#ifdef _WIN32
#include <pyconfig.h>
#else
#include <pyport.h>
#endif
#include <pytypedefs.h>
#include <queue>
#include <refcount.h>
#include <string_view>
#include <tupleobject.h>
#include <utility>
#include <vector>

// A single call keeps references in a size-weighted heap and asks
// CPython to multiply them, preserving the interpreter's optimized bigint
// implementation.
struct Entry {
    PyObject *value;
    size_t bits;
    size_t order;
};
struct Larger {
    bool operator()(const Entry &left_entry, const Entry &right_entry) const {
        return left_entry.bits != right_entry.bits
                   ? left_entry.bits > right_entry.bits
                   : left_entry.order > right_entry.order;
    }
};
static size_t bits(PyObject *value) {
    PyObject *magnitude = PyNumber_Absolute(value);
    if (magnitude == nullptr) {
        return 0;
    }
    unsigned long long word = PyLong_AsUnsignedLongLong(magnitude);
    Py_DECREF(magnitude);
    if (PyErr_Occurred() == nullptr) {
        return static_cast<size_t>(std::bit_width(word));
    }
    if (PyErr_ExceptionMatches(PyExc_OverflowError) == 0) {
        return 0;
    }
    PyErr_Clear();
    PyObject *length_obj = PyObject_CallMethod(value, "bit_length", nullptr);
    if (length_obj == nullptr) {
        return 0;
    }
    size_t result = PyLong_AsSize_t(length_obj);
    Py_DECREF(length_obj);
    return result;
}
static size_t trailing_bits(PyObject *value) {
    PyObject *magnitude = PyNumber_Absolute(value);
    if (magnitude == nullptr) {
        return 0;
    }
    unsigned long long word = PyLong_AsUnsignedLongLong(magnitude);
    if (PyErr_Occurred() == nullptr) {
        Py_DECREF(magnitude);
        return (word != 0U) ? static_cast<size_t>(std::countr_zero(word)) : 0;
    }
    if (PyErr_ExceptionMatches(PyExc_OverflowError) == 0) {
        Py_DECREF(magnitude);
        return 0;
    }
    PyErr_Clear();
    PyObject *neg = PyNumber_Negative(magnitude);
    PyObject *low = (neg != nullptr) ? PyNumber_And(magnitude, neg) : nullptr;
    Py_XDECREF(neg);
    Py_DECREF(magnitude);
    if (low == nullptr) {
        return 0;
    }
    size_t result = bits(low);
    Py_DECREF(low);
    return (result != 0U) ? result - 1 : 0;
}
// Recursive divide-and-conquer gives a balanced multiplication tree.
// NOLINTNEXTLINE(misc-no-recursion)
static PyObject *balanced_product(PyObject **values, Py_ssize_t begin,
                                  Py_ssize_t end) {
    if (begin == end) {
        return PyLong_FromLong(1);
    }
    if (end - begin == 1) {
        Py_INCREF(values[begin]);
        return values[begin];
    }
    Py_ssize_t middle = begin + ((end - begin) / 2);
    PyObject *left = balanced_product(values, begin, middle);
    if (left == nullptr) {
        return nullptr;
    }
    PyObject *right = balanced_product(values, middle, end);
    if (right == nullptr) {
        Py_DECREF(left);
        return nullptr;
    }
    PyObject *result = PyNumber_Multiply(left, right);
    Py_DECREF(left);
    Py_DECREF(right);
    return result;
}
static PyObject *product_impl(PyObject * /*unused*/, PyObject *args) {
    PyObject *iterable;
    const char *mode = "weighted";
    if (PyArg_ParseTuple(args, "O|s", &iterable, &mode) == 0) {
        return nullptr;
    }
    const bool balanced = std::string_view(mode) == "balanced";
    const bool packed = std::string_view(mode) == "packed32" ||
                        std::string_view(mode) == "packed64";
    if (!balanced && !packed && std::string_view(mode) != "weighted") {
        PyErr_SetString(PyExc_ValueError, "unknown product strategy");
        return nullptr;
    }
    PyObject *seq = PySequence_Tuple(iterable);
    if (seq == nullptr) {
        return nullptr;
    }
    if (packed) {
        uint64_t limit =
            std::string_view(mode) == "packed32" ? UINT32_MAX : UINT64_MAX;
        uint64_t accumulator = 1;
        bool negative = false;
        PyObject *chunks = PyList_New(0);
        if (chunks == nullptr) {
            Py_DECREF(seq);
            return nullptr;
        }
        auto append = [&]() -> bool {
            PyObject *number = PyLong_FromUnsignedLongLong(accumulator);
            if (negative && number) {
                PyObject *tmp = PyNumber_Negative(number);
                Py_DECREF(number);
                number = tmp;
            }
            if (!number) {
                return false;
            }
            int status = PyList_Append(chunks, number);
            Py_DECREF(number);
            accumulator = 1;
            negative = false;
            return status == 0;
        };
        for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq);
             ++index) {
            PyObject *operand = PySequence_Fast_GET_ITEM(seq, index);
            if (!PyLong_Check(operand)) {
                PyErr_SetString(PyExc_TypeError, "factors must be integers");
                Py_DECREF(chunks);
                Py_DECREF(seq);
                return nullptr;
            }
            PyObject *magnitude = PyNumber_Absolute(operand);
            if (magnitude == nullptr) {
                Py_DECREF(chunks);
                Py_DECREF(seq);
                return nullptr;
            }
            uint64_t value = PyLong_AsUnsignedLongLong(magnitude);
            Py_DECREF(magnitude);
            bool large = PyErr_Occurred() != nullptr;
            if (large) {
                PyErr_Clear();
            }
            if (large || value > limit) {
                if (!append() || PyList_Append(chunks, operand) < 0) {
                    Py_DECREF(chunks);
                    Py_DECREF(seq);
                    return nullptr;
                }
                continue;
            }
            if ((value != 0U) && accumulator > limit / value && !append()) {
                Py_DECREF(chunks);
                Py_DECREF(seq);
                return nullptr;
            }
            accumulator *= value;
            PyObject *zero = PyLong_FromLong(0);
            int sign = PyObject_RichCompareBool(operand, zero, Py_LT);
            Py_DECREF(zero);
            if (sign < 0) {
                Py_DECREF(chunks);
                Py_DECREF(seq);
                return nullptr;
            }
            negative = negative != (sign != 0);
        }
        if (!append()) {
            Py_DECREF(chunks);
            Py_DECREF(seq);
            return nullptr;
        }
        Py_DECREF(seq);
        PyObject *result = balanced_product(PySequence_Fast_ITEMS(chunks), 0,
                                            PyList_GET_SIZE(chunks));
        Py_DECREF(chunks);

        return result;
    }
    if (balanced) {
        for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq);
             ++index) {
            if (!PyLong_Check(PySequence_Fast_GET_ITEM(seq, index))) {
                Py_DECREF(seq);
                PyErr_SetString(PyExc_TypeError, "factors must be integers");
                return nullptr;
            }
        }
        PyObject *result = balanced_product(PySequence_Fast_ITEMS(seq), 0,
                                            PySequence_Fast_GET_SIZE(seq));
        Py_DECREF(seq);
        return result;
    }
    // Reserve before acquiring any heap references. Every merge removes two
    // entries before appending one, so all subsequent pushes are
    // allocation-free.
    std::vector<Entry> storage;
    try {
        storage.reserve(static_cast<size_t>(PyTuple_GET_SIZE(seq)));
    } catch (...) {
        Py_DECREF(seq);
        throw;
    }
    std::priority_queue<Entry, std::vector<Entry>, Larger> heap(
        Larger{}, std::move(storage));
    size_t order = 0;
    auto cleanup = [&] {
        while (!heap.empty()) {
            Py_DECREF(heap.top().value);
            heap.pop();
        }
        Py_DECREF(seq);
    };
    auto count = PySequence_Fast_GET_SIZE(seq);
    for (Py_ssize_t index = 0; index < count; ++index) {
        PyObject *operand = PySequence_Fast_GET_ITEM(seq, index);
        if (!PyLong_Check(operand)) {
            PyErr_SetString(PyExc_TypeError, "factors must be integers");
            cleanup();
            return nullptr;
        }
        size_t width = bits(operand);
        if (PyErr_Occurred() != nullptr) {
            cleanup();
            return nullptr;
        }
        Py_INCREF(operand);
        heap.push({operand, width, order++});
    }
    Py_DECREF(seq);
    if (heap.empty()) {
        return PyLong_FromLong(1);
    }
    while (heap.size() > 1) {
        Entry left_entry = heap.top();
        heap.pop();
        Entry right_entry = heap.top();
        heap.pop();
        PyObject *value =
            PyNumber_Multiply(left_entry.value, right_entry.value);
        Py_DECREF(left_entry.value);
        Py_DECREF(right_entry.value);
        if (value == nullptr) {
            while (!heap.empty()) {
                Py_DECREF(heap.top().value);
                heap.pop();
            }
            return nullptr;
        }
        size_t width = bits(value);
        if (PyErr_Occurred() != nullptr) {
            Py_DECREF(value);
            while (!heap.empty()) {
                Py_DECREF(heap.top().value);
                heap.pop();
            }
            return nullptr;
        }
        heap.push({value, width, order++});
    }
    return heap.top().value;
}
static PyObject *verify_impl(PyObject * /*unused*/, PyObject *args) {
    PyObject *target, *pairs;
    if (PyArg_ParseTuple(args, "OO", &target, &pairs) == 0) {
        return nullptr;
    }
    if (!PyLong_Check(target)) {
        PyErr_SetString(PyExc_TypeError, "target must be integer");
        return nullptr;
    }
    PyObject *seq = PySequence_Tuple(pairs);
    if (seq == nullptr) {
        return nullptr;
    }
    PyObject *snapshot = PyList_New(PySequence_Fast_GET_SIZE(seq));
    if (snapshot == nullptr) {
        Py_DECREF(seq);
        return nullptr;
    }
    for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq); ++index) {
        PyObject *pair = PySequence_Tuple(PySequence_Fast_GET_ITEM(seq, index));
        if (pair == nullptr) {
            Py_DECREF(snapshot);
            Py_DECREF(seq);
            return nullptr;
        }
        PyList_SET_ITEM(snapshot, index, pair);
    }
    Py_DECREF(seq);
    seq = snapshot;
    bool zero_product = false;
    for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq); ++index) {
        PyObject *item = PySequence_Fast(PySequence_Fast_GET_ITEM(seq, index),
                                         "factor must be a pair");
        if (item == nullptr) {
            Py_DECREF(seq);
            return nullptr;
        }
        if (PySequence_Fast_GET_SIZE(item) != 2) {
            Py_DECREF(item);
            Py_DECREF(seq);
            PyErr_SetString(PyExc_ValueError, "factor must be a pair");
            return nullptr;
        }
        PyObject *base = PySequence_Fast_GET_ITEM(item, 0);
        PyObject *exponent = PySequence_Fast_GET_ITEM(item, 1);
        if (!PyLong_Check(base) || !PyLong_Check(exponent)) {
            Py_DECREF(item);
            Py_DECREF(seq);
            PyErr_SetString(PyExc_TypeError,
                            "bases and exponents must be integers");
            return nullptr;
        }
        PyObject *zero = PyLong_FromLong(0);
        int is_zero = PyObject_RichCompareBool(base, zero, Py_EQ);
        int negative = PyObject_RichCompareBool(exponent, zero, Py_LT);
        int positive = PyObject_RichCompareBool(exponent, zero, Py_GT);
        Py_DECREF(zero);
        Py_DECREF(item);
        if (negative != 0 || is_zero < 0 || positive < 0) {
            Py_DECREF(seq);
            if (negative > 0) {
                PyErr_SetString(PyExc_ValueError,
                                "exponents must be nonnegative");
            }
            return nullptr;
        }
        zero_product = zero_product || ((is_zero != 0) && (positive != 0));
    }
    if (zero_product) {
        Py_DECREF(seq);
        PyObject *zero = PyLong_FromLong(0);
        int equal = PyObject_RichCompareBool(target, zero, Py_EQ);
        Py_DECREF(zero);
        return equal < 0 ? nullptr : PyBool_FromLong(equal);
    }
    // Strip all powers of two before checking exact trailing-zero and bit
    // bounds.
    size_t target_width = bits(target), twos = 0, lower = 1, upper = 0;
    bool odd_nonunit = false;
    for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq); ++index) {
        PyObject *item = PySequence_Fast(PySequence_Fast_GET_ITEM(seq, index),
                                         "factor must be a pair");
        if (item == nullptr) {
            Py_DECREF(seq);
            return nullptr;
        }
        PyObject *base = PySequence_Fast_GET_ITEM(item, 0);
        PyObject *exponent = PySequence_Fast_GET_ITEM(item, 1);
        size_t trailing = trailing_bits(base);
        if (PyErr_Occurred() != nullptr) {
            Py_DECREF(item);
            Py_DECREF(seq);
            return nullptr;
        }
        PyObject *magnitude = PyNumber_Absolute(base);
        if (magnitude == nullptr) {
            Py_DECREF(item);
            Py_DECREF(seq);
            return nullptr;
        }
        PyObject *amount = PyLong_FromSize_t(trailing);
        PyObject *odd =
            (amount != nullptr) ? PyNumber_Rshift(magnitude, amount) : nullptr;
        Py_XDECREF(amount);
        Py_DECREF(magnitude);
        if (odd == nullptr) {
            Py_DECREF(item);
            Py_DECREF(seq);
            return nullptr;
        }
        size_t width = bits(odd);
        Py_DECREF(odd);
        unsigned long long exp = PyLong_AsUnsignedLongLong(exponent);
        if (PyErr_Occurred() != nullptr) {
            PyErr_Clear();
            exp = ~0ULL;
        }
        Py_DECREF(item);
        if ((trailing != 0U) &&
            exp > (target_width - std::min(twos, target_width)) / trailing) {
            Py_DECREF(seq);
            Py_RETURN_FALSE;
        }
        twos += trailing * exp;
        if (width > 1 && (exp != 0U)) {
            odd_nonunit = true;
            if (exp > target_width / (width - 1)) {
                Py_DECREF(seq);
                Py_RETURN_FALSE;
            }
            size_t add = (width - 1) * exp;
            if (lower > target_width || add > target_width - lower) {
                Py_DECREF(seq);
                Py_RETURN_FALSE;
            }
            lower += add;
            if ((width != 0U) && (upper > target_width ||
                                  exp > (target_width - upper) / width)) {
                upper = target_width;
            } else {
                upper += size_t(exp * width);
            }
        }
    }
    size_t target_twos = trailing_bits(target);
    if (PyErr_Occurred() != nullptr) {
        Py_DECREF(seq);
        return nullptr;
    }
    if (twos != target_twos ||
        (odd_nonunit && (twos > target_width || lower > target_width - twos ||
                         upper < target_width - twos))) {
        Py_DECREF(seq);
        Py_RETURN_FALSE;
    }
    if (!odd_nonunit && target_width != twos + 1) {
        Py_DECREF(seq);
        Py_RETURN_FALSE;
    }
    uint64_t residue = 1;
    for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq); ++index) {
        PyObject *item = PySequence_Fast_GET_ITEM(seq, index);
        PyObject *base = PyTuple_GET_ITEM(item, 0);
        PyObject *exponent = PyTuple_GET_ITEM(item, 1);
        uint64_t value = PyLong_AsUnsignedLongLongMask(base);
        if (PyErr_Occurred() != nullptr) {
            Py_DECREF(seq);
            return nullptr;
        }
        unsigned long long exp = PyLong_AsUnsignedLongLong(exponent);
        if (PyErr_Occurred() != nullptr) {
            PyErr_Clear();
            PyObject *one = PyLong_FromLong(1), *shift = PyLong_FromLong(64);
            PyObject *modulus = (one != nullptr) && (shift != nullptr)
                                    ? PyNumber_Lshift(one, shift)
                                    : nullptr;
            Py_XDECREF(one);
            Py_XDECREF(shift);
            PyObject *power = (modulus != nullptr)
                                  ? PyNumber_Power(base, exponent, modulus)
                                  : nullptr;
            Py_XDECREF(modulus);
            if (power == nullptr) {
                Py_DECREF(seq);
                return nullptr;
            }
            residue *= PyLong_AsUnsignedLongLongMask(power);
            Py_DECREF(power);
            if (PyErr_Occurred() != nullptr) {
                Py_DECREF(seq);
                return nullptr;
            }
            continue;
        }
        uint64_t power = 1;
        while (exp != 0U) {
            if ((exp & 1ULL) != 0U) {
                power *= value;
            }
            value *= value;
            exp >>= 1U;
        }
        residue *= power;
    }
    uint64_t expected = PyLong_AsUnsignedLongLongMask(target);
    if (PyErr_Occurred() != nullptr) {
        Py_DECREF(seq);
        return nullptr;
    }
    if (residue != expected) {
        Py_DECREF(seq);
        Py_RETURN_FALSE;
    }
    PyObject *powers = PyList_New(0);
    if (powers == nullptr) {
        Py_DECREF(seq);
        return nullptr;
    }
    for (Py_ssize_t index = 0; index < PySequence_Fast_GET_SIZE(seq); ++index) {
        PyObject *item = PySequence_Fast_GET_ITEM(seq, index);
        PyObject *base = PyTuple_GET_ITEM(item, 0);
        PyObject *exponent = PyTuple_GET_ITEM(item, 1);
        size_t trailing = trailing_bits(base);
        if (PyErr_Occurred() != nullptr) {
            Py_DECREF(powers);
            Py_DECREF(seq);
            return nullptr;
        }
        PyObject *amount = PyLong_FromSize_t(trailing);
        PyObject *odd =
            (amount != nullptr) ? PyNumber_Rshift(base, amount) : nullptr;
        Py_XDECREF(amount);
        if (odd == nullptr) {
            Py_DECREF(powers);
            Py_DECREF(seq);
            return nullptr;
        }
        PyObject *power = PyNumber_Power(odd, exponent, Py_None);
        Py_DECREF(odd);
        if ((power == nullptr) || PyList_Append(powers, power) < 0) {
            Py_XDECREF(power);
            Py_DECREF(powers);
            Py_DECREF(seq);
            return nullptr;
        }
        Py_DECREF(power);
    }
    Py_DECREF(seq);
    PyObject *total = balanced_product(PySequence_Fast_ITEMS(powers), 0,
                                       PyList_GET_SIZE(powers));
    Py_DECREF(powers);
    if (total == nullptr) {
        return nullptr;
    }
    PyObject *amount = PyLong_FromSize_t(twos);
    PyObject *reduced =
        (amount != nullptr) ? PyNumber_Rshift(target, amount) : nullptr;
    Py_XDECREF(amount);
    if (reduced == nullptr) {
        Py_DECREF(total);
        return nullptr;
    }
    int equal = PyObject_RichCompareBool(reduced, total, Py_EQ);
    Py_DECREF(reduced);
    Py_DECREF(total);
    if (equal < 0) {
        return nullptr;
    }
    return PyBool_FromLong(equal);
}
static PyObject *product(PyObject *self, PyObject *args) {
    try {
        return product_impl(self, args);
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    } catch (...) {
        PyErr_SetString(PyExc_RuntimeError, "native product failed");
        return nullptr;
    }
}
static PyObject *verify(PyObject *self, PyObject *args) {
    try {
        return verify_impl(self, args);
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    } catch (...) {
        PyErr_SetString(PyExc_RuntimeError, "native verification failed");
        return nullptr;
    }
}
static PyMethodDef methods[] = {
    {"product", product, METH_VARARGS, nullptr},
    {"verify_factorization", verify, METH_VARARGS, nullptr},
    {nullptr, nullptr, 0, nullptr},
};
static PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    "_factors",
    nullptr,
    -1,
    methods,
    nullptr,
    nullptr,
    nullptr,
    nullptr,
};
// CPython requires this exported module initialization symbol.
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__factors();
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__factors() { return PyModule_Create(&module); }
