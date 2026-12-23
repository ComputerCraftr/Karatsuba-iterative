// Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
// Prepared balanced product trees. Build with C++20, GMP and FLINT.
#include "native/bridge.hpp"
#include <boost/multiprecision/cpp_int.hpp>
#include <chrono>
#include <cstdint>
#include <flint/fmpz.h>
#include <gmp.h>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using boost::multiprecision::cpp_int;
using Words = std::vector<std::uint64_t>;

struct Gmp {
    mpz_t value;
    Gmp() { mpz_init(value); }
    explicit Gmp(std::uint32_t n) : Gmp() { mpz_set_ui(value, n); }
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
    explicit Flint(std::uint32_t n) : Flint() { fmpz_set_ui(value, n); }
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
        for (std::size_t i = 0; i < nodes.size(); i += 2) {
            if (i + 1 == nodes.size())
                next.push_back(std::move(nodes[i]));
            else
                next.push_back(multiply(nodes[i], nodes[i + 1]));
        }
        nodes = std::move(next);
    }
    return std::move(nodes.front());
}

static cpp_int as_boost(const Words &words) {
    cpp_int result;
    import_bits(result, words.begin(), words.end(), 64, false);
    return result;
}

int main(int argc, char **argv) {
    const int rounds = argc > 1 ? std::stoi(argv[1]) : 7;
    const std::vector<std::size_t> sizes =
        argc > 2 ? std::vector<std::size_t>{std::stoull(argv[2])}
                 : std::vector<std::size_t>{16, 128, 512, 4096, 16384};
    if (rounds < 1 || sizes[0] == 0)
        return 2;
    std::cout << "count,trial,engine,ns\n";
    for (auto count : sizes) {
        std::vector<Words> native;
        std::vector<cpp_int> boost;
        std::vector<Gmp> gmp;
        std::vector<Flint> flint;
        for (std::size_t i = 0; i < count; ++i) {
            const auto n = static_cast<std::uint32_t>(
                0x80000001ULL |
                ((i * 2654435761ULL + 12345ULL) & 0xffffffffULL));
            native.push_back({n});
            boost.emplace_back(n);
            gmp.emplace_back(n);
            flint.emplace_back(n);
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
                    karatsuba_native::Engine<std::uint64_t> engine(0, 256, 1024,
                                                                   64);
                    result_native =
                        tree(native, [&](const Words &a, const Words &b) {
                            return engine.run(a, b, "adaptive");
                        });
                } else if (arm == 1) {
                    result_boost =
                        tree(boost,
                             [](const cpp_int &a, const cpp_int &b) -> cpp_int {
                                 return a * b;
                             });
                } else if (arm == 2) {
                    result_gmp = tree(gmp, [](const Gmp &a, const Gmp &b) {
                        Gmp out;
                        mpz_mul(out.value, a.value, b.value);
                        return out;
                    });
                } else {
                    result_flint =
                        tree(flint, [](const Flint &a, const Flint &b) {
                            Flint out;
                            fmpz_mul(out.value, a.value, b.value);
                            return out;
                        });
                }
                const auto end = std::chrono::steady_clock::now();
                const auto ns =
                    std::chrono::duration_cast<std::chrono::nanoseconds>(end -
                                                                         start)
                        .count();
                const char *names[] = {"native", "boost", "gmp", "flint"};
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
}
