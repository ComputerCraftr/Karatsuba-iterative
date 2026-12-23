#ifndef KARATSUBA_NATIVE_BRIDGE_HPP
#define KARATSUBA_NATIVE_BRIDGE_HPP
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
        std::shared_ptr<L[]> shared;
        L *ptr() const { return shared ? shared.get() : data.get(); }
        size_t local_a = 0, local_b = 0, local_p = 0;
        uint64_t hash = 0, epoch = 0;
        size_t link = 0; // One-based slot index; zero marks the end.
        size_t bytes() const {
            return (local_a + local_b + local_p) * sizeof(L);
        }
        View<L> product() const { return {ptr() + local_a + local_b, local_p}; }
        bool matches(View<L> local_x, View<L> local_y, uint64_t local_h) const {
            return ptr() && hash == local_h && local_x.size() == local_a &&
                   local_y.size() == local_b &&
                   std::equal(local_x.begin(), local_x.end(), ptr()) &&
                   std::equal(local_y.begin(), local_y.end(), ptr() + local_a);
        }
    };
    std::vector<Entry> slots;
    std::vector<size_t> heads;
    size_t next = 0, count = 0, bytes = 0, shared_resident = 0;
    explicit MulCache(size_t local_n) : slots(local_n), heads(local_n) {}
    const Entry *find(View<L> local_a, View<L> local_b,
                      uint64_t local_h) const {
        for (size_t pos = heads[local_h % heads.size()]; pos != 0U;
             pos = slots[pos - 1].link) {
            const auto &local_e = slots[pos - 1];
            if (local_e.matches(local_a, local_b, local_h)) {
                return &local_e;
            }
        }
        return nullptr;
    }
};

template <class L> struct MulContext {
    using Cache = MulCache<L>;
    using V = View<L>;
    std::shared_ptr<Cache> table;
    std::shared_ptr<size_t> shared_live;
    size_t max_bytes = std::numeric_limits<size_t>::max();
    unsigned min_admit_limbs = 0, max_depth = 1;
    uint64_t min_work = 0;
    bool gate_root_limbs = false, direct_limb = false;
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
    MulContext(size_t capacity, unsigned local_f, unsigned local_c,
               unsigned local_h)
        : table((capacity != 0U) ? std::make_shared<Cache>(capacity) : nullptr),
          floor(local_f), cutoff(std::max(local_c, limb_width<L>)),
          hash_bits(local_h) {
        if (local_h > 64) {
            throw std::invalid_argument("hash_bits exceeds 64");
        }
    }
    // Share only immutable entries. Each worker gets private counters and
    // scratch.
    MulContext frozen_worker() const {
        if (admission != "ReadOnly") {
            throw std::logic_error("freeze the source first");
        }
        return *this;
    }
    void clear() {
        auto cap = table ? table->slots.size() : 0;
        MulContext fresh(cap, floor, cutoff, hash_bits);
        fresh.shared_live = shared_live;
        fresh.max_bytes = max_bytes;
        fresh.min_admit_limbs = min_admit_limbs;
        fresh.min_work = min_work;
        fresh.gate_root_limbs = gate_root_limbs;
        fresh.direct_limb = direct_limb;
        fresh.max_depth = max_depth;
        fresh.admission = admission;
        fresh.split_mode = split_mode;
        *this = std::move(fresh);
    }
    static void canonical(V &local_a, V &local_b) {
        if (local_a.size() > local_b.size() ||
            (local_a.size() == local_b.size() &&
             std::lexicographical_compare(local_b.rbegin(), local_b.rend(),
                                          local_a.rbegin(), local_a.rend()))) {
            std::swap(local_a, local_b);
        }
    }
    uint64_t hash(V local_a, V local_b) const {
        // Sample endpoints for quick rejection. Full equality is always
        // required.
        uint64_t local_h = (uint64_t(local_a.front()) * 0x9e3779b97f4a7c15ULL) ^
                           local_b.front();
        local_h ^= std::rotl(uint64_t(local_a.back()), 17) ^
                   std::rotl(uint64_t(local_b.back()), 33) ^ local_a.size() ^
                   (local_b.size() << 16U);
        return hash_bits == 64 ? local_h
                               : local_h & ((uint64_t(1) << hash_bits) - 1);
    }
    bool eligible(V local_a, V local_b, unsigned depth) const {
        if (!table || local_a.empty() || local_b.empty()) {
            return false;
        }
        if (min_work && local_a.size() < ((min_work / local_b.size()) +
                                          (min_work % local_b.size() != 0))) {
            return false;
        }
        if (((depth != 0U) || gate_root_limbs) &&
            std::min(local_a.size(), local_b.size()) < min_admit_limbs) {
            return false;
        }
        return (depth == 0U) ||
               std::min(width(local_a), width(local_b)) >= floor;
    }
    V lookup(V local_a, V local_b, unsigned depth) {
        if (!eligible(local_a, local_b, depth)) {
            return {};
        }
        probes++;
        canonical(local_a, local_b);
        auto *local_e = table->find(local_a, local_b, hash(local_a, local_b));
        if (local_e == nullptr) {
            return {};
        }
        hits++;
        if (local_e->epoch < calls) {
            prior_hits++;
            last_hit_bits = width(local_b);
            if (depth >= 2) {
                descendant_hits++;
            }
        }
        if (depth == 0U) {
            root_hits++;
        }
        return local_e->product();
    }
    struct Borrowed {
        std::shared_ptr<L[]> owner;
        V product;
        size_t bytes = 0;
        bool missed = false;
    };
    struct Lease {
        std::unique_ptr<L[]> data;
        std::shared_ptr<size_t> counter;
        size_t bytes = 0;
        ~Lease() {
            if (counter) {
                *counter -= bytes;
            }
        }
    };
    Borrowed borrow(V local_a, V local_b) {
        if (!table || table.use_count() != 1 ||
            !eligible(local_a, local_b, 0)) {
            return {};
        }
        canonical(local_a, local_b);
        auto *entry = const_cast<Cache::Entry *>(
            table->find(local_a, local_b, hash(local_a, local_b)));
        if (entry == nullptr) {
            ++probes;
            return {{}, {}, 0, true};
        }
        if (!entry->shared) {
            if (!shared_live) {
                shared_live = std::make_shared<size_t>(0);
            }
            auto lease = std::make_shared<Lease>();
            lease->data = std::move(entry->data);
            lease->counter = shared_live;
            lease->bytes = entry->bytes();
            *shared_live += lease->bytes;
            table->shared_resident += lease->bytes;
            entry->shared = std::shared_ptr<L[]>(lease, lease->data.get());
        }
        ++calls;
        ++probes;
        ++hits;
        ++root_hits;
        if (entry->epoch < calls) {
            ++prior_hits;
            last_hit_bits = width(local_b);
        }
        return {entry->shared, entry->product(), entry->bytes()};
    }
    void store(V local_a, V local_b, V local_p, unsigned depth) {
        if (!eligible(local_a, local_b, depth) || admission == "ReadOnly" ||
            (admission == "DepthCapped" && depth > max_depth)) {
            return;
        }
        if (table.use_count() != 1) {
            throw std::logic_error("shared cache is frozen");
        }
        canonical(local_a, local_b);
        auto local_h = hash(local_a, local_b);
        if (admission == "SecondMiss") {
            auto &stamp = seen[local_h % seen.size()];
            if (stamp != (local_h | 1ULL)) {
                stamp = local_h | 1ULL;
                return;
            }
        }
        size_t local_n = local_a.size() + local_b.size() + local_p.size();
        if (local_n > max_bytes / sizeof(L)) {
            return;
        }
        auto &local_t = *table;
        while (local_t.count &&
               (local_t.count == local_t.slots.size() ||
                local_t.bytes + (shared_live
                                     ? *shared_live - local_t.shared_resident
                                     : 0) >
                    max_bytes - (local_n * sizeof(L)))) {
            const size_t victim =
                (local_t.next + local_t.slots.size() - local_t.count) %
                local_t.slots.size();
            auto &old = local_t.slots[victim];
            auto *link = &local_t.heads[old.hash % local_t.heads.size()];
            while (*link != victim + 1) {
                link = &local_t.slots[*link - 1].link;
            }
            *link = old.link;
            local_t.bytes -= old.bytes();
            if (old.shared) {
                local_t.shared_resident -= old.bytes();
            }
            old = {};
            local_t.count--;
            evictions++;
        }
        if (local_t.bytes +
                (shared_live ? *shared_live - local_t.shared_resident : 0) >
            max_bytes - (local_n * sizeof(L))) {
            return;
        }
        auto data = std::make_unique_for_overwrite<L[]>(local_n);
        auto *dst = std::copy(local_a.begin(), local_a.end(), data.get());
        dst = std::copy(local_b.begin(), local_b.end(), dst);
        std::copy(local_p.begin(), local_p.end(), dst);
        auto &head = local_t.heads[local_h % local_t.heads.size()];
        local_t.slots[local_t.next] = {
            std::move(data), {},      local_a.size(), local_b.size(),
            local_p.size(),  local_h, calls,          head,
        };
        head = local_t.next + 1;
        local_t.bytes += local_n * sizeof(L);
        local_t.next = (local_t.next + 1) % local_t.slots.size();
        local_t.count++;
        writes++;
    }
    bool probe(V local_a, V local_b) {
        if (!eligible(local_a, local_b, 1)) {
            return false;
        }
        plan_probes++;
        canonical(local_a, local_b);
        if (!table->find(local_a, local_b, hash(local_a, local_b))) {
            return false;
        }
        plan_hits++;
        return true;
    }
    std::pair<unsigned, unsigned> split(V local_a, V local_b,
                                        unsigned /*depth*/) {
        unsigned small = std::min(width(local_a), width(local_b)),
                 large = std::max(width(local_a), width(local_b));
        auto rounded = [](unsigned local_n) {
            return (local_n + limb_width<L> - 1) / limb_width<L>;
        };
        unsigned split_arity = 2,
                 split_width = (rounded(small) / 2) * limb_width<L>;
        if (mode == "toom4" &&
            3 * ((rounded(large) + 3) / 4) * limb_width<L> < small) {
            split_arity = 4;
        } else if ((mode == "toom3" || mode == "toom4" ||
                    (mode == "adaptive" && small >= 512)) &&
                   2 * ((rounded(large) + 2) / 3) * limb_width<L> < small) {
            split_arity = 3;
        }
        if (split_arity > 2) {
            split_width = ((rounded(large) + split_arity - 1) / split_arity) *
                          limb_width<L>;
        }
        if ((hint_count != 0U) && small >= 768) {
            auto score = [&](unsigned arity, unsigned candidate_width) {
                // Compare actual endpoint hits; changing a split costs
                // interpolation work.
                auto mark = scratch.top;
                auto lo = probe(scratch.slice(local_a, 0, candidate_width),
                                scratch.slice(local_b, 0, candidate_width));
                auto off = (arity - 1) * candidate_width;
                auto hi = probe(scratch.slice(local_a, off, large),
                                scratch.slice(local_b, off, large));
                scratch.top = mark;
                double local_u = candidate_width, local_v = large - off,
                       local_m = std::max(local_u, local_v);
                return (lo ? 0 : local_u * local_u) +
                       (hi ? 0 : local_v * local_v) +
                       ((arity == 2 ? 1. : 3.2) * local_m * local_m);
            };
            auto best = score(split_arity, split_width);
            const unsigned base = split_width, base_k = split_arity;
            for (unsigned local_i = 0; local_i < hint_count; local_i++) {
                auto local_w = hints[local_i];
                if (local_w >= small) {
                    continue;
                }
                for (unsigned arity : {2U, 3U}) {
                    if (arity == 3 && (small < 512 || large >= 2 * small)) {
                        continue;
                    }
                    for (unsigned candidate_width :
                         {local_w, (small - local_w) / (arity - 1)}) {
                        if ((candidate_width == 0U) ||
                            candidate_width >= small ||
                            (candidate_width == base && arity == base_k)) {
                            continue;
                        }
                        if (arity == 3 && (2 * candidate_width >= small ||
                                           3 * candidate_width < large)) {
                            continue;
                        }
                        if (arity == 2 &&
                            (candidate_width < small / 3 ||
                             candidate_width > small - (small / 3))) {
                            continue;
                        }
                        auto cost = score(arity, candidate_width);
                        if (cost < best) {
                            best = cost;
                            split_arity = arity;
                            split_width = candidate_width;
                        }
                    }
                }
            }
            if (split_arity != base_k || split_width != base) {
                shifted++;
                last_shift = split_width;
            }
        }
        if (split_arity == 2) {
            k2++;
        } else if (split_arity == 3) {
            toom3++;
        } else {
            toom4++;
        }
        return {split_arity, split_width};
    }
    Arena<L> scratch{0};
    Words<L> run(V local_a, V local_b, std::string_view algorithm,
                 bool missed = false) {
        local_a = normalized(local_a);
        local_b = normalized(local_b);
        if (algorithm != "adaptive" && algorithm != "karatsuba" &&
            algorithm != "schoolbook" && algorithm != "toom3" &&
            algorithm != "toom4") {
            throw std::invalid_argument("unknown algorithm");
        }
        if (local_a.size() > UINT32_MAX / (4 * limb_width<L>) ||
            local_b.size() > UINT32_MAX / (4 * limb_width<L>)) {
            throw std::length_error("operand too large");
        }
        calls++;
        mode = algorithm;
        // A borrowed miss already compared the full key. Resolve all other
        // exact roots before inspecting candidate widths or growing scratch.
        if (algorithm != "schoolbook" && !missed) {
            if (auto hit = lookup(local_a, local_b, 0); !hit.empty()) {
                return Words<L>(hit.begin(), hit.end());
            }
        }
        if (direct_limb && !local_a.empty() && !local_b.empty() &&
            std::min(local_a.size(), local_b.size()) == 1) {
            auto large = local_a.size() == 1 ? local_b : local_a;
            L small = local_a.size() == 1 ? local_a.front() : local_b.front();
            Words<L> result(large.size() + 1);
            Wide<L> carry = 0;
            for (size_t local_i = 0; local_i < large.size(); ++local_i) {
                Wide<L> word = (Wide<L>(large[local_i]) * small) + carry;
                result[local_i] = L(word);
                carry = word >> limb_width<L>;
            }
            result.back() = L(carry);
            trim(result);
            store(local_a, local_b, result, 0);
            return result;
        }
        hint_count = 0;
        if (algorithm == "schoolbook") {
            return schoolbook<L>(local_a, local_b);
        }
        const bool splits = std::min(width(local_a), width(local_b)) > cutoff;
        if (splits && table && mode == "adaptive" &&
            split_mode == "AdaptiveMask") {
            auto &local_t = *table;
            for (size_t local_i = 0;
                 local_i < local_t.count && hint_count < hints.size();
                 local_i++) {
                const auto &local_e =
                    local_t.slots[(local_t.next + local_t.slots.size() - 1 -
                                   local_i) %
                                  local_t.slots.size()];
                unsigned local_w = width<L>(
                    {local_e.ptr() + local_e.local_a, local_e.local_b});
                if (std::find(hints.begin(), hints.begin() + hint_count,
                              local_w) == hints.begin() + hint_count) {
                    hints[hint_count++] = local_w;
                }
            }
        }
        if (split_mode == "Fixed" && algorithm == "adaptive") {
            mode = "karatsuba";
        }
        scratch.top = 0;
        if (splits) {
            size_t need = 12 * (local_a.size() + local_b.size() + 32);
            if (scratch.data.size() < need) {
                scratch.data.resize(need);
            }
        }
        return walk<L>(local_a, local_b, cutoff, *this, scratch, 0);
    }
    std::map<std::string, uint64_t> stats() const {
        return {
            {"limb_bits", limb_width<L>},
            {"calls", calls},
            {"entries", table ? table->count : 0},
            {"retained_bytes", table ? table->bytes : 0},
            {
                "pinned_bytes",
                shared_live
                    ? *shared_live - (table ? table->shared_resident : 0)
                    : 0,
            },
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
            {"last_shift", last_shift},
        };
    }
};
template <class L> using Engine = MulContext<L>;
} // namespace karatsuba_native

#endif // KARATSUBA_NATIVE_BRIDGE_HPP
