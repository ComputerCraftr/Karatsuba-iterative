// Arithmetic-only comparison of prepared native operands with installed libraries.
// Build: c++ -std=c++20 -O3 -I. -DKARATSUBA_BENCH_GMP benchmarks/native_libs.cpp -lgmp -o /tmp/native_libs
// Run serially: flock /tmp/karatsuba-benchmark.lock /tmp/native_libs > /tmp/native_libs.csv
#include "native/bridge.hpp"
#include <boost/multiprecision/cpp_int.hpp>
#ifdef KARATSUBA_BENCH_GMP
#include <gmp.h>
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

static Words random_words(std::mt19937_64& rng, std::size_t count) {
    Words result(count);
    for (auto& word : result) word = rng();
    result.back() |= Limb(1) << 63;
    return result;
}

static cpp_int boost_integer(const Words& words) {
    cpp_int result;
    import_bits(result, words.begin(), words.end(), 64, false);
    return result;
}

struct Case { std::string name; Words x, y; };
static std::vector<Case> cases(std::size_t count, std::uint64_t seed) {
    std::mt19937_64 rng(seed);
    Words a = random_words(rng, count), b = random_words(rng, count);
    Words sparse_a(count), sparse_b(count);
    sparse_a[0] = 1; sparse_a.back() = Limb(1) << 63;
    sparse_b[0] = 7; sparse_b.back() = Limb(1) << 62;
    Words repeat_a(count), repeat_b(count);
    for (std::size_t i = 0; i < count; ++i) {
        repeat_a[i] = a[i % 4]; repeat_b[i] = b[i % 4];
    }
    Words prefix = a, suffix = a, interior = a;
    for (std::size_t i = 0; i < count / 4; ++i) {
        prefix[i] = rng(); suffix[count - 1 - i] = rng();
        interior[count / 2 + i] = rng();
    }
    return {{"dense", a, b}, {"sparse", sparse_a, sparse_b}, {"repeating", repeat_a, repeat_b},
            {"fixed-operand", a, prefix}, {"shared-prefix", a, prefix},
            {"shared-suffix", a, suffix}, {"shared-interior", a, interior}};
}

template<class Function> static std::uint64_t measure(Function fn) {
    const auto start = std::chrono::steady_clock::now();
    fn();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
}

int main(int argc, char** argv) {
    const std::size_t bits = argc > 1 ? std::stoull(argv[1]) : 4096;
    const int rounds = argc > 2 ? std::stoi(argv[2]) : 7;
    if (bits < 256 || bits % 64 || rounds < 1) return 2;
    auto dataset = cases(bits / 64, 0x31415926);
    std::cout << "case,engine,bits,round,ns,checksum\n";
    for (const auto& item : dataset) {
        // Conversion is excluded from every timed interval.
        auto bx = boost_integer(item.x), by = boost_integer(item.y);
        Engine cold(0, 256, 1024, 64), warm(256, 256, 1024, 64);
        // Prime with related operands, then freeze the worker cache.
        Words seed_x = item.x;
        seed_x.back() ^= Limb(1) << 62;
        auto seed = warm.run(seed_x, item.y, "adaptive");
        (void)seed;
        warm.admission = "ReadOnly";
        auto worker = warm.frozen_worker();
        auto worker2 = warm.frozen_worker();
        Words thread_result1, thread_result2;
        std::thread thread1([&] { thread_result1 = worker.run(item.x, item.y, "adaptive"); });
        std::thread thread2([&] { thread_result2 = worker2.run(item.x, item.y, "adaptive"); });
        thread1.join(); thread2.join();
        if (boost_integer(thread_result1) != bx * by || boost_integer(thread_result2) != bx * by) return 7;
        worker = warm.frozen_worker();
#ifdef KARATSUBA_BENCH_GMP
        mpz_t gx, gy, gz;
        mpz_inits(gx, gy, gz, nullptr);
        mpz_import(gx, item.x.size(), -1, sizeof(Limb), 0, 0, item.x.data());
        mpz_import(gy, item.y.size(), -1, sizeof(Limb), 0, 0, item.y.data());
#endif
        for (int round = 0; round < rounds; ++round) {
            Words result;
            cpp_int boost_result;
            std::uint64_t ns = measure([&] { result = cold.run(item.x, item.y, "adaptive"); });
            auto check = result.empty() ? 0 : result[0];
            if (boost_integer(result) != bx * by) return 3;
            std::cout << item.name << ",native-cold," << bits << ',' << round << ',' << ns << ',' << check << '\n';
            ns = measure([&] { result = worker.run(item.x, item.y, "adaptive"); });
            check = result.empty() ? 0 : result[0];
            if (boost_integer(result) != bx * by) return 4;
            std::cout << item.name << ",native-frozen," << bits << ',' << round << ',' << ns << ',' << check << '\n';
            ns = measure([&] { boost_result = bx * by; });
            if (boost_result != boost_integer(result)) return 5;
            std::cout << item.name << ",boost," << bits << ',' << round << ',' << ns << ',' << check << '\n';
#ifdef KARATSUBA_BENCH_GMP
            ns = measure([&] { mpz_mul(gz, gx, gy); });
            if (mpz_get_ui(gz) != static_cast<unsigned long>(check)) return 6;
            std::cout << item.name << ",gmp," << bits << ',' << round << ',' << ns << ',' << check << '\n';
#endif
        }
#ifdef KARATSUBA_BENCH_GMP
        mpz_clears(gx, gy, gz, nullptr);
#endif
    }
}
