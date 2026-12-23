#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <type_traits>
#include <vector>

namespace karatsuba_native {
template <class Limb> using Words = std::vector<Limb>;

#if defined(__SIZEOF_INT128__) && !defined(KARATSUBA_FORCE32)
#define KARATSUBA_HAVE64 1
template <class Limb>
using Wide =
    std::conditional_t<sizeof(Limb) == 4, std::uint64_t, unsigned __int128>;
#else
#define KARATSUBA_HAVE64 0
template <class Limb> using Wide = std::uint64_t;
#endif
template <class Limb> void trim(Words<Limb> &a) {
    while (!a.empty() && a.back() == 0) {
        a.pop_back();
    }
}
template <class Limb> void subtract(Words<Limb> &a, std::span<const Limb> b) {
    if (b.size() > a.size()) {
        throw std::logic_error("negative difference");
    }
    Limb borrow = 0;
    for (std::size_t i = 0; i < a.size(); ++i) {
        Limb v = i < b.size() ? b[i] : 0;
        Limb tmp = a[i] - v;
        Limb next = Limb(a[i] < v);
        Limb result = tmp - borrow;
        next |= Limb(tmp < borrow);
        a[i] = result;
        borrow = next;
    }
    if (borrow) {
        throw std::logic_error("negative difference");
    }
    trim(a);
}
template <class Limb>
void add_shifted(Words<Limb> &out, std::span<const Limb> value,
                 std::size_t shift) {
    constexpr auto bits = sizeof(Limb) * 8;
    if (value.empty()) {
        return;
    }
    if (out.size() < shift + value.size() + 1) {
        out.resize(shift + value.size() + 1);
    }
    Wide<Limb> carry = 0;
    std::size_t i = 0;
    for (; i < value.size(); ++i) {
        Wide<Limb> sum = Wide<Limb>(out[shift + i]) + value[i] + carry;
        out[shift + i] = Limb(sum);
        carry = sum >> bits;
    }
    while (carry) {
        if (shift + i == out.size()) {
            out.push_back(0);
        }
        Wide<Limb> sum = Wide<Limb>(out[shift + i]) + carry;
        out[shift + i++] = Limb(sum);
        carry = sum >> bits;
    }
}
template <class Limb>
Words<Limb> schoolbook(std::span<const Limb> a, std::span<const Limb> b) {
    static_assert(std::is_unsigned_v<Limb> &&
                  (sizeof(Limb) == 4 || sizeof(Limb) == 8));
    constexpr auto bits = sizeof(Limb) * 8;
    if (a.empty() || b.empty()) {
        return {};
    }
    static_assert(sizeof(Wide<Limb>) >= 2 * sizeof(Limb));
    // With B=2^bits each step is at most (B-1)^2 + 2(B-1) = B^2-1.
    // The carry thus remains <= B-1, and the row's final slot is untouched.
    Words<Limb> result(a.size() + b.size());
    for (std::size_t i = 0; i < a.size(); ++i) {
        Wide<Limb> carry = 0;
        for (std::size_t j = 0; j < b.size(); ++j) {
            Wide<Limb> value =
                (Wide<Limb>(a[i]) * b[j]) + result[i + j] + carry;
            result[i + j] = Limb(value);
            carry = value >> bits;
        }
        result[i + b.size()] = Limb(carry);
    }
    trim(result);
    return result;
}

template <class L> using View = std::span<const L>;
template <class L> constexpr unsigned W = 8 * sizeof(L);
template <class L> View<L> normalized(View<L> x) {
    while (!x.empty() && !x.back()) {
        x = x.first(x.size() - 1);
    }
    return x;
}
template <class L> unsigned width(View<L> x) {
    return x.empty()
               ? 0
               : unsigned(((x.size() - 1) * W<L>)+std::bit_width(x.back()));
}

// Scratch lifetime is one recursion path. Never grow storage under live spans.
template <class L> struct Arena {
    Words<L> data;
    size_t top = 0;
    explicit Arena(size_t n) : data(n) {}
    std::span<L> take(size_t n) {
        if (n > data.size() - top) {
            throw std::length_error("scratch exhausted");
        }
        auto s = std::span<L>(data).subspan(top, n);
        top += n;
        return s;
    }
    View<L> slice(View<L> x, unsigned offset, unsigned count) {
        size_t start = offset / W<L>;
        if (start >= x.size() || (count == 0u)) {
            return {};
        }
        x = x.subspan(start);
        unsigned skip = offset % W<L>;
        size_t n = std::min(x.size(), (size_t(count) + W<L> - 1) / W<L>);
        if ((skip == 0u) && (!(count % W<L>) || count >= width(x))) {
            return normalized<L>(x.first(n));
        }
        auto dest = take(n);
        for (size_t i = 0; i < n; i++) {
            dest[i] = x[i] >> skip;
            if (skip && i + 1 < x.size()) {
                dest[i] |= x[i + 1] << (W<L> - skip);
            }
        }
        if (count < n * W<L>) {
            dest.back() &= (L(1) << (count % W<L>)) - 1;
        }
        return normalized<L>(dest);
    }
    View<L> evaluate(const std::array<View<L>, 4> &parts, unsigned k,
                     unsigned point) {
        if (point == 0u) {
            return parts[0];
        }
        size_t n = 0;
        for (unsigned j = 0; j < k; j++) {
            n = std::max(n, parts[j].size());
        }
        auto dst = take(n + 1);
        Wide<L> carry = 0;
        for (size_t i = 0; i < n; i++) {
            Wide<L> z = 0;
            for (unsigned j = k; j-- > 0;) {
                z = (z * point) + (i < parts[j].size() ? parts[j][i] : 0);
            }
            z += carry;
            dst[i] = L(z);
            carry = z >> W<L>;
        }
        dst[n] = L(carry);
        return normalized<L>(dst);
    }
};

template <class L> Words<L> scale(View<L> x, unsigned factor) {
    Words<L> out(x.size() + 1);
    Wide<L> carry = 0;
    for (size_t i = 0; i < x.size(); i++) {
        Wide<L> z = (Wide<L>(x[i]) * factor) + carry;
        out[i] = L(z);
        carry = z >> W<L>;
    }
    out.back() = L(carry);
    trim(out);
    return out;
}
template <class L> void exact_divide(Words<L> &value, unsigned d) {
    Wide<L> rem = 0;
    for (size_t i = value.size(); i-- > 0;) {
        auto z = (rem << W<L>) | value[i];
        value[i] = L(z / d);
        rem = z % d;
    }
    if (rem) {
        throw std::logic_error("inexact Toom division");
    }
    trim(value);
}
template <class L>
void accumulate(Words<L> &dst, View<L> value, unsigned shift) {
    if (value.empty()) {
        return;
    }
    const unsigned r = shift % W<L>;
    if (!r) {
        add_shifted<L>(dst, value, shift / W<L>);
        return;
    }
    Words<L> shifted(value.size() + 1);
    L carry = 0;
    for (size_t i = 0; i < value.size(); i++) {
        shifted[i] = (value[i] << r) | carry;
        carry = value[i] >> (W<L> - r);
    }
    shifted.back() = carry;
    add_shifted<L>(dst, shifted, shift / W<L>);
}

template <class L, class Policy>
Words<L> walk(View<L> a, View<L> b, unsigned cutoff, Policy &policy,
              Arena<L> &arena, unsigned depth) {
    if (a.empty() || b.empty()) {
        return {};
    }
    auto hit = policy.lookup(a, b, depth);
    if (!hit.empty()) {
        return {hit.begin(), hit.end()};
    }
    Words<L> result;
    if (std::min(width(a), width(b)) <= cutoff) {
        {
            result = schoolbook<L>(a, b);
        }
    } else {
        auto [k, shift] = policy.split(a, b, depth);
        const auto mark = arena.top;
        std::array<View<L>, 4> x{}, y{};
        for (unsigned i = 0; i < k; i++) {
            const unsigned length =
                i + 1 == k ? std::max(width(a), width(b)) : shift;
            x[i] = arena.slice(a, i * shift, length);
            y[i] = arena.slice(b, i * shift, length);
        }
        const auto child = [&](View<L> u, View<L> v) {
            return walk<L>(u, v, cutoff, policy, arena, depth + 1);
        };
        const auto point = [&](unsigned p) {
            const auto save = arena.top;
            auto u = arena.evaluate(x, k, p), v = arena.evaluate(y, k, p);
            auto z = child(u, v);
            arena.top = save;
            return z;
        };
        if (k == 2) {
            auto low = point(0), sum = point(1), high = child(x[1], y[1]);
            subtract<L>(sum, low);
            subtract<L>(sum, high);
            result = std::move(low);
            accumulate<L>(result, sum, shift);
            accumulate<L>(result, high, 2 * shift);
        } else {
            // Separate the leading coefficient at infinity. Positive integer
            // points make every forward difference nonnegative, including
            // Toom-4.
            const unsigned degree = (2 * k) - 2;
            std::array<Words<L>, 6> values;
            for (unsigned i = 0; i < degree; i++) {
                values[i] = point(i);
            }
            auto high = child(x[k - 1], y[k - 1]);
            for (unsigned i = 1; i < degree; i++) {
                unsigned power = 1;
                for (unsigned j = 0; j < degree; j++) {
                    power *= i;
                }
                subtract<L>(values[i], scale<L>(high, power));
            }
            // In-place Newton coefficients, Delta^j P(0) / j!.
            for (unsigned j = 1; j < degree; j++) {
                for (unsigned i = degree; i-- > j;) {
                    subtract<L>(values[i], values[i - 1]);
                    exact_divide(values[i], j);
                }
            }
            result = std::move(values[degree - 1]);
            for (unsigned j = degree - 1; j-- > 0;) {
                Words<L> next;
                accumulate<L>(next, result, shift);
                if (j) {
                    subtract<L>(next, scale<L>(result, j));
                }
                add_shifted<L>(next, values[j], 0);
                trim(next);
                result = std::move(next);
            }
            accumulate<L>(result, high, degree * shift);
        }
        trim(result);
        arena.top = mark;
    }
    policy.store(a, b, result, depth);
    return result;
}
} // namespace karatsuba_native
