// Finite substitution products. Only two successive symbol layers are live.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <vector>

namespace {
using Digit = std::uint32_t;
using Wide = std::uint64_t;
using Word = std::vector<Digit>;
struct Part {
  Word limbs;
  size_t length = 0;
};

Word read(PyObject *obj, Wide limit) {
  if (!PyTuple_Check(obj))
    throw std::invalid_argument("expected tuple");
  Word out;
  for (Py_ssize_t i = 0; i < PyTuple_GET_SIZE(obj); ++i) {
    auto x = PyLong_AsUnsignedLongLong(PyTuple_GET_ITEM(obj, i));
    if (PyErr_Occurred() || x >= limit)
      throw std::invalid_argument("invalid digit or symbol");
    out.push_back(static_cast<Digit>(x));
  }
  return out;
}

// dest += source * scalar * B^offset. Each step is at most
// (B-1)^2 + 2(B-1) = B^2-1, including both destination and carry.
void accumulate(Word &dest, const Word &source, size_t offset, Wide scalar,
                Wide B) {
  if (!scalar || source.empty())
    return;
  if (offset > dest.max_size() - source.size())
    throw std::length_error("word too long");
  dest.resize(std::max(dest.size(), offset + source.size()));
  Wide carry = 0;
  size_t i = 0;
  for (; i < source.size() || carry; ++i) {
    if (offset + i == dest.size())
      dest.push_back(0);
    Wide v =
        carry + dest[offset + i] + (i < source.size() ? scalar * source[i] : 0);
    dest[offset + i] = static_cast<Digit>(v % B);
    carry = v / B;
  }
}

PyObject *run(PyObject *, PyObject *args) {
  PyObject *scalar, *seed, *rules, *coding;
  Py_ssize_t depth;
  unsigned long long base;
  if (!PyArg_ParseTuple(args, "KnOOOO", &base, &depth, &scalar, &seed, &rules,
                        &coding))
    return nullptr;
  try {
    if (base < 2 || base > UINT32_MAX || depth < 0 || !PyTuple_Check(rules))
      throw std::invalid_argument("invalid radix, depth or rules");
    Wide B = 1;
    Word powers;
    while (B <= UINT32_MAX / base) {
      powers.push_back(static_cast<Digit>(B));
      B *= base;
    }
    const auto digits = read(coding, base);
    if (digits.size() != static_cast<size_t>(PyTuple_GET_SIZE(rules)))
      throw std::invalid_argument("missing symbol coding");
    const auto input = read(seed, digits.size());
    const auto p = read(scalar, B);
    std::vector<Word> substitutions;
    std::vector<Part> layer(digits.size());
    for (size_t i = 0; i < digits.size(); ++i) {
      substitutions.push_back(read(PyTuple_GET_ITEM(rules, i), digits.size()));
      layer[i].length = 1;
      accumulate(layer[i].limbs, p, 0, digits[i], B);
    }
    auto join = [&](const Word &word) {
      Part result;
      // Traverse from the right so each suffix offset is known once.
      for (auto it = word.rbegin(); it != word.rend(); ++it) {
        const auto &child = layer[*it];
        if (child.length > std::numeric_limits<size_t>::max() - result.length)
          throw std::overflow_error("digit length overflow");
        accumulate(result.limbs, child.limbs, result.length / powers.size(),
                   powers[result.length % powers.size()], B);
        result.length += child.length;
      }
      return result;
    };
    for (Py_ssize_t k = 0; k < depth; ++k) {
      std::vector<Part> next;
      for (const auto &word : substitutions)
        next.push_back(join(word));
      layer.swap(next);
    }
    auto result = join(input);
    auto *limbs = PyTuple_New(static_cast<Py_ssize_t>(result.limbs.size()));
    if (!limbs)
      return nullptr;
    for (size_t i = 0; i < result.limbs.size(); ++i) {
      auto *v = PyLong_FromUnsignedLong(result.limbs[i]);
      if (!v) {
        Py_DECREF(limbs);
        return nullptr;
      }
      PyTuple_SET_ITEM(limbs, i, v);
    }
    return Py_BuildValue("NK", limbs,
                         static_cast<unsigned long long>(result.length));
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::overflow_error &e) {
    PyErr_SetString(PyExc_OverflowError, e.what());
  } catch (const std::exception &e) {
    if (!PyErr_Occurred())
      PyErr_SetString(PyExc_ValueError, e.what());
  }
  return nullptr;
}
PyMethodDef methods[] = {
    {"run", run, METH_VARARGS, "Evaluate a packed substitution product."},
    {nullptr, nullptr, 0, nullptr}};
PyModuleDef module = {PyModuleDef_HEAD_INIT, "_dag", nullptr, -1, methods};
} // namespace
PyMODINIT_FUNC PyInit__dag() { return PyModule_Create(&module); }
