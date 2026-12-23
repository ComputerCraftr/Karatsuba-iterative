#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
template <class Limb, class Wide> struct Kernel {
    static_assert(sizeof(Wide) >= 2 * sizeof(Limb));
    using Digits = std::vector<Limb>;
    static void trim(Digits &a) {
        while (!a.empty() && a.back() == 0)
            a.pop_back();
    }
    static Digits add(const Digits &a, const Digits &b, Wide base) {
        Digits out(std::max(a.size(), b.size()));
        Wide carry = 0;
        for (std::size_t i = 0; i < out.size(); ++i) {
            Wide sum =
                carry + (i < a.size() ? a[i] : 0) + (i < b.size() ? b[i] : 0);
            out[i] = static_cast<Limb>(sum % base);
            carry = sum / base;
        }
        if (carry)
            out.push_back(static_cast<Limb>(carry));
        return out;
    }
    static void subtract(Digits &a, const Digits &b, Wide base) {
        Wide borrow = 0;
        for (std::size_t i = 0; i < a.size(); ++i) {
            Wide sub = (i < b.size() ? b[i] : 0) + borrow;
            borrow = a[i] < sub;
            a[i] = static_cast<Limb>(Wide(a[i]) + (borrow ? base : 0) - sub);
        }
        if (borrow)
            throw std::logic_error("negative magnitude");
        trim(a);
    }
    static void add_shift(Digits &out, const Digits &a, std::size_t shift,
                          Wide base) {
        if (out.size() < a.size() + shift + 1)
            out.resize(a.size() + shift + 1);
        Wide carry = 0;
        std::size_t i = 0;
        for (; i < a.size(); ++i) {
            Wide sum = Wide(out[i + shift]) + a[i] + carry;
            out[i + shift] = static_cast<Limb>(sum % base);
            carry = sum / base;
        }
        while (carry) {
            if (i + shift == out.size())
                out.push_back(0);
            Wide sum = Wide(out[i + shift]) + carry;
            out[i + shift] = static_cast<Limb>(sum % base);
            carry = sum / base;
            ++i;
        }
    }
    static Digits schoolbook(const Digits &a, const Digits &b, Wide base) {
        if (a.empty() || b.empty())
            return {};
        // Each step including the old output and incoming carry is bounded by
        // (B - 1)^2 + 2(B - 1) = B^2 - 1. The final carry slot is fresh.
        Digits out(a.size() + b.size(), 0);
        for (std::size_t i = 0; i < a.size(); ++i) {
            Wide carry = 0;
            for (std::size_t j = 0; j < b.size(); ++j) {
                Wide sum = Wide(a[i]) * b[j] + out[i + j] + carry;
                out[i + j] = static_cast<Limb>(sum % base);
                carry = sum / base;
            }
            out[i + b.size()] = static_cast<Limb>(carry);
        }
        trim(out);
        return out;
    }
    struct Signed {
        Digits digits;
        bool negative = false;
    };
    static int compare(const Digits &a, const Digits &b) {
        if (a.size() != b.size())
            return a.size() < b.size() ? -1 : 1;
        for (std::size_t i = a.size(); i-- > 0;)
            if (a[i] != b[i])
                return a[i] < b[i] ? -1 : 1;
        return 0;
    }
    static Signed signed_add(Signed a, Signed b, Wide base) {
        if (a.negative == b.negative)
            return {add(a.digits, b.digits, base), a.negative};
        int cmp = compare(a.digits, b.digits);
        if (cmp == 0)
            return {};
        if (cmp > 0) {
            subtract(a.digits, b.digits, base);
            return a;
        }
        subtract(b.digits, a.digits, base);
        return b;
    }
    static Signed neg(Signed a) {
        if (!a.digits.empty())
            a.negative = !a.negative;
        return a;
    }
    static Signed scale(Signed a, unsigned factor, Wide base) {
        Wide carry = 0;
        for (auto &digit : a.digits) {
            Wide v = Wide(digit) * factor + carry;
            digit = static_cast<Limb>(v % base);
            carry = v / base;
        }
        while (carry) {
            a.digits.push_back(static_cast<Limb>(carry % base));
            carry /= base;
        }
        trim(a.digits);
        return a;
    }
    static Signed divide(Signed a, unsigned divisor, Wide base) {
        Wide rem = 0;
        for (std::size_t i = a.digits.size(); i-- > 0;) {
            Wide v = rem * base + a.digits[i];
            a.digits[i] = static_cast<Limb>(v / divisor);
            rem = v % divisor;
        }
        if (rem)
            throw std::logic_error("inexact Toom interpolation");
        trim(a.digits);
        if (a.digits.empty())
            a.negative = false;
        return a;
    }
    static Digits slice(const Digits &a, std::size_t offset, std::size_t size) {
        if (offset >= a.size())
            return {};
        auto end = std::min(a.size(), offset + size);
        Digits v(a.begin() + offset, a.begin() + end);
        trim(v);
        return v;
    }
    struct Entry {
        Digits a, b, product;
        std::size_t epoch;
    };
    struct Cache {
        std::vector<Entry> entries;
        std::size_t capacity;
        std::size_t calls = 0, hits = 0, prior_hits = 0, shifted = 0,
                    karatsuba = 0, toom3 = 0;
    };
    static const Entry *lookup(Cache *cache, const Digits &a, const Digits &b) {
        if (!cache)
            return nullptr;
        for (auto it = cache->entries.rbegin(); it != cache->entries.rend();
             ++it)
            if ((it->a == a && it->b == b) || (it->a == b && it->b == a))
                return &*it;
        return nullptr;
    }
    static void store(Cache *cache, const Digits &a, const Digits &b,
                      const Digits &value) {
        if (!cache || !cache->capacity)
            return;
        if (cache->entries.size() == cache->capacity)
            cache->entries.erase(cache->entries.begin());
        cache->entries.push_back({a, b, value, cache->calls});
    }
    static Digits multiply(const Digits &a, const Digits &b, Wide base,
                           std::size_t cutoff, bool toom,
                           Cache *cache = nullptr, bool adaptive = false) {
        if (auto *hit = lookup(cache, a, b)) {
            ++cache->hits;
            if (hit->epoch < cache->calls)
                ++cache->prior_hits;
            return hit->product;
        }
        if (a.empty() || b.empty())
            return {};

        if (base < 8 ||
            std::min(a.size(), b.size()) <= std::max<std::size_t>(cutoff, 2)) {
            auto value = schoolbook(a, b, base);
            store(cache, a, b, value);
            return value;
        }
        auto t = (std::max(a.size(), b.size()) + 2) / 3;
        std::size_t m = std::min(a.size(), b.size()) / 2;
        const size_t small = std::min(a.size(), b.size()),
                     large = std::max(a.size(), b.size());
        bool use_three = (toom || adaptive) && 2 * t < small;
        if (adaptive && cache) {
            // Compare the recent operands directly with the endpoint spans.
            // A high block of w limbs starts at large-w, not at w.
            auto matches = [](const Digits &x, const Digits &key, size_t off,
                              size_t n) {
                if (off >= x.size())
                    return false;
                n = std::min(n, x.size() - off);
                while (n && !x[off + n - 1])
                    --n;
                return n == key.size() &&
                       std::equal(key.begin(), key.end(), x.begin() + off);
            };
            const auto count = cache->entries.size();
            for (size_t i = 0; i < std::min<size_t>(count, 8); ++i) {
                const auto &e = cache->entries[count - 1 - i];
                auto w = std::max(e.a.size(), e.b.size());
                if (w > large || !w)
                    continue;
                auto pair_matches = [&](size_t off) {
                    return (matches(a, e.a, off, w) &&
                            matches(b, e.b, off, w)) ||
                           (matches(a, e.b, off, w) && matches(b, e.a, off, w));
                };
                bool low = pair_matches(0);
                if (!low && !pair_matches(large - w))
                    continue;
                const size_t width = low ? w : large - w;
                const size_t third = low ? w : width / 2;
                if ((low || width % 2 == 0) && 2 * third < small &&
                    3 * third >= large) {
                    if (third != t)
                        ++cache->shifted;
                    t = third;
                    use_three = true;
                    break;
                }
                if (width >= small / 3 && width <= 2 * small / 3) {
                    if (width != m)
                        ++cache->shifted;
                    m = width;
                    use_three = false;
                    break;
                }
            }
        }
        if (use_three) {
            if (cache)
                ++cache->toom3;
            auto a0 = slice(a, 0, t), a1 = slice(a, t, t),
                 a2 = slice(a, 2 * t, t);
            auto b0 = slice(b, 0, t), b1 = slice(b, t, t),
                 b2 = slice(b, 2 * t, t);
            auto product = [&](Signed x, Signed y) {
                return Signed{multiply(x.digits, y.digits, base, cutoff, toom,
                                       cache, adaptive),
                              x.negative != y.negative};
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
            if (c1.negative || c2.negative || c3.negative)
                throw std::logic_error("negative Toom coefficient");
            Digits out;
            add_shift(out, p0.digits, 0, base);
            add_shift(out, c1.digits, t, base);
            add_shift(out, c2.digits, 2 * t, base);
            add_shift(out, c3.digits, 3 * t, base);
            add_shift(out, p4.digits, 4 * t, base);
            trim(out);
            store(cache, a, b, out);
            return out;
        }
        if (cache)
            ++cache->karatsuba;
        auto a0 = slice(a, 0, m), a1 = slice(a, m, a.size());
        auto b0 = slice(b, 0, m), b1 = slice(b, m, b.size());
        auto low = multiply(a0, b0, base, cutoff, toom, cache, adaptive),
             high = multiply(a1, b1, base, cutoff, toom, cache, adaptive);
        auto middle = multiply(add(a0, a1, base), add(b0, b1, base), base,
                               cutoff, toom, cache, adaptive);
        subtract(middle, low, base);
        subtract(middle, high, base);
        Digits out;
        add_shift(out, low, 0, base);
        add_shift(out, middle, m, base);
        add_shift(out, high, 2 * m, base);
        trim(out);
        store(cache, a, b, out);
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
    typename Kernel<Limb, Wide>::Cache cache;
    CacheHolder(unsigned long long b, unsigned n, std::size_t cap) {
        base = b;
        bits = n;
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
PyObject *create_cache(PyObject *, PyObject *args) {
    unsigned long long base;
    unsigned bits;
    Py_ssize_t capacity = 128;
    if (!PyArg_ParseTuple(args, "KI|n", &base, &bits, &capacity))
        return nullptr;
    if (base < 2 || capacity < 0 || capacity > 1024 ||
        (bits != 32 && bits != 64) || (bits == 32 && base > UINT32_MAX)) {
        PyErr_SetString(PyExc_ValueError, "invalid radix cache configuration");
        return nullptr;
    }
    try {
        CacheBase *cache = nullptr;
        if (bits == 32)
            cache = new CacheHolder<std::uint32_t, std::uint64_t>(
                base, bits, static_cast<std::size_t>(capacity));
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
        else
            cache = new CacheHolder<std::uint64_t, unsigned __int128>(
                base, bits, static_cast<std::size_t>(capacity));
#else
        else {
            PyErr_SetString(PyExc_ValueError,
                            "64-bit packed limbs require 128-bit integers");
            return nullptr;
        }
#endif
        auto *capsule =
            PyCapsule_New(cache, "karatsuba.radix.cache", destroy_cache);
        if (!capsule)
            delete cache;
        return capsule;
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    }
}

template <class Limb, class Wide>
PyObject *run(PyObject *x, PyObject *y, Wide base, unsigned cutoff,
              std::string_view algorithm, CacheBase *holder) {
    using K = Kernel<Limb, Wide>;
    static_assert(sizeof(Wide) >= 2 * sizeof(Limb));
    using Digits = typename K::Digits;
    auto read = [base](PyObject *object, Digits &out) {
        PyObject *seq =
            PySequence_Fast(object, "expected packed limb sequence");
        if (!seq)
            return false;
        try {
            for (Py_ssize_t i = 0; i < PySequence_Fast_GET_SIZE(seq); ++i) {
                auto v =
                    PyLong_AsUnsignedLongLong(PySequence_Fast_GET_ITEM(seq, i));
                if (PyErr_Occurred() || Wide(v) >= base) {
                    if (!PyErr_Occurred())
                        PyErr_SetString(PyExc_ValueError,
                                        "packed limb outside base");
                    Py_DECREF(seq);
                    return false;
                }
                out.push_back(static_cast<Limb>(v));
            }
        } catch (...) {
            Py_DECREF(seq);
            throw;
        }
        Py_DECREF(seq);
        K::trim(out);
        return true;
    };
    Digits a, b;
    if (!read(x, a) || !read(y, b))
        return nullptr;
    typename K::Cache local{{}, 128};
    auto *cache = holder
                      ? &static_cast<CacheHolder<Limb, Wide> *>(holder)->cache
                      : &local;
    if (algorithm == "adaptive")
        ++cache->calls;
    auto result = algorithm == "schoolbook"
                      ? K::schoolbook(a, b, base)
                      : K::multiply(a, b, base, cutoff, algorithm == "toom3",
                                    algorithm == "adaptive" ? cache : nullptr,
                                    algorithm == "adaptive");
    auto *tuple = PyTuple_New(static_cast<Py_ssize_t>(result.size()));
    if (!tuple)
        return nullptr;
    for (std::size_t i = 0; i < result.size(); ++i) {
        auto *item = PyLong_FromUnsignedLongLong(result[i]);
        if (!item) {
            Py_DECREF(tuple);
            return nullptr;
        }
        PyTuple_SET_ITEM(tuple, static_cast<Py_ssize_t>(i), item);
    }
    return tuple;
}
PyObject *cache_stats(PyObject *, PyObject *capsule) {
    auto *cache = static_cast<CacheBase *>(
        PyCapsule_GetPointer(capsule, "karatsuba.radix.cache"));
    return cache ? cache->stats() : nullptr;
}
PyObject *py_multiply(PyObject *, PyObject *args) {
    PyObject *x, *y;
    unsigned long long base;
    unsigned cutoff;
    const char *mode;
    unsigned bits = 32;
    PyObject *capsule = Py_None;
    if (!PyArg_ParseTuple(args, "OOKIs|IO", &x, &y, &base, &cutoff, &mode,
                          &bits, &capsule))
        return nullptr;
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
        if (!holder)
            return nullptr;
        if (holder->base != base || holder->bits != bits) {
            PyErr_SetString(PyExc_ValueError, "radix cache context mismatch");
            return nullptr;
        }
    }
    try {
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
        if (bits == 64)
            return run<std::uint64_t, unsigned __int128>(x, y, base, cutoff,
                                                         algorithm, holder);
#else
        if (bits == 64) {
            PyErr_SetString(PyExc_ValueError,
                            "64-bit packed limbs require 128-bit integers");
            return nullptr;
        }
#endif
        return run<std::uint32_t, std::uint64_t>(x, y, base, cutoff, algorithm,
                                                 holder);
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    } catch (const std::exception &e) {
        if (!PyErr_Occurred())
            PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    } catch (...) {
        PyErr_SetString(PyExc_RuntimeError, "unknown native arithmetic error");
        return nullptr;
    }
}
PyMethodDef methods[] = {
    {"multiply", py_multiply, METH_VARARGS, "Multiply packed radix limbs."},
    {"stats", cache_stats, METH_O, "Return radix cache and planner counters."},
    {"create_cache", create_cache, METH_VARARGS,
     "Create an opaque bounded radix cache."},
    {nullptr, nullptr, 0, nullptr}};
PyModuleDef module = {PyModuleDef_HEAD_INIT, "_radix", nullptr, -1, methods};
} // namespace
PyMODINIT_FUNC PyInit__radix() { return PyModule_Create(&module); }
