#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN
#endif
#include <Python.h> // IWYU pragma: keep

#include <abstract.h>
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <exports.h>
#include <longobject.h>
#include <methodobject.h>
#include <modsupport.h>
#include <moduleobject.h>
#include <new>
#include <object.h>
#include <pycapsule.h>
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
#include <string_view>
#include <tupleobject.h>
#include <vector>

namespace {
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
__extension__ using RadixWide64 = unsigned __int128;
#endif
template <class Limb, class Wide> struct Kernel {
    static_assert(sizeof(Wide) >= 2 * sizeof(Limb));
    using Digits = std::vector<Limb>;
    static void trim(Digits &operand_a) {
        while (!operand_a.empty() && operand_a.back() == 0) {
            operand_a.pop_back();
        }
    }
    static Digits add(const Digits &operand_a, const Digits &operand_b,
                      Wide base) {
        Digits out(std::max(operand_a.size(), operand_b.size()));
        Wide carry = 0;
        for (std::size_t index_i = 0; index_i < out.size(); ++index_i) {
            Wide sum = carry +
                       (index_i < operand_a.size() ? operand_a[index_i] : 0) +
                       (index_i < operand_b.size() ? operand_b[index_i] : 0);
            out[index_i] = static_cast<Limb>(sum % base);
            carry = sum / base;
        }
        if (carry) {
            out.push_back(static_cast<Limb>(carry));
        }
        return out;
    }
    static void subtract(Digits &operand_a, const Digits &operand_b,
                         Wide base) {
        Wide borrow = 0;
        for (std::size_t index_i = 0; index_i < operand_a.size(); ++index_i) {
            Wide sub =
                (index_i < operand_b.size() ? operand_b[index_i] : 0) + borrow;
            borrow = operand_a[index_i] < sub;
            operand_a[index_i] = static_cast<Limb>(Wide(operand_a[index_i]) +
                                                   (borrow ? base : 0) - sub);
        }
        if (borrow) {
            throw std::logic_error("negative magnitude");
        }
        trim(operand_a);
    }
    static void add_shift(Digits &out, const Digits &operand_a,
                          std::size_t shift, Wide base) {
        if (out.size() < operand_a.size() + shift + 1) {
            out.resize(operand_a.size() + shift + 1);
        }
        Wide carry = 0;
        std::size_t index_i = 0;
        for (; index_i < operand_a.size(); ++index_i) {
            Wide sum = Wide(out[index_i + shift]) + operand_a[index_i] + carry;
            out[index_i + shift] = static_cast<Limb>(sum % base);
            carry = sum / base;
        }
        while (carry) {
            if (index_i + shift == out.size()) {
                out.push_back(0);
            }
            Wide sum = Wide(out[index_i + shift]) + carry;
            out[index_i + shift] = static_cast<Limb>(sum % base);
            carry = sum / base;
            ++index_i;
        }
    }
    static Digits schoolbook(const Digits &operand_a, const Digits &operand_b,
                             Wide base) {
        if (operand_a.empty() || operand_b.empty()) {
            return {};
        }
        // Each step including the old output and incoming carry is bounded by
        // (B - 1)^2 + 2(B - 1) = B^2 - 1. The final carry slot is fresh.
        Digits out(operand_a.size() + operand_b.size(), 0);
        for (std::size_t index_i = 0; index_i < operand_a.size(); ++index_i) {
            Wide carry = 0;
            for (std::size_t index_j = 0; index_j < operand_b.size();
                 ++index_j) {
                Wide sum = (Wide(operand_a[index_i]) * operand_b[index_j]) +
                           out[index_i + index_j] + carry;
                out[index_i + index_j] = static_cast<Limb>(sum % base);
                carry = sum / base;
            }
            out[index_i + operand_b.size()] = static_cast<Limb>(carry);
        }
        trim(out);
        return out;
    }
    struct Signed {
        Digits digits;
        bool negative = false;
    };
    static int compare(const Digits &operand_a, const Digits &operand_b) {
        if (operand_a.size() != operand_b.size()) {
            return operand_a.size() < operand_b.size() ? -1 : 1;
        }
        for (std::size_t index_i = operand_a.size(); index_i-- > 0;) {
            if (operand_a[index_i] != operand_b[index_i]) {
                return operand_a[index_i] < operand_b[index_i] ? -1 : 1;
            }
        }
        return 0;
    }
    static Signed signed_add(Signed operand_a, Signed operand_b, Wide base) {
        if (operand_a.negative == operand_b.negative) {
            return {
                add(operand_a.digits, operand_b.digits, base),
                operand_a.negative,
            };
        }
        int cmp = compare(operand_a.digits, operand_b.digits);
        if (cmp == 0) {
            return {};
        }
        if (cmp > 0) {
            subtract(operand_a.digits, operand_b.digits, base);
            return operand_a;
        }
        subtract(operand_b.digits, operand_a.digits, base);
        return operand_b;
    }
    static Signed neg(Signed operand_a) {
        if (!operand_a.digits.empty()) {
            operand_a.negative = !operand_a.negative;
        }
        return operand_a;
    }
    static Signed scale(Signed operand_a, unsigned factor, Wide base) {
        Wide carry = 0;
        for (auto &digit : operand_a.digits) {
            Wide wide_value = (Wide(digit) * factor) + carry;
            digit = static_cast<Limb>(wide_value % base);
            carry = wide_value / base;
        }
        while (carry) {
            operand_a.digits.push_back(static_cast<Limb>(carry % base));
            carry /= base;
        }
        trim(operand_a.digits);
        return operand_a;
    }
    static Signed divide(Signed operand_a, unsigned divisor, Wide base) {
        Wide rem = 0;
        for (std::size_t index_i = operand_a.digits.size(); index_i-- > 0;) {
            Wide wide_value = (rem * base) + operand_a.digits[index_i];
            operand_a.digits[index_i] = static_cast<Limb>(wide_value / divisor);
            rem = wide_value % divisor;
        }
        if (rem) {
            throw std::logic_error("inexact Toom interpolation");
        }
        trim(operand_a.digits);
        if (operand_a.digits.empty()) {
            operand_a.negative = false;
        }
        return operand_a;
    }
    static Digits slice(const Digits &operand_a, std::size_t offset,
                        std::size_t size) {
        if (offset >= operand_a.size()) {
            return {};
        }
        auto end = std::min(operand_a.size(), offset + size);
        Digits wide_value(
            operand_a.begin() + static_cast<Digits::difference_type>(offset),
            operand_a.begin() + static_cast<Digits::difference_type>(end));
        trim(wide_value);
        return wide_value;
    }
    struct Entry {
        Digits operand_a, operand_b, product;
        std::size_t epoch;
    };
    struct Cache {
        std::vector<Entry> entries;
        std::size_t capacity;
        std::size_t calls = 0, hits = 0, prior_hits = 0, shifted = 0,
                    karatsuba = 0, toom3 = 0;
    };
    static const Entry *lookup(Cache *cache, const Digits &operand_a,
                               const Digits &operand_b) {
        if (cache == nullptr) {
            return nullptr;
        }
        for (auto it = cache->entries.rbegin(); it != cache->entries.rend();
             ++it) {
            if ((it->operand_a == operand_a && it->operand_b == operand_b) ||
                (it->operand_a == operand_b && it->operand_b == operand_a)) {
                return &*it;
            }
        }
        return nullptr;
    }
    static void store(Cache *cache, const Digits &operand_a,
                      const Digits &operand_b, const Digits &value) {
        if ((cache == nullptr) || !cache->capacity) {
            return;
        }
        if (cache->entries.size() == cache->capacity) {
            cache->entries.erase(cache->entries.begin());
        }
        cache->entries.push_back({operand_a, operand_b, value, cache->calls});
    }
    // Recursive multiplication is the algorithm implemented here.
    // NOLINTNEXTLINE(misc-no-recursion)
    static Digits multiply(const Digits &operand_a, const Digits &operand_b,
                           Wide base, std::size_t cutoff, bool toom,
                           Cache *cache = nullptr, bool adaptive = false) {
        if (auto *hit = lookup(cache, operand_a, operand_b)) {
            ++cache->hits;
            if (hit->epoch < cache->calls) {
                ++cache->prior_hits;
            }
            return hit->product;
        }
        if (operand_a.empty() || operand_b.empty()) {
            return {};
        }

        if (base < 8 || std::min(operand_a.size(), operand_b.size()) <=
                            std::max<std::size_t>(cutoff, 2)) {
            auto value = schoolbook(operand_a, operand_b, base);
            store(cache, operand_a, operand_b, value);
            return value;
        }
        auto temp_value =
            (std::max(operand_a.size(), operand_b.size()) + 2) / 3;
        std::size_t split_size =
            std::min(operand_a.size(), operand_b.size()) / 2;
        const size_t small = std::min(operand_a.size(), operand_b.size()),
                     large = std::max(operand_a.size(), operand_b.size());
        bool use_three = (toom || adaptive) && 2 * temp_value < small;
        if (adaptive && cache) {
            // Compare the recent operands directly with the endpoint spans.
            // A high block of w limbs starts at large-w, not at w.
            auto matches = [](const Digits &operand_x, const Digits &key,
                              size_t off, size_t count_n) {
                if (off >= operand_x.size()) {
                    return false;
                }
                count_n = std::min(count_n, operand_x.size() - off);
                while (count_n && !operand_x[off + count_n - 1]) {
                    --count_n;
                }
                return count_n == key.size() &&
                       std::equal(
                           key.begin(), key.end(),
                           operand_x.begin() +
                               static_cast<Digits::difference_type>(off));
            };
            const auto count = cache->entries.size();
            for (size_t index_i = 0; index_i < count; ++index_i) {
                const auto &entry_value = cache->entries[count - 1 - index_i];
                auto width_value = std::max(entry_value.operand_a.size(),
                                            entry_value.operand_b.size());
                if (width_value > large || !width_value) {
                    continue;
                }
                auto pair_matches = [&](size_t off) {
                    return (matches(operand_a, entry_value.operand_a, off,
                                    width_value) &&
                            matches(operand_b, entry_value.operand_b, off,
                                    width_value)) ||
                           (matches(operand_a, entry_value.operand_b, off,
                                    width_value) &&
                            matches(operand_b, entry_value.operand_a, off,
                                    width_value));
                };
                bool low = pair_matches(0);
                if (!low && !pair_matches(large - width_value)) {
                    continue;
                }
                const size_t width = low ? width_value : large - width_value;
                const size_t third = low ? width_value : width / 2;
                if ((low || width % 2 == 0) && 2 * third < small &&
                    3 * third >= large) {
                    if (third != temp_value) {
                        ++cache->shifted;
                    }
                    temp_value = third;
                    use_three = true;
                    break;
                }
                if (width >= small / 3 && width <= 2 * small / 3) {
                    if (width != split_size) {
                        ++cache->shifted;
                    }
                    split_size = width;
                    use_three = false;
                    break;
                }
            }
        }
        if (use_three) {
            if (cache) {
                ++cache->toom3;
            }
            auto a0 = slice(operand_a, 0, temp_value),
                 a1 = slice(operand_a, temp_value, temp_value),
                 a2 = slice(operand_a, 2 * temp_value, temp_value);
            auto b0 = slice(operand_b, 0, temp_value),
                 b1 = slice(operand_b, temp_value, temp_value),
                 b2 = slice(operand_b, 2 * temp_value, temp_value);
            // Recursive evaluation of the Toom points is intentional.
            // NOLINTNEXTLINE(misc-no-recursion)
            auto product = [&](const Signed &operand_x,
                               const Signed &operand_y) {
                return Signed{
                    multiply(operand_x.digits, operand_y.digits, base, cutoff,
                             toom, cache, adaptive),
                    operand_x.negative != operand_y.negative,
                };
            };
            auto eval = [&](const Digits &x0, const Digits &x1,
                            const Digits &x2, int point) {
                Signed value{x0, false};
                value = signed_add(
                    value,
                    point < 0 ? neg(Signed{x1, false})
                              : scale(Signed{x1, false},
                                      static_cast<unsigned>(point), base),
                    base);
                return signed_add(value,
                                  scale(Signed{x2, false},
                                        static_cast<unsigned>(point * point),
                                        base),
                                  base);
            };
            auto p0 = product({a0, false}, {b0, false});
            auto p1 = product(eval(a0, a1, a2, 1), eval(b0, b1, b2, 1));
            auto pn = product(eval(a0, a1, a2, -1), eval(b0, b1, b2, -1));
            auto p2 = product(eval(a0, a1, a2, 2), eval(b0, b1, b2, 2));
            auto p4 = product({a2, false}, {b2, false});
            auto c2 =
                signed_add(signed_add(divide(signed_add(p1, pn, base), 2, base),
                                      neg(p0), base),
                           neg(p4), base);
            auto t1 = divide(signed_add(p1, neg(pn), base), 2, base);
            auto c3 = divide(
                signed_add(
                    signed_add(
                        divide(signed_add(signed_add(p2, neg(p0), base),
                                          neg(scale(p4, 16, base)), base),
                               2, base),
                        neg(scale(c2, 2, base)), base),
                    neg(t1), base),
                3, base);
            auto c1 = signed_add(t1, neg(c3), base);
            if (c1.negative || c2.negative || c3.negative) {
                throw std::logic_error("negative Toom coefficient");
            }
            Digits out;
            add_shift(out, p0.digits, 0, base);
            add_shift(out, c1.digits, temp_value, base);
            add_shift(out, c2.digits, 2 * temp_value, base);
            add_shift(out, c3.digits, 3 * temp_value, base);
            add_shift(out, p4.digits, 4 * temp_value, base);
            trim(out);
            store(cache, operand_a, operand_b, out);
            return out;
        }
        if (cache) {
            ++cache->karatsuba;
        }
        auto a0 = slice(operand_a, 0, split_size),
             a1 = slice(operand_a, split_size, operand_a.size());
        auto b0 = slice(operand_b, 0, split_size),
             b1 = slice(operand_b, split_size, operand_b.size());
        auto low = multiply(a0, b0, base, cutoff, toom, cache, adaptive),
             high = multiply(a1, b1, base, cutoff, toom, cache, adaptive);
        auto middle = multiply(add(a0, a1, base), add(b0, b1, base), base,
                               cutoff, toom, cache, adaptive);
        subtract(middle, low, base);
        subtract(middle, high, base);
        Digits out;
        add_shift(out, low, 0, base);
        add_shift(out, middle, split_size, base);
        add_shift(out, high, 2 * split_size, base);
        trim(out);
        store(cache, operand_a, operand_b, out);
        return out;
    }
};

struct CacheBase {
    virtual PyObject *stats() const = 0;
    unsigned long long base;
    unsigned bits;
    virtual ~CacheBase() = default;
};
template <class Limb, class Wide> struct CacheHolder : CacheBase {
    Kernel<Limb, Wide>::Cache cache;
    CacheHolder(unsigned long long operand_b, unsigned count_n,
                std::size_t cap) {
        base = operand_b;
        bits = count_n;
        cache.capacity = cap;
    }
    PyObject *stats() const override {
        return Py_BuildValue("{s:K,s:K,s:K,s:K,s:K,s:K,s:K}", "calls",
                             (unsigned long long)cache.calls, "entries",
                             (unsigned long long)cache.entries.size(), "hits",
                             (unsigned long long)cache.hits, "prior_hits",
                             (unsigned long long)cache.prior_hits, "shifted",
                             (unsigned long long)cache.shifted, "karatsuba",
                             (unsigned long long)cache.karatsuba, "toom3",
                             (unsigned long long)cache.toom3);
    }
};
void destroy_cache(PyObject *capsule) {
    delete static_cast<CacheBase *>(
        PyCapsule_GetPointer(capsule, "karatsuba.radix.cache"));
}
PyObject *create_cache([[maybe_unused]] PyObject *self, PyObject *args) {
    unsigned long long base;
    unsigned bits;
    Py_ssize_t capacity = 128;
    if (PyArg_ParseTuple(args, "KI|n", &base, &bits, &capacity) == 0) {
        return nullptr;
    }
    if (base < 2 || capacity < 0 || capacity > 1024 ||
        (bits != 32 && bits != 64) || (bits == 32 && base > UINT32_MAX)) {
        PyErr_SetString(PyExc_ValueError, "invalid radix cache configuration");
        return nullptr;
    }
    try {
        CacheBase *cache = nullptr;
        if (bits == 32) {
            cache = new CacheHolder<std::uint32_t, std::uint64_t>(
                base, bits, static_cast<std::size_t>(capacity));
        } else {
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
            cache = new CacheHolder<std::uint64_t, RadixWide64>(
                base, bits, static_cast<std::size_t>(capacity));
#else
            PyErr_SetString(PyExc_ValueError,
                            "64-bit packed limbs require 128-bit integers");
            return nullptr;
#endif
        }
        auto *capsule =
            PyCapsule_New(cache, "karatsuba.radix.cache", destroy_cache);
        if (capsule == nullptr) {
            delete cache;
        }
        return capsule;
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    }
}

template <class Limb, class Wide>
PyObject *run(PyObject *operand_x, PyObject *operand_y, Wide base,
              unsigned cutoff, std::string_view algorithm, CacheBase *holder) {
    using K = Kernel<Limb, Wide>;
    static_assert(sizeof(Wide) >= 2 * sizeof(Limb));
    using Digits = K::Digits;
    auto read = [base](PyObject *object, Digits &out) {
        PyObject *seq =
            PySequence_Fast(object, "expected packed limb sequence");
        if (!seq) {
            return false;
        }
        try {
            for (Py_ssize_t index_i = 0;
                 index_i < PySequence_Fast_GET_SIZE(seq); ++index_i) {
                auto wide_value = PyLong_AsUnsignedLongLong(
                    PySequence_Fast_GET_ITEM(seq, index_i));
                if (PyErr_Occurred() || Wide(wide_value) >= base) {
                    if (!PyErr_Occurred()) {
                        PyErr_SetString(PyExc_ValueError,
                                        "packed limb outside base");
                    }
                    Py_DECREF(seq);
                    return false;
                }
                out.push_back(static_cast<Limb>(wide_value));
            }
        } catch (...) {
            Py_DECREF(seq);
            throw;
        }
        Py_DECREF(seq);
        K::trim(out);
        return true;
    };
    Digits operand_a, operand_b;
    if (!read(operand_x, operand_a) || !read(operand_y, operand_b)) {
        return nullptr;
    }
    typename K::Cache local{{}, 128};
    auto *cache = holder
                      ? &static_cast<CacheHolder<Limb, Wide> *>(holder)->cache
                      : &local;
    if (algorithm == "adaptive") {
        ++cache->calls;
    }
    auto result = algorithm == "schoolbook"
                      ? K::schoolbook(operand_a, operand_b, base)
                      : K::multiply(operand_a, operand_b, base, cutoff,
                                    algorithm == "toom3",
                                    algorithm == "adaptive" ? cache : nullptr,
                                    algorithm == "adaptive");
    auto *tuple = PyTuple_New(static_cast<Py_ssize_t>(result.size()));
    if (!tuple) {
        return nullptr;
    }
    for (std::size_t index_i = 0; index_i < result.size(); ++index_i) {
        auto *item = PyLong_FromUnsignedLongLong(result[index_i]);
        if (!item) {
            Py_DECREF(tuple);
            return nullptr;
        }
        PyTuple_SET_ITEM(tuple, static_cast<Py_ssize_t>(index_i), item);
    }
    return tuple;
}
PyObject *cache_stats([[maybe_unused]] PyObject *self, PyObject *capsule) {
    auto *cache = static_cast<CacheBase *>(
        PyCapsule_GetPointer(capsule, "karatsuba.radix.cache"));
    return (cache != nullptr) ? cache->stats() : nullptr;
}
PyObject *py_multiply([[maybe_unused]] PyObject *self, PyObject *args) {
    PyObject *operand_x, *operand_y;
    unsigned long long base;
    unsigned cutoff;
    const char *mode;
    unsigned bits = 32;
    PyObject *capsule = Py_None;
    if (PyArg_ParseTuple(args, "OOKIs|IO", &operand_x, &operand_y, &base,
                         &cutoff, &mode, &bits, &capsule) == 0) {
        return nullptr;
    }
    if (base < 2 || (bits != 32 && bits != 64) ||
        (bits == 32 && base > UINT32_MAX) || cutoff == 0) {
        PyErr_SetString(PyExc_ValueError, "invalid packed base or cutoff");
        return nullptr;
    }
    std::string_view algorithm(mode);
    if (algorithm != "karatsuba" && algorithm != "schoolbook" &&
        algorithm != "toom3" && algorithm != "adaptive") {
        PyErr_SetString(PyExc_ValueError, "unsupported packed algorithm");
        return nullptr;
    }
    CacheBase *holder = nullptr;
    if (capsule != Py_None) {
        holder = static_cast<CacheBase *>(
            PyCapsule_GetPointer(capsule, "karatsuba.radix.cache"));
        if (holder == nullptr) {
            return nullptr;
        }
        if (holder->base != base || holder->bits != bits) {
            PyErr_SetString(PyExc_ValueError, "radix cache context mismatch");
            return nullptr;
        }
    }
    try {
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
        if (bits == 64) {
            return run<std::uint64_t, RadixWide64>(operand_x, operand_y, base,
                                                   cutoff, algorithm, holder);
        }
#else
        if (bits == 64) {
            PyErr_SetString(PyExc_ValueError,
                            "64-bit packed limbs require 128-bit integers");
            return nullptr;
        }
#endif
        return run<std::uint32_t, std::uint64_t>(operand_x, operand_y, base,
                                                 cutoff, algorithm, holder);
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    } catch (const std::exception &entry_value) {
        if (PyErr_Occurred() == nullptr) {
            PyErr_SetString(PyExc_RuntimeError, entry_value.what());
        }
        return nullptr;
    } catch (...) {
        PyErr_SetString(PyExc_RuntimeError, "unknown native arithmetic error");
        return nullptr;
    }
}
PyMethodDef methods[] = {
    {"multiply", py_multiply, METH_VARARGS, "Multiply packed radix limbs."},
    {"stats", cache_stats, METH_O, "Return radix cache and planner counters."},
    {
        "create_cache",
        create_cache,
        METH_VARARGS,
        "Create an opaque bounded radix cache.",
    },
    {nullptr, nullptr, 0, nullptr},
};
PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    "_radix",
    nullptr,
    -1,
    methods,
    nullptr,
    nullptr,
    nullptr,
    nullptr,
};
} // namespace
// CPython requires this module initialization symbol.
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__radix();
// NOLINTNEXTLINE(bugprone-reserved-identifier)
PyMODINIT_FUNC PyInit__radix() { return PyModule_Create(&module); }
