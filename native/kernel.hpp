#ifndef KARATSUBA_NATIVE_KERNEL_HPP
#define KARATSUBA_NATIVE_KERNEL_HPP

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
__extension__ using uint128_type = unsigned __int128;
template <class Limb>
using Wide = std::conditional_t<sizeof(Limb) == 4, std::uint64_t, uint128_type>;
#else
#define KARATSUBA_HAVE64 0
template <class Limb> using Wide = std::uint64_t;
#endif
template <class Limb> void trim(Words<Limb> &local_a) {
    while (!local_a.empty() && local_a.back() == 0) {
        local_a.pop_back();
    }
}
template <class Limb>
void subtract(Words<Limb> &local_a, std::span<const Limb> local_b) {
    if (local_b.size() > local_a.size()) {
        throw std::logic_error("negative difference");
    }
    Limb borrow = 0;
    for (std::size_t local_i = 0; local_i < local_a.size(); ++local_i) {
        Limb local_v = local_i < local_b.size() ? local_b[local_i] : 0;
        Limb tmp = local_a[local_i] - local_v;
        Limb next = Limb(local_a[local_i] < local_v);
        Limb result = tmp - borrow;
        next |= Limb(tmp < borrow);
        local_a[local_i] = result;
        borrow = next;
    }
    if (borrow) {
        throw std::logic_error("negative difference");
    }
    trim(local_a);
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
    std::size_t local_i = 0;
    for (; local_i < value.size(); ++local_i) {
        Wide<Limb> sum =
            Wide<Limb>(out[shift + local_i]) + value[local_i] + carry;
        out[shift + local_i] = Limb(sum);
        carry = sum >> bits;
    }
    while (carry) {
        if (shift + local_i == out.size()) {
            out.push_back(0);
        }
        Wide<Limb> sum = Wide<Limb>(out[shift + local_i]) + carry;
        out[shift + local_i++] = Limb(sum);
        carry = sum >> bits;
    }
}
template <class Limb>
Words<Limb> schoolbook(std::span<const Limb> local_a,
                       std::span<const Limb> local_b) {
    static_assert(std::is_unsigned_v<Limb> &&
                  (sizeof(Limb) == 4 || sizeof(Limb) == 8));
    constexpr auto bits = sizeof(Limb) * 8;
    if (local_a.empty() || local_b.empty()) {
        return {};
    }
    static_assert(sizeof(Wide<Limb>) >= 2 * sizeof(Limb));
    // With B=2^bits each step is at most (B-1)^2 + 2(B-1) = B^2-1.
    // The carry thus remains <= B-1, and the row's final slot is untouched.
    Words<Limb> result(local_a.size() + local_b.size());
    for (std::size_t local_i = 0; local_i < local_a.size(); ++local_i) {
        Wide<Limb> carry = 0;
        for (std::size_t local_j = 0; local_j < local_b.size(); ++local_j) {
            Wide<Limb> value =
                (Wide<Limb>(local_a[local_i]) * local_b[local_j]) +
                result[local_i + local_j] + carry;
            result[local_i + local_j] = Limb(value);
            carry = value >> bits;
        }
        result[local_i + local_b.size()] = Limb(carry);
    }
    trim(result);
    return result;
}

template <class L> using View = std::span<const L>;
template <class L> constexpr unsigned limb_width = 8 * sizeof(L);
template <class L> View<L> normalized(View<L> local_x) {
    while (!local_x.empty() && !local_x.back()) {
        local_x = local_x.first(local_x.size() - 1);
    }
    return local_x;
}
template <class L> unsigned width(View<L> local_x) {
    return local_x.empty()
               ? 0
               : unsigned(
                     ((local_x.size() - 1) * limb_width<L>)+static_cast<size_t>(
                         std::bit_width(local_x.back())));
}

// Scratch lifetime is one recursion path. Never grow storage under live spans.
template <class L> struct Arena {
    Words<L> data;
    size_t top = 0;
    explicit Arena(size_t local_n) : data(local_n) {}
    std::span<L> take(size_t local_n) {
        if (local_n > data.size() - top) {
            throw std::length_error("scratch exhausted");
        }
        auto local_s = std::span<L>(data).subspan(top, local_n);
        top += local_n;
        return local_s;
    }
    View<L> slice(View<L> local_x, unsigned offset, unsigned count) {
        size_t start = offset / limb_width<L>;
        if (start >= local_x.size() || (count == 0U)) {
            return {};
        }
        local_x = local_x.subspan(start);
        unsigned skip = offset % limb_width<L>;
        size_t local_n =
            std::min(local_x.size(),
                     (size_t(count) + limb_width<L> - 1) / limb_width<L>);
        if ((skip == 0U) &&
            (!(count % limb_width<L>) || count >= width(local_x))) {
            return normalized<L>(local_x.first(local_n));
        }
        auto dest = take(local_n);
        for (size_t local_i = 0; local_i < local_n; local_i++) {
            dest[local_i] = local_x[local_i] >> skip;
            if (skip && local_i + 1 < local_x.size()) {
                dest[local_i] |= local_x[local_i + 1] << (limb_width<L> - skip);
            }
        }
        if (count < local_n * limb_width<L>) {
            dest.back() &= (L(1) << (count % limb_width<L>)) - 1;
        }
        return normalized<L>(dest);
    }
    View<L> evaluate(const std::array<View<L>, 4> &parts, unsigned local_k,
                     unsigned point) {
        if (point == 0U) {
            return parts[0];
        }
        size_t local_n = 0;
        for (unsigned local_j = 0; local_j < local_k; local_j++) {
            local_n = std::max(local_n, parts[local_j].size());
        }
        auto dst = take(local_n + 1);
        Wide<L> carry = 0;
        for (size_t local_i = 0; local_i < local_n; local_i++) {
            Wide<L> local_z = 0;
            for (unsigned local_j = local_k; local_j-- > 0;) {
                local_z = (local_z * point) + (local_i < parts[local_j].size()
                                                   ? parts[local_j][local_i]
                                                   : 0);
            }
            local_z += carry;
            dst[local_i] = L(local_z);
            carry = local_z >> limb_width<L>;
        }
        dst[local_n] = L(carry);
        return normalized<L>(dst);
    }
};

template <class L> Words<L> scale(View<L> local_x, unsigned factor) {
    Words<L> out(local_x.size() + 1);
    Wide<L> carry = 0;
    for (size_t local_i = 0; local_i < local_x.size(); local_i++) {
        Wide<L> local_z = (Wide<L>(local_x[local_i]) * factor) + carry;
        out[local_i] = L(local_z);
        carry = local_z >> limb_width<L>;
    }
    out.back() = L(carry);
    trim(out);
    return out;
}
template <class L> void exact_divide(Words<L> &value, unsigned local_d) {
    Wide<L> rem = 0;
    for (size_t local_i = value.size(); local_i-- > 0;) {
        auto local_z = (rem << limb_width<L>) | value[local_i];
        value[local_i] = L(local_z / local_d);
        rem = local_z % local_d;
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
    const unsigned local_r = shift % limb_width<L>;
    if (!local_r) {
        add_shifted<L>(dst, value, shift / limb_width<L>);
        return;
    }
    Words<L> shifted(value.size() + 1);
    L carry = 0;
    for (size_t local_i = 0; local_i < value.size(); local_i++) {
        shifted[local_i] = (value[local_i] << local_r) | carry;
        carry = value[local_i] >> (limb_width<L> - local_r);
    }
    shifted.back() = carry;
    add_shifted<L>(dst, shifted, shift / limb_width<L>);
}

template <class L, class Policy>
// Recursive multiplication is intrinsic to the splitting algorithm.
// NOLINTNEXTLINE(misc-no-recursion)
Words<L> walk(View<L> local_a, View<L> local_b, unsigned cutoff, Policy &policy,
              Arena<L> &arena, unsigned depth) {
    if (local_a.empty() || local_b.empty()) {
        return {};
    }
    if (depth != 0U) {
        auto hit = policy.lookup(local_a, local_b, depth);
        if (!hit.empty()) {
            return {hit.begin(), hit.end()};
        }
    }
    Words<L> result;
    if (std::min(width(local_a), width(local_b)) <= cutoff) {
        {
            result = schoolbook<L>(local_a, local_b);
        }
    } else {
        auto [local_k, shift] = policy.split(local_a, local_b, depth);
        const auto mark = arena.top;
        std::array<View<L>, 4> local_x{}, local_y{};
        for (unsigned local_i = 0; local_i < local_k; local_i++) {
            const unsigned length =
                local_i + 1 == local_k
                    ? std::max(width(local_a), width(local_b))
                    : shift;
            local_x[local_i] = arena.slice(local_a, local_i * shift, length);
            local_y[local_i] = arena.slice(local_b, local_i * shift, length);
        }
        // NOLINTNEXTLINE(misc-no-recursion): child calls the recursive kernel.
        const auto child = [&](View<L> local_u, View<L> local_v) {
            return walk<L>(local_u, local_v, cutoff, policy, arena, depth + 1);
        };
        // NOLINTNEXTLINE(misc-no-recursion): point evaluation invokes a child.
        const auto point = [&](unsigned local_p) {
            const auto save = arena.top;
            auto local_u = arena.evaluate(local_x, local_k, local_p),
                 local_v = arena.evaluate(local_y, local_k, local_p);
            auto local_z = child(local_u, local_v);
            arena.top = save;
            return local_z;
        };
        if (local_k == 2) {
            auto low = point(0), sum = point(1),
                 high = child(local_x[1], local_y[1]);
            subtract<L>(sum, low);
            subtract<L>(sum, high);
            result = std::move(low);
            accumulate<L>(result, sum, shift);
            accumulate<L>(result, high, 2 * shift);
        } else {
            // Separate the leading coefficient at infinity. Positive integer
            // points make every forward difference nonnegative, including
            // Toom-4.
            const unsigned degree = (2 * local_k) - 2;
            std::array<Words<L>, 6> values;
            for (unsigned local_i = 0; local_i < degree; local_i++) {
                values[local_i] = point(local_i);
            }
            auto high = child(local_x[local_k - 1], local_y[local_k - 1]);
            for (unsigned local_i = 1; local_i < degree; local_i++) {
                unsigned power = 1;
                for (unsigned local_j = 0; local_j < degree; local_j++) {
                    power *= local_i;
                }
                subtract<L>(values[local_i], scale<L>(high, power));
            }
            // In-place Newton coefficients, Delta^j P(0) / j!.
            for (unsigned local_j = 1; local_j < degree; local_j++) {
                for (unsigned local_i = degree; local_i-- > local_j;) {
                    subtract<L>(values[local_i], values[local_i - 1]);
                    exact_divide(values[local_i], local_j);
                }
            }
            result = std::move(values[degree - 1]);
            for (unsigned local_j = degree - 1; local_j-- > 0;) {
                Words<L> next;
                accumulate<L>(next, result, shift);
                if (local_j) {
                    subtract<L>(next, scale<L>(result, local_j));
                }
                add_shifted<L>(next, values[local_j], 0);
                trim(next);
                result = std::move(next);
            }
            accumulate<L>(result, high, degree * shift);
        }
        trim(result);
        arena.top = mark;
    }
    policy.store(local_a, local_b, result, depth);
    return result;
}
} // namespace karatsuba_native

#endif // KARATSUBA_NATIVE_KERNEL_HPP
