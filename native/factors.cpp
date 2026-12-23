#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <queue>
#include <string_view>
#include <vector>

// A single call keeps references in a size-weighted heap and asks CPython to
// multiply them, preserving the interpreter's optimized bigint implementation.
struct Entry { PyObject* value; size_t bits; size_t order; };
struct Larger { bool operator()(const Entry& a, const Entry& b) const { return a.bits != b.bits ? a.bits > b.bits : a.order > b.order; } };
static size_t bits(PyObject* value) {
    PyObject* n = PyObject_CallMethod(value, "bit_length", nullptr);
    if (!n) return 0;
    size_t result = PyLong_AsSize_t(n); Py_DECREF(n); return result;
}
static PyObject* product(PyObject*, PyObject* args) {
    PyObject* iterable; const char* mode = "weighted";
    if (!PyArg_ParseTuple(args, "O|s", &iterable, &mode)) return nullptr;
    const bool balanced = std::string_view(mode) == "balanced";
    if (!balanced && std::string_view(mode) != "weighted") { PyErr_SetString(PyExc_ValueError, "unknown product strategy"); return nullptr; }
    PyObject* seq = PySequence_Fast(iterable, "factors must be iterable");
    if (!seq) return nullptr;
    std::priority_queue<Entry, std::vector<Entry>, Larger> heap;
    size_t order = 0;
    auto cleanup = [&]() { while (!heap.empty()) { Py_DECREF(heap.top().value); heap.pop(); } Py_DECREF(seq); };
    auto count = PySequence_Fast_GET_SIZE(seq);
    for (Py_ssize_t i = 0; i < count; ++i) {
        PyObject* x = PySequence_Fast_GET_ITEM(seq, i);
        if (!PyLong_Check(x)) { PyErr_SetString(PyExc_TypeError, "factors must be integers"); cleanup(); return nullptr; }
        size_t width = bits(x);
        if (PyErr_Occurred()) { cleanup(); return nullptr; }
        Py_INCREF(x); heap.push({x, balanced ? 0 : width, order++});
    }
    Py_DECREF(seq);
    if (heap.empty()) return PyLong_FromLong(1);
    while (heap.size() > 1) {
        Entry a = heap.top(); heap.pop(); Entry b = heap.top(); heap.pop();
        PyObject* value = PyNumber_Multiply(a.value, b.value);
        Py_DECREF(a.value); Py_DECREF(b.value);
        if (!value) { while (!heap.empty()) { Py_DECREF(heap.top().value); heap.pop(); } return nullptr; }
        size_t width = bits(value);
        if (PyErr_Occurred()) { Py_DECREF(value); while (!heap.empty()) { Py_DECREF(heap.top().value); heap.pop(); } return nullptr; }
        heap.push({value, balanced ? std::max(a.bits,b.bits)+1 : width, order++});
    }
    return heap.top().value;
}
static PyMethodDef methods[] = {{"product", product, METH_VARARGS, nullptr}, {nullptr, nullptr, 0, nullptr}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "_factors", nullptr, -1, methods};
PyMODINIT_FUNC PyInit__factors() { return PyModule_Create(&module); }
