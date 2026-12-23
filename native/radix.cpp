#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
template <class Limb, class Wide> struct Kernel {
  using Digits = std::vector<Limb>;
  static void trim(Digits &a) {
    while (!a.empty() && a.back() == 0)
      a.pop_back();
  }
  static Digits add(const Digits &a, const Digits &b, Wide base) {
    Digits out(std::max(a.size(), b.size()));
    Wide carry = 0;
    for (std::size_t i = 0; i < out.size(); ++i) {
      Wide sum = carry + (i < a.size() ? a[i] : 0) + (i < b.size() ? b[i] : 0);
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
  static Digits multiply(const Digits &a, const Digits &b, Wide base,
                         std::size_t cutoff, bool toom) {
    if (std::min(a.size(), b.size()) <= std::max<std::size_t>(cutoff, 2))
      return schoolbook(a, b, base);
    auto t = (std::max(a.size(), b.size()) + 2) / 3;
    if (toom && 2 * t < std::min(a.size(), b.size())) {
      auto a0 = slice(a, 0, t), a1 = slice(a, t, t), a2 = slice(a, 2 * t, t);
      auto b0 = slice(b, 0, t), b1 = slice(b, t, t), b2 = slice(b, 2 * t, t);
      auto product = [&](Signed x, Signed y) {
        return Signed{multiply(x.digits, y.digits, base, cutoff, toom),
                      x.negative != y.negative};
      };
      auto eval = [&](const Digits &x0, const Digits &x1, const Digits &x2,
                      int point) {
        Signed value{x0, false};
        value =
            signed_add(value,
                       point < 0 ? neg(Signed{x1, false})
                                 : scale(Signed{x1, false},
                                         static_cast<unsigned>(point), base),
                       base);
        return signed_add(value,
                          scale(Signed{x2, false},
                                static_cast<unsigned>(point * point), base),
                          base);
      };
      auto p0 = product({a0, false}, {b0, false});
      auto p1 = product(eval(a0, a1, a2, 1), eval(b0, b1, b2, 1));
      auto pn = product(eval(a0, a1, a2, -1), eval(b0, b1, b2, -1));
      auto p2 = product(eval(a0, a1, a2, 2), eval(b0, b1, b2, 2));
      auto p4 = product({a2, false}, {b2, false});
      auto c2 = signed_add(
          signed_add(divide(signed_add(p1, pn, base), 2, base), neg(p0), base),
          neg(p4), base);
      auto t1 = divide(signed_add(p1, neg(pn), base), 2, base);
      auto c3 = divide(
          signed_add(
              signed_add(divide(signed_add(signed_add(p2, neg(p0), base),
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
      return out;
    }
    auto m = std::min(a.size(), b.size()) / 2;
    auto a0 = slice(a, 0, m), a1 = slice(a, m, a.size());
    auto b0 = slice(b, 0, m), b1 = slice(b, m, b.size());
    auto low = multiply(a0, b0, base, cutoff, toom),
         high = multiply(a1, b1, base, cutoff, toom);
    auto middle =
        multiply(add(a0, a1, base), add(b0, b1, base), base, cutoff, toom);
    subtract(middle, low, base);
    subtract(middle, high, base);
    Digits out;
    add_shift(out, low, 0, base);
    add_shift(out, middle, m, base);
    add_shift(out, high, 2 * m, base);
    trim(out);
    return out;
  }
};

template <class Limb, class Wide>
PyObject *run(PyObject *x, PyObject *y, Wide base, unsigned cutoff,
              std::string_view algorithm) {
  using K = Kernel<Limb, Wide>;
  using Digits = typename K::Digits;
  auto read = [base](PyObject *object, Digits &out) {
    PyObject *seq = PySequence_Fast(object, "expected packed limb sequence");
    if (!seq)
      return false;
    try {
      for (Py_ssize_t i = 0; i < PySequence_Fast_GET_SIZE(seq); ++i) {
        auto v = PyLong_AsUnsignedLongLong(PySequence_Fast_GET_ITEM(seq, i));
        if (PyErr_Occurred() || Wide(v) >= base) {
          if (!PyErr_Occurred())
            PyErr_SetString(PyExc_ValueError, "packed limb outside base");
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
  auto result = algorithm == "schoolbook"
                    ? K::schoolbook(a, b, base)
                    : K::multiply(a, b, base, cutoff, algorithm == "toom3");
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
PyObject *py_multiply(PyObject *, PyObject *args) {
  PyObject *x, *y;
  unsigned long long base;
  unsigned cutoff;
  const char *mode;
  unsigned bits = 32;
  if (!PyArg_ParseTuple(args, "OOKIs|I", &x, &y, &base, &cutoff, &mode, &bits))
    return nullptr;
  if (base < 2 || (bits != 32 && bits != 64) ||
      (bits == 32 && base > UINT32_MAX) || cutoff == 0) {
    PyErr_SetString(PyExc_ValueError, "invalid packed base or cutoff");
    return nullptr;
  }
  std::string_view algorithm(mode);
  if (algorithm != "karatsuba" && algorithm != "schoolbook" &&
      algorithm != "toom3") {
    PyErr_SetString(PyExc_ValueError, "unsupported packed algorithm");
    return nullptr;
  }
  try {
#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
    if (bits == 64)
      return run<std::uint64_t, unsigned __int128>(x, y, base, cutoff,
                                                   algorithm);
#else
    if (bits == 64) {
      PyErr_SetString(PyExc_ValueError,
                      "64-bit packed limbs require 128-bit integers");
      return nullptr;
    }
#endif
    return run<std::uint32_t, std::uint64_t>(x, y, base, cutoff, algorithm);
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
    {nullptr, nullptr, 0, nullptr}};
PyModuleDef module = {PyModuleDef_HEAD_INIT, "_radix", nullptr, -1, methods};
} // namespace
PyMODINIT_FUNC PyInit__radix() { return PyModule_Create(&module); }
