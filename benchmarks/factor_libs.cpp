// Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
// Prepared balanced product trees. Build with C++20, GMP and FLINT.
#include "native/bridge.hpp"
#include "native/kernel.hpp"
#include <boost/multiprecision/cpp_int.hpp> // IWYU pragma: keep
#include <boost/multiprecision/cpp_int/import_export.hpp>
#include <boost/multiprecision/fwd.hpp>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <gmp.h>
// FLINT declares GMP conversions only if GMP has already been included.
#include <flint/flint.h>
#include <flint/fmpz.h>
#include <iostream>
#include <string>
#include <vector>

// Specify the inline capacity explicitly for these small-factor trees.
// The default two-limb union triggers ArrayBound diagnostics in Boost's
// multiply.hpp during static analysis. Keep this arm separately labelled.
using cpp_int =
    boost::multiprecision::number<boost::multiprecision::cpp_int_backend<256>>;
#if KARATSUBA_HAVE64
using Limb = std::uint64_t;
#else
using Limb = std::uint32_t;
#endif
using Words = std::vector<Limb>;

struct Gmp {
    mpz_t value;
    Gmp() { mpz_init(value); }
    explicit Gmp(std::uint32_t factor) : Gmp() { mpz_set_ui(value, factor); }
    Gmp(const Gmp &other) : Gmp() { mpz_set(value, other.value); }
    Gmp &operator=(const Gmp &other) {
        mpz_set(value, other.value);
        return *this;
    }
    Gmp(Gmp &&other) noexcept : Gmp() { mpz_swap(value, other.value); }
    Gmp &operator=(Gmp &&other) noexcept {
        mpz_swap(value, other.value);
        return *this;
    }
    ~Gmp() { mpz_clear(value); }
};

struct Flint {
    fmpz_t value;
    Flint() { fmpz_init(value); }
    explicit Flint(std::uint32_t factor) : Flint() {
        fmpz_set_ui(value, factor);
    }
    Flint(const Flint &other) : Flint() { fmpz_set(value, other.value); }
    Flint &operator=(const Flint &other) {
        fmpz_set(value, other.value);
        return *this;
    }
    Flint(Flint &&other) noexcept : Flint() { fmpz_swap(value, other.value); }
    Flint &operator=(Flint &&other) noexcept {
        fmpz_swap(value, other.value);
        return *this;
    }
    ~Flint() { fmpz_clear(value); }
};

template <class T, class Mul>
static T tree(std::vector<T> nodes, Mul multiply) {
    while (nodes.size() > 1) {
        std::vector<T> next;
        next.reserve((nodes.size() + 1) / 2);
        for (std::size_t index_i = 0; index_i < nodes.size(); index_i += 2) {
            if (index_i + 1 == nodes.size()) {
                next.push_back(std::move(nodes[index_i]));
            } else {
                next.push_back(multiply(nodes[index_i], nodes[index_i + 1]));
            }
        }
        nodes = std::move(next);
    }
    return std::move(nodes.front());
}

static cpp_int as_boost(const Words &words) {
    cpp_int result;
    import_bits(result, words.begin(), words.end(), sizeof(Limb) * 8, false);
    return result;
}

int main(int argc, char **argv) try {
    const int rounds = argc > 1 ? std::stoi(argv[1]) : 7;
    const std::vector<std::size_t> sizes =
        argc > 2 ? std::vector<std::size_t>{std::stoull(argv[2])}
                 : std::vector<std::size_t>{16, 128, 512, 4096, 16384};
    if (rounds < 1 || sizes[0] == 0) {
        return 2;
    }
    std::cout << "count,trial,engine,ns\n";
    for (auto count : sizes) {
        std::vector<Words> native;
        std::vector<cpp_int> boost;
        std::vector<Gmp> gmp;
        std::vector<Flint> flint;
        for (std::size_t index_i = 0; index_i < count; ++index_i) {
            const auto factor = static_cast<std::uint32_t>(
                0x80000001ULL |
                (((index_i * 2654435761ULL) + 12345ULL) & 0xffffffffULL));
            native.push_back({factor});
            boost.emplace_back(factor);
            gmp.emplace_back(factor);
            flint.emplace_back(factor);
        }
        for (int trial = 0; trial < rounds; ++trial) {
            cpp_int result_boost;
            Gmp result_gmp;
            Flint result_flint;
            Words result_native;
            for (int offset = 0; offset < 4; ++offset) {
                int arm = (trial + offset) % 4;
                const auto start = std::chrono::steady_clock::now();
                if (arm == 0) {
                    karatsuba_native::Engine<Limb> engine(0, 256, 1024, 64);
                    result_native = tree(
                        native, [&](const Words &left, const Words &right) {
                            return engine.run(left, right, "adaptive");
                        });
                } else if (arm == 1) {
                    result_boost = tree(boost,
                                        [](const cpp_int &left,
                                           const cpp_int &right) -> cpp_int {
                                            return left * right;
                                        });
                } else if (arm == 2) {
                    result_gmp =
                        tree(gmp, [](const Gmp &left, const Gmp &right) {
                            Gmp out;
                            mpz_mul(out.value, left.value, right.value);
                            return out;
                        });
                } else {
                    result_flint =
                        tree(flint, [](const Flint &left, const Flint &right) {
                            Flint out;
                            fmpz_mul(out.value, left.value, right.value);
                            return out;
                        });
                }
                const auto end = std::chrono::steady_clock::now();
                const auto ns =
                    std::chrono::duration_cast<std::chrono::nanoseconds>(end -
                                                                         start)
                        .count();
                const char *names[] = {
                    "native",
                    "boost-inline256",
                    "gmp",
                    "flint",
                };
                std::cout << count << ',' << trial << ',' << names[arm] << ','
                          << ns << '\n';
            }
            Gmp converted;
            fmpz_get_mpz(converted.value, result_flint.value);
            char *text = mpz_get_str(nullptr, 10, result_gmp.value);
            const bool mismatch =
                result_boost != as_boost(result_native) ||
                result_boost.str() != text ||
                mpz_cmp(result_gmp.value, converted.value) != 0;
            void (*freefunc)(void *, size_t);
            mp_get_memory_functions(nullptr, nullptr, &freefunc);
            freefunc(text, std::char_traits<char>::length(text) + 1);
            if (mismatch) {
                std::cerr << "product mismatch at " << count << '\n';
                return 1;
            }
        }
    }
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 2;
}
