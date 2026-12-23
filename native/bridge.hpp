#pragma once
#include "kernel.hpp"
#include <map>
#include <memory>
#include <string>
#include <string_view>

namespace karatsuba_native {
// Fixed slot count with FIFO replacement. A single packed allocation owns the
// exact canonical pair and product. The byte limit applies to these payloads.
template <class L> struct MulCache {
    struct Entry {
        std::unique_ptr<L[]> data;
        size_t a = 0, b = 0, p = 0;
        uint64_t hash = 0, epoch = 0;
        size_t link = 0; // One-based slot index; zero marks the end.
        size_t bytes() const { return (a + b + p) * sizeof(L); }
        View<L> product() const { return {data.get() + a + b, p}; }
        bool matches(View<L> x, View<L> y, uint64_t h) const {
            return data && hash == h && x.size() == a && y.size() == b &&
                   std::equal(x.begin(), x.end(), data.get()) &&
                   std::equal(y.begin(), y.end(), data.get() + a);
        }
    };
    std::vector<Entry> slots;
    std::vector<size_t> heads;
    size_t next = 0, count = 0, bytes = 0;
    explicit MulCache(size_t n) : slots(n), heads(n) {}
    const Entry *find(View<L> a, View<L> b, uint64_t h) const {
        for (size_t pos = heads[h % heads.size()]; pos;
             pos = slots[pos - 1].link) {
            const auto &e = slots[pos - 1];
            if (e.matches(a, b, h))
                return &e;
        }
        return nullptr;
    }
};

template <class L> struct MulContext {
    using Cache = MulCache<L>;
    using V = View<L>;
    std::shared_ptr<Cache> table;
    size_t max_bytes = std::numeric_limits<size_t>::max();
    unsigned min_admit_limbs = 0, max_depth = 1;
    std::string admission = "Always", split_mode = "AdaptiveMask";
    unsigned floor, cutoff, hash_bits;
    uint64_t calls = 0, probes = 0, hits = 0, prior_hits = 0, root_hits = 0,
             descendant_hits = 0, plan_probes = 0, plan_hits = 0, evictions = 0,
             writes = 0, k2 = 0, toom3 = 0, toom4 = 0, shifted = 0,
             last_hit_bits = 0, last_shift = 0;
    std::array<unsigned, 8> hints{};
    std::array<uint64_t, 256> seen{};
    unsigned hint_count = 0;
    std::string_view mode;
    MulContext(size_t capacity, unsigned f, unsigned c, unsigned h)
        : table(capacity ? std::make_shared<Cache>(capacity) : nullptr),
          floor(f), cutoff(std::max(c, W<L>)), hash_bits(h) {
        if (h > 64)
            throw std::invalid_argument("hash_bits exceeds 64");
    }
    // Share only immutable entries. Each worker gets private counters and
    // scratch.
    MulContext frozen_worker() const {
        if (admission != "ReadOnly")
            throw std::logic_error("freeze the source first");
        return *this;
    }
    void clear() {
        auto cap = table ? table->slots.size() : 0;
        MulContext fresh(cap, floor, cutoff, hash_bits);
        fresh.max_bytes = max_bytes;
        fresh.min_admit_limbs = min_admit_limbs;
        fresh.max_depth = max_depth;
        fresh.admission = admission;
        fresh.split_mode = split_mode;
        *this = std::move(fresh);
    }
    static void canonical(V &a, V &b) {
        if (a.size() > b.size() ||
            (a.size() == b.size() &&
             std::lexicographical_compare(b.rbegin(), b.rend(), a.rbegin(),
                                          a.rend())))
            std::swap(a, b);
    }
    uint64_t hash(V a, V b) const {
        // Sample endpoints for quick rejection. Full equality is always
        // required.
        uint64_t h = (uint64_t(a.front()) * 0x9e3779b97f4a7c15ULL) ^ b.front();
        h ^= std::rotl(uint64_t(a.back()), 17) ^
             std::rotl(uint64_t(b.back()), 33) ^ a.size() ^ (b.size() << 16);
        return hash_bits == 64 ? h : h & ((uint64_t(1) << hash_bits) - 1);
    }
    bool eligible(V a, V b, unsigned depth) const {
        return table && !a.empty() && !b.empty() &&
               (!depth || (std::min(a.size(), b.size()) >= min_admit_limbs &&
                           std::min(width(a), width(b)) >= floor));
    }
    V lookup(V a, V b, unsigned depth) {
        if (!eligible(a, b, depth))
            return {};
        probes++;
        canonical(a, b);
        auto *e = table->find(a, b, hash(a, b));
        if (!e)
            return {};
        hits++;
        if (e->epoch < calls) {
            prior_hits++;
            last_hit_bits = width(b);
            if (depth >= 2)
                descendant_hits++;
        }
        if (!depth)
            root_hits++;
        return e->product();
    }
    void store(V a, V b, V p, unsigned depth) {
        if (!eligible(a, b, depth) || admission == "ReadOnly" ||
            (admission == "DepthCapped" && depth > max_depth))
            return;
        if (!table.unique())
            throw std::logic_error("shared cache is frozen");
        canonical(a, b);
        auto h = hash(a, b);
        if (admission == "SecondMiss") {
            auto &stamp = seen[h % seen.size()];
            if (stamp != (h | 1)) {
                stamp = h | 1;
                return;
            }
        }
        size_t n = a.size() + b.size() + p.size();
        if (n > max_bytes / sizeof(L))
            return;
        auto data = std::make_unique_for_overwrite<L[]>(n);
        auto dst = std::copy(a.begin(), a.end(), data.get());
        dst = std::copy(b.begin(), b.end(), dst);
        std::copy(p.begin(), p.end(), dst);
        auto &t = *table;
        while (t.count && (t.count == t.slots.size() ||
                           t.bytes > max_bytes - n * sizeof(L))) {
            const size_t victim =
                (t.next + t.slots.size() - t.count) % t.slots.size();
            auto &old = t.slots[victim];
            auto *link = &t.heads[old.hash % t.heads.size()];
            while (*link != victim + 1)
                link = &t.slots[*link - 1].link;
            *link = old.link;
            t.bytes -= old.bytes();
            old = {};
            t.count--;
            evictions++;
        }
        auto &head = t.heads[h % t.heads.size()];
        t.slots[t.next] = {std::move(data), a.size(), b.size(), p.size(), h,
                           calls,           head};
        head = t.next + 1;
        t.bytes += n * sizeof(L);
        t.next = (t.next + 1) % t.slots.size();
        t.count++;
        writes++;
    }
    bool probe(V a, V b) {
        if (!eligible(a, b, 1))
            return false;
        plan_probes++;
        canonical(a, b);
        if (!table->find(a, b, hash(a, b)))
            return false;
        plan_hits++;
        return true;
    }
    std::pair<unsigned, unsigned> split(V a, V b, unsigned /*depth*/) {
        unsigned small = std::min(width(a), width(b)),
                 large = std::max(width(a), width(b));
        auto rounded = [](unsigned n) { return (n + W<L> - 1) / W<L>; };
        unsigned k = 2, shift = (rounded(small) / 2) * W<L>;
        if (mode == "toom4" && 3 * ((rounded(large) + 3) / 4) * W<L> < small)
            k = 4;
        else if ((mode == "toom3" || mode == "toom4" ||
                  (mode == "adaptive" && small >= 512)) &&
                 2 * ((rounded(large) + 2) / 3) * W<L> < small)
            k = 3;
        if (k > 2)
            shift = ((rounded(large) + k - 1) / k) * W<L>;
        if (hint_count && small >= 768) {
            auto score = [&](unsigned arity, unsigned s) {
                // Compare actual endpoint hits; changing a split costs
                // interpolation work.
                auto mark = scratch.top;
                auto lo = probe(scratch.slice(a, 0, s), scratch.slice(b, 0, s));
                auto off = (arity - 1) * s;
                auto hi = probe(scratch.slice(a, off, large),
                                scratch.slice(b, off, large));
                scratch.top = mark;
                double u = s, v = large - off, m = std::max(u, v);
                return (lo ? 0 : u * u) + (hi ? 0 : v * v) +
                       (arity == 2 ? 1. : 3.2) * m * m;
            };
            auto best = score(k, shift);
            const unsigned base = shift, base_k = k;
            for (unsigned i = 0; i < hint_count; i++) {
                auto w = hints[i];
                if (w >= small)
                    continue;
                for (unsigned arity : {2u, 3u}) {
                    if (arity == 3 && (small < 512 || large >= 2 * small))
                        continue;
                    for (unsigned s : {w, (small - w) / (arity - 1)}) {
                        if (!s || s >= small || (s == base && arity == base_k))
                            continue;
                        if (arity == 3 && (2 * s >= small || 3 * s < large))
                            continue;
                        if (arity == 2 &&
                            (s < small / 3 || s > small - small / 3))
                            continue;
                        auto cost = score(arity, s);
                        if (cost < best) {
                            best = cost;
                            k = arity;
                            shift = s;
                        }
                    }
                }
            }
            if (k != base_k || shift != base) {
                shifted++;
                last_shift = shift;
            }
        }
        if (k == 2)
            k2++;
        else if (k == 3)
            toom3++;
        else
            toom4++;
        return {k, shift};
    }
    Arena<L> scratch{0};
    Words<L> run(V a, V b, std::string_view algorithm) {
        a = normalized(a);
        b = normalized(b);
        if (algorithm != "adaptive" && algorithm != "karatsuba" &&
            algorithm != "schoolbook" && algorithm != "toom3" &&
            algorithm != "toom4")
            throw std::invalid_argument("unknown algorithm");
        if (a.size() > UINT32_MAX / (4 * W<L>) ||
            b.size() > UINT32_MAX / (4 * W<L>))
            throw std::length_error("operand too large");
        calls++;
        mode = algorithm;
        hint_count = 0;
        if (algorithm == "schoolbook")
            return schoolbook<L>(a, b);
        if (table && mode == "adaptive" && split_mode == "AdaptiveMask") {
            auto &t = *table;
            for (size_t i = 0; i < t.count && hint_count < hints.size(); i++) {
                const auto &e =
                    t.slots[(t.next + t.slots.size() - 1 - i) % t.slots.size()];
                unsigned w = width<L>({e.data.get() + e.a, e.b});
                if (std::find(hints.begin(), hints.begin() + hint_count, w) ==
                    hints.begin() + hint_count)
                    hints[hint_count++] = w;
            }
        }
        if (split_mode == "Fixed" && algorithm == "adaptive")
            mode = "karatsuba";
        scratch.top = 0;
        if (std::min(width(a), width(b)) > cutoff) {
            size_t need = 12 * (a.size() + b.size() + 32);
            if (scratch.data.size() < need)
                scratch.data.resize(need);
        }
        return walk<L>(a, b, cutoff, *this, scratch, 0);
    }
    std::map<std::string, uint64_t> stats() const {
        return {{"limb_bits", W<L>},
                {"calls", calls},
                {"entries", table ? table->count : 0},
                {"retained_bytes", table ? table->bytes : 0},
                {"max_bytes", max_bytes},
                {"probes", probes},
                {"hits", hits},
                {"prior_hits", prior_hits},
                {"root_hits", root_hits},
                {"descendant_hits", descendant_hits},
                {"plan_probes", plan_probes},
                {"plan_hits", plan_hits},
                {"evictions", evictions},
                {"writes", writes},
                {"k2", k2},
                {"toom3", toom3},
                {"toom4", toom4},
                {"shifted", shifted},
                {"last_hit_bits", last_hit_bits},
                {"last_shift", last_shift}};
    }
};
template <class L> using Engine = MulContext<L>;
} // namespace karatsuba_native
