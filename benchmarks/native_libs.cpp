// Arithmetic-only comparison of prepared native operands with installed
// libraries. Build with C++20, pthreads and optional KARATSUBA_BENCH_GMP and
// -lgmp.
#include "native/bridge.hpp"
#include "native/kernel.hpp"
#include <boost/multiprecision/cpp_int.hpp> // IWYU pragma: keep
#include <boost/multiprecision/cpp_int/import_export.hpp>
#if __has_include(<boost/multiprecision/fwd.hpp>)
#include <boost/multiprecision/fwd.hpp>
#endif
#ifdef KARATSUBA_BENCH_GMP
#include <gmp.h>
#endif
#ifdef KARATSUBA_BENCH_FLINT
#include <flint/flint.h>
#include <flint/fmpz.h>
#ifndef KARATSUBA_BENCH_GMP
#error FLINT benchmark requires GMP
#endif
#endif
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <random>
#include <string>
#include <thread>
#include <vector>

#if KARATSUBA_HAVE64
using Limb = std::uint64_t;
#else
using Limb = std::uint32_t;
#endif
constexpr unsigned limb_bits = sizeof(Limb) * 8U;
using Words = std::vector<Limb>;
using Engine = karatsuba_native::Engine<Limb>;
using boost::multiprecision::cpp_int;

static Words random_words(std::mt19937_64 &rng, std::size_t count) {
    Words result(count);
    for (auto &word : result) {
        word = static_cast<Limb>(rng());
    }
    result.back() |= Limb(1) << (limb_bits - 1U);
    return result;
}

static cpp_int boost_integer(const Words &words) {
    cpp_int result;
    import_bits(result, words.begin(), words.end(), limb_bits, false);
    return result;
}

struct Case {
    std::string name;
    Words lhs, rhs;
};
static std::vector<Case> cases(std::size_t count, std::uint64_t seed) {
    std::mt19937_64 rng(seed);
    Words left = random_words(rng, count), right = random_words(rng, count);
    Words sparse_a(count), sparse_b(count);
    sparse_a[0] = 1;
    sparse_a.back() = Limb(1) << (limb_bits - 1U);
    sparse_b[0] = 7;
    sparse_b.back() = Limb(1) << (limb_bits - 2U);
    Words repeat_a(count), repeat_b(count);
    for (std::size_t index = 0; index < count; ++index) {
        repeat_a[index] = left[index % 4];
        repeat_b[index] = right[index % 4];
    }
    Words prefix = left, suffix = left, interior = left;
    for (std::size_t index = 0; index < count / 4; ++index) {
        prefix[index] = static_cast<Limb>(rng());
        suffix[count - 1 - index] = static_cast<Limb>(rng());
        interior[(count / 2) + index] = static_cast<Limb>(rng());
    }
    auto independent = random_words(rng, count);
    auto independent2 = random_words(rng, count);
    auto independent3 = random_words(rng, count);
    return {
        {"fixed-batch-1", left, independent},
        {"fixed-batch-2", left, independent2},
        {"fixed-batch-3", left, independent3},
        {"dense", left, right},
        {"sparse", sparse_a, sparse_b},
        {"repeating", repeat_a, repeat_b},
        {"shared-prefix", left, prefix},
        {"shared-suffix", left, suffix},
        {"shared-interior", left, interior},
    };
}

template <class Function> static std::int64_t measure(Function fn) {
    const auto start = std::chrono::steady_clock::now();
    fn();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now() - start)
        .count();
}

int main(int argc, char **argv) try {
    const std::size_t bits = argc > 1 ? std::stoull(argv[1]) : 4096;
    const int rounds = argc > 2 ? std::stoi(argv[2]) : 7;
    if (bits < 256 || bits % 64 != 0 || rounds < 1) {
        return 2;
    }
    auto dataset = cases(bits / limb_bits, 0x31415926);
    Engine batch(256, 256, 1024, 64);
    Words batch_seed = dataset.front().rhs;
    batch_seed.back() ^= Limb(1) << (limb_bits - 2U);
    (void)batch.run(dataset.front().lhs, batch_seed, "adaptive");
    batch.admission = "ReadOnly";
    std::cout << "case,engine,bits,round,ns,checksum\n";
    for (const auto &item : dataset) {
        // Conversion is excluded from every timed interval.
        auto bx = boost_integer(item.lhs), by = boost_integer(item.rhs);
        Engine cold(0, 256, 1024, 64), warm(256, 256, 1024, 64);
        // Prime with related operands, then freeze the worker cache.
        Words seed_x = item.lhs;
        seed_x.back() ^= Limb(1) << (limb_bits - 2U);
        auto seed = warm.run(seed_x, item.rhs, "adaptive");
        (void)seed;
        warm.admission = "ReadOnly";
        auto worker = item.name.starts_with("fixed-batch")
                          ? batch.frozen_worker()
                          : warm.frozen_worker();
        auto worker2 = item.name.starts_with("fixed-batch")
                           ? batch.frozen_worker()
                           : warm.frozen_worker();
        Words thread_result1, thread_result2;
        std::thread thread1([&] {
            thread_result1 = worker.run(item.lhs, item.rhs, "adaptive");
        });
        std::thread thread2([&] {
            thread_result2 = worker2.run(item.lhs, item.rhs, "adaptive");
        });
        thread1.join();
        thread2.join();
        // Compare both workers and every timed Boost product to the same
        // result.
        const cpp_int expected = boost_integer(thread_result1);
        if (boost_integer(thread_result2) != expected) {
            return 7;
        }
        worker = item.name.starts_with("fixed-batch") ? batch.frozen_worker()
                                                      : warm.frozen_worker();
#ifdef KARATSUBA_BENCH_GMP
        mpz_t gx, gy, gz, expected_mpz;
        mpz_inits(gx, gy, gz, expected_mpz, nullptr);
        mpz_import(gx, item.lhs.size(), -1, sizeof(Limb), 0, 0,
                   item.lhs.data());
        mpz_import(gy, item.rhs.size(), -1, sizeof(Limb), 0, 0,
                   item.rhs.data());
        mpz_mul(expected_mpz, gx, gy);
#endif
#ifdef KARATSUBA_BENCH_FLINT
        fmpz_t fx, fy, fz;
        fmpz_init(fx);
        fmpz_init(fy);
        fmpz_init(fz);
        fmpz_set_mpz(fx, gx);
        fmpz_set_mpz(fy, gy);
#endif
        for (int round = 0; round < rounds; ++round) {
            Words result;
            cpp_int boost_result;

#ifdef KARATSUBA_BENCH_FLINT
            constexpr int arms = 8;
#elif defined(KARATSUBA_BENCH_GMP)
            constexpr int arms = 6;
#else
            constexpr int arms = 4;
#endif
            for (int step = 0; step < arms; ++step) {
                int arm = (step + round) % arms;
                std::int64_t ns = 0;
                const char *name;
                if (arm == 0) {
                    name = "native-cold";
                    ns = measure([&] {
                        result = cold.run(item.lhs, item.rhs, "adaptive");
                    });
                    if (boost_integer(result) != expected) {
                        return 3;
                    }
                } else if (arm == 1) {
                    name = "native-frozen";
                    ns = measure([&] {
                        result = worker.run(item.lhs, item.rhs, "adaptive");
                    });
                    if (boost_integer(result) != expected) {
                        return 4;
                    }
                } else if (arm == 2) {
                    name = "boost-prepared";
                    ns = measure([&] { boost_result = bx * by; });
                    if (boost_result != expected) {
                        return 5;
                    }
                } else if (arm == 3) {
                    name = "boost-conversion-arithmetic";
                    ns = measure([&] {
                        auto lhs = boost_integer(item.lhs);
                        auto rhs = boost_integer(item.rhs);
                        boost_result = lhs * rhs;
                    });
                    if (boost_result != expected) {
                        return 5;
                    }
                }
#ifdef KARATSUBA_BENCH_GMP
                else if (arm == 4) {
                    name = "gmp-prepared";
                    ns = measure([&] { mpz_mul(gz, gx, gy); });
                    if (mpz_cmp(gz, expected_mpz) != 0) {
                        return 6;
                    }
                } else if (arm == 5) {
                    name = "gmp-conversion-arithmetic";
                    ns = measure([&] {
                        mpz_import(gx, item.lhs.size(), -1, sizeof(Limb), 0, 0,
                                   item.lhs.data());
                        mpz_import(gy, item.rhs.size(), -1, sizeof(Limb), 0, 0,
                                   item.rhs.data());
                        mpz_mul(gz, gx, gy);
                    });
                    if (mpz_cmp(gz, expected_mpz) != 0) {
                        return 6;
                    }
                }
#endif
#ifdef KARATSUBA_BENCH_FLINT
                else if (arm == 6) {
                    name = "flint-prepared";
                    ns = measure([&] { fmpz_mul(fz, fx, fy); });
                    fmpz_get_mpz(gz, fz);
                    if (mpz_cmp(gz, expected_mpz) != 0) {
                        return 8;
                    }
                } else {
                    name = "flint-conversion-arithmetic";
                    ns = measure([&] {
                        mpz_import(gx, item.lhs.size(), -1, sizeof(Limb), 0, 0,
                                   item.lhs.data());
                        mpz_import(gy, item.rhs.size(), -1, sizeof(Limb), 0, 0,
                                   item.rhs.data());
                        fmpz_set_mpz(fx, gx);
                        fmpz_set_mpz(fy, gy);
                        fmpz_mul(fz, fx, fy);
                    });
                    fmpz_get_mpz(gz, fz);
                    if (mpz_cmp(gz, expected_mpz) != 0) {
                        return 8;
                    }
                }
#endif
                std::cout << item.name << ',' << name << ',' << bits << ','
                          << round << ',' << ns << ','
                          << item.lhs[0] * item.rhs[0] << '\n';
            }
        }
#ifdef KARATSUBA_BENCH_FLINT
        fmpz_clear(fx);
        fmpz_clear(fy);
        fmpz_clear(fz);
#endif
#ifdef KARATSUBA_BENCH_GMP
        mpz_clears(gx, gy, gz, expected_mpz, nullptr);
#endif
    }
} catch (...) {
    return 1;
}
