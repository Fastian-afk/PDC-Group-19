#include "priority.hpp"

#include <algorithm>
#include <atomic>
#include <fstream>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <omp.h>

using namespace std;

uint64_t splitmix(uint64_t value)
{
    value += 0x9e3779b97f4a7c15ULL;
    value = (value ^ (value >> 30)) * 0xbf58476d1ce4e5b9ULL;
    value = (value ^ (value >> 27)) * 0x94d049bb133111ebULL;
    return value ^ (value >> 31);
}

namespace
{
struct Buckets
{
    vector<vector<Vertex>> byDegree;
    vector<Vertex> degree;
    vector<size_t> position;
    Vertex minimum = 0;

    explicit Buckets(const Graph& graph)
        : byDegree(graph.maxDegree() + 1), degree(graph.size()), position(graph.size())
    {
        for (Vertex v = 0; v < graph.size(); ++v)
            insert(v, graph.degree(v));
    }

    void insert(Vertex v, Vertex d)
    {
        degree[v] = d;
        position[v] = byDegree[d].size();
        byDegree[d].push_back(v);
        minimum = min(minimum, d);
    }

    void move(Vertex v, Vertex d)
    {
        auto& old = byDegree[degree[v]];
        old[position[v]] = old.back();
        position[old.back()] = position[v];
        old.pop_back();
        insert(v, d);
    }

    void take(vector<Vertex>& frontier)
    {
        while (byDegree[minimum].empty())
            ++minimum;
        frontier.clear();
        frontier.swap(byDegree[minimum]);
    }
};

void peel(const Graph& graph, Priority& result, int threads, bool parallel)
{
    const Vertex n = graph.size();
    result.levels.assign(n, n);
    Buckets buckets(graph);
    vector<Vertex> frontier;
    unique_ptr<atomic<Vertex>[]> pending;
    vector<vector<Vertex>> touched(parallel ? threads : 0);
    if (parallel)
    {
        pending = make_unique<atomic<Vertex>[]>(n);
        for (Vertex v = 0; v < n; ++v)
            pending[v].store(buckets.degree[v], memory_order_relaxed);
    }
    for (size_t remaining = n; remaining != 0; remaining -= frontier.size())
    {
        buckets.take(frontier);
        result.degeneracy = max(result.degeneracy, buckets.minimum);
        for (Vertex v : frontier)
            result.levels[v] = result.peelRounds;
        ++result.peelRounds;

        if (!parallel)
        {
            for (Vertex v : frontier)
                for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                {
                    const Vertex u = graph.adjacent[i];
                    if (result.levels[u] == n)
                        buckets.move(u, buckets.degree[u] - 1);
                }
            continue;
        }

        // Levels and old bucket degrees are stable during this batch. Exactly one
        // decrement per touched vertex sees its old bucket degree and queues it.
        #pragma omp parallel num_threads(threads)
        {
            auto& local = touched[omp_get_thread_num()];
            #pragma omp for schedule(static)
            for (size_t j = 0; j < frontier.size(); ++j)
            {
                const Vertex v = frontier[j];
                for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                {
                    const Vertex u = graph.adjacent[i];
                    if (result.levels[u] == n &&
                        pending[u].fetch_sub(1, memory_order_relaxed) == buckets.degree[u])
                        local.push_back(u);
                }
            }
        }
        // The team join publishes queues and all degree updates before relocation.
        for (auto& local : touched)
        {
            for (Vertex u : local)
                buckets.move(u, pending[u].load(memory_order_relaxed));
            local.clear();
        }
    }
}
}

Priority makePriority(const Graph& graph, const string& order, uint64_t seed,
                      int threads, bool parallel, const string& priorityFile)
{
    Priority result;
    const Vertex n = graph.size();
    result.key.resize(n);
    result.descending.resize(n);
    iota(result.descending.begin(), result.descending.end(), Vertex{0});

    if (!priorityFile.empty())
    {
        ifstream input(priorityFile);
        if (!input)
            throw runtime_error("cannot open priority file");
        string token;
        vector<unsigned char> seen(n);
        for (Vertex v = 0; v < n; ++v)
        {
            if (!(input >> token))
                throw runtime_error("too few ranks in priority file");
            const auto rank = unsignedValue(token);
            if (rank >= n || seen[rank])
                throw runtime_error("priority file must contain a permutation of 0..n-1");
            seen[rank] = 1;
            result.key[v] = rank;
            result.descending[n - 1 - rank] = v;
        }
        if (input >> token)
            throw runtime_error("too many ranks in priority file");
        return result;
    }

    if (order == "sdl")
        peel(graph, result, threads, parallel);
    if (order != "ff")
    {
        vector<uint64_t> hash(n);
        for (Vertex v = 0; v < n; ++v)
            hash[v] = splitmix(seed + v);
        sort(result.descending.begin(), result.descending.end(), [&](Vertex a, Vertex b)
        {
            if (order == "sdl" && result.levels[a] != result.levels[b])
                return result.levels[a] > result.levels[b];
            if (order != "r" && graph.degree(a) != graph.degree(b))
                return graph.degree(a) > graph.degree(b);
            if (hash[a] != hash[b])
                return hash[a] > hash[b];
            return a < b;
        });
    }
    for (Vertex i = 0; i < n; ++i)
        result.key[result.descending[i]] = uint64_t(n) - i;
    return result;
}
