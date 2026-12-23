// Arithmetic-only comparison of prepared native operands with installed
// libraries. Build with C++20, pthreads and optional KARATSUBA_BENCH_GMP and
// -lgmp.
#include "native/bridge.hpp"
#include <boost/multiprecision/cpp_int.hpp>
#ifdef KARATSUBA_BENCH_GMP
#include <gmp.h>
#endif
#ifdef KARATSUBA_BENCH_FLINT
#include <flint/fmpz.h>
#ifndef KARATSUBA_BENCH_GMP
#error FLINT benchmark requires GMP
#endif
#endif
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <random>
#include <string>
#include <thread>
#include <vector>

using Limb = std::uint64_t;
using Words = std::vector<Limb>;
using Engine = karatsuba_native::Engine<Limb>;
using boost::multiprecision::cpp_int;

static Words random_words(std::mt19937_64 &rng, std::size_t count) {
    Words result(count);
    for (auto &word : result)
        word = rng();
    result.back() |= Limb(1) << 63;
    return result;
}

static cpp_int boost_integer(const Words &words) {
    cpp_int result;
    import_bits(result, words.begin(), words.end(), 64, false);
    return result;
}

struct Case {
    std::string name;
    Words x, y;
};
static std::vector<Case> cases(std::size_t count, std::uint64_t seed) {
    std::mt19937_64 rng(seed);
    Words a = random_words(rng, count), b = random_words(rng, count);
    Words sparse_a(count), sparse_b(count);
    sparse_a[0] = 1;
    sparse_a.back() = Limb(1) << 63;
    sparse_b[0] = 7;
    sparse_b.back() = Limb(1) << 62;
    Words repeat_a(count), repeat_b(count);
    for (std::size_t i = 0; i < count; ++i) {
        repeat_a[i] = a[i % 4];
        repeat_b[i] = b[i % 4];
    }
    Words prefix = a, suffix = a, interior = a;
    for (std::size_t i = 0; i < count / 4; ++i) {
        prefix[i] = rng();
        suffix[count - 1 - i] = rng();
        interior[count / 2 + i] = rng();
    }
    auto independent = random_words(rng, count);
    auto independent2 = random_words(rng, count);
    auto independent3 = random_words(rng, count);
    return {
        {"fixed-batch-1", a, independent},  {"fixed-batch-2", a, independent2},
        {"fixed-batch-3", a, independent3}, {"dense", a, b},
        {"sparse", sparse_a, sparse_b},     {"repeating", repeat_a, repeat_b},
        {"shared-prefix", a, prefix},       {"shared-suffix", a, suffix},
        {"shared-interior", a, interior}};
}

template <class Function> static std::uint64_t measure(Function fn) {
    const auto start = std::chrono::steady_clock::now();
    fn();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now() - start)
        .count();
}

int main(int argc, char **argv) {
    const std::size_t bits = argc > 1 ? std::stoull(argv[1]) : 4096;
    const int rounds = argc > 2 ? std::stoi(argv[2]) : 7;
    if (bits < 256 || bits % 64 || rounds < 1)
        return 2;
    auto dataset = cases(bits / 64, 0x31415926);
    Engine batch(256, 256, 1024, 64);
    Words batch_seed = dataset.front().y;
    batch_seed.back() ^= Limb(1) << 62;
    (void)batch.run(dataset.front().x, batch_seed, "adaptive");
    batch.admission = "ReadOnly";
    std::cout << "case,engine,bits,round,ns,checksum\n";
    for (const auto &item : dataset) {
        // Conversion is excluded from every timed interval.
        auto bx = boost_integer(item.x), by = boost_integer(item.y);
        Engine cold(0, 256, 1024, 64), warm(256, 256, 1024, 64);
        // Prime with related operands, then freeze the worker cache.
        Words seed_x = item.x;
        seed_x.back() ^= Limb(1) << 62;
        auto seed = warm.run(seed_x, item.y, "adaptive");
        (void)seed;
        warm.admission = "ReadOnly";
        auto worker = item.name.starts_with("fixed-batch")
                          ? batch.frozen_worker()
                          : warm.frozen_worker();
        auto worker2 = item.name.starts_with("fixed-batch")
                           ? batch.frozen_worker()
                           : warm.frozen_worker();
        Words thread_result1, thread_result2;
        std::thread thread1(
            [&] { thread_result1 = worker.run(item.x, item.y, "adaptive"); });
        std::thread thread2(
            [&] { thread_result2 = worker2.run(item.x, item.y, "adaptive"); });
        thread1.join();
        thread2.join();
        if (boost_integer(thread_result1) != bx * by ||
            boost_integer(thread_result2) != bx * by)
            return 7;
        worker = item.name.starts_with("fixed-batch") ? batch.frozen_worker()
                                                      : warm.frozen_worker();
#ifdef KARATSUBA_BENCH_GMP
        mpz_t gx, gy, gz, expected_mpz;
        mpz_inits(gx, gy, gz, expected_mpz, nullptr);
        mpz_import(gx, item.x.size(), -1, sizeof(Limb), 0, 0, item.x.data());
        mpz_import(gy, item.y.size(), -1, sizeof(Limb), 0, 0, item.y.data());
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
            const auto expected = bx * by;
#ifdef KARATSUBA_BENCH_FLINT
            constexpr int arms = 8;
#elif defined(KARATSUBA_BENCH_GMP)
            constexpr int arms = 6;
#else
            constexpr int arms = 4;
#endif
            for (int step = 0; step < arms; ++step) {
                int arm = (step + round) % arms;
                std::uint64_t ns = 0;
                const char *name = "";
                if (arm == 0) {
                    name = "native-cold";
                    ns = measure(
                        [&] { result = cold.run(item.x, item.y, "adaptive"); });
                    if (boost_integer(result) != expected)
                        return 3;
                } else if (arm == 1) {
                    name = "native-frozen";
                    ns = measure([&] {
                        result = worker.run(item.x, item.y, "adaptive");
                    });
                    if (boost_integer(result) != expected)
                        return 4;
                } else if (arm == 2) {
                    name = "boost-prepared";
                    ns = measure([&] { boost_result = bx * by; });
                    if (boost_result != expected)
                        return 5;
                } else if (arm == 3) {
                    name = "boost-conversion-arithmetic";
                    ns = measure([&] {
                        auto x = boost_integer(item.x);
                        auto y = boost_integer(item.y);
                        boost_result = x * y;
                    });
                    if (boost_result != expected)
                        return 5;
                }
#ifdef KARATSUBA_BENCH_GMP
                else if (arm == 4) {
                    name = "gmp-prepared";
                    ns = measure([&] { mpz_mul(gz, gx, gy); });
                    if (mpz_cmp(gz, expected_mpz) != 0)
                        return 6;
                } else if (arm == 5) {
                    name = "gmp-conversion-arithmetic";
                    ns = measure([&] {
                        mpz_import(gx, item.x.size(), -1, sizeof(Limb), 0, 0,
                                   item.x.data());
                        mpz_import(gy, item.y.size(), -1, sizeof(Limb), 0, 0,
                                   item.y.data());
                        mpz_mul(gz, gx, gy);
                    });
                    if (mpz_cmp(gz, expected_mpz) != 0)
                        return 6;
                }
#endif
#ifdef KARATSUBA_BENCH_FLINT
                else if (arm == 6) {
                    name = "flint-prepared";
                    ns = measure([&] { fmpz_mul(fz, fx, fy); });
                    fmpz_get_mpz(gz, fz);
                    if (mpz_cmp(gz, expected_mpz) != 0)
                        return 8;
                } else {
                    name = "flint-conversion-arithmetic";
                    ns = measure([&] {
                        mpz_import(gx, item.x.size(), -1, sizeof(Limb), 0, 0,
                                   item.x.data());
                        mpz_import(gy, item.y.size(), -1, sizeof(Limb), 0, 0,
                                   item.y.data());
                        fmpz_set_mpz(fx, gx);
                        fmpz_set_mpz(fy, gy);
                        fmpz_mul(fz, fx, fy);
                    });
                    fmpz_get_mpz(gz, fz);
                    if (mpz_cmp(gz, expected_mpz) != 0)
                        return 8;
                }
#endif
                std::cout << item.name << ',' << name << ',' << bits << ','
                          << round << ',' << ns << ',' << item.x[0] * item.y[0]
                          << '\n';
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
}
