#include "color.hpp"

#include <algorithm>
#include <atomic>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <omp.h>

using namespace std;

namespace
{
Color mex(const Graph& graph, const Priority& priority, Vertex v,
          const vector<Color>& colors, vector<Vertex>& marks)
{
    const auto bound = graph.degree(v);
    for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
    {
        const Vertex u = graph.adjacent[i];
        if (priority.key[u] <= priority.key[v])
            continue;
        const Color color = colors[u];
        if (color >= 0 && static_cast<Offset>(color) <= bound)
            marks[color] = v;
    }
    Vertex c = 0;
    while (marks[c] == v)
        ++c;
    return c;
}

bool ready(const Graph& graph, const Priority& priority, Vertex v, const vector<Color>& colors)
{
    for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
    {
        const Vertex u = graph.adjacent[i];
        if (priority.key[u] > priority.key[v] && colors[u] == uncolored)
            return false;
    }
    return true;
}

Vertex predecessors(const Graph& graph, const Priority& priority, Vertex v)
{
    Vertex result = 0;
    for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
        result += priority.key[graph.adjacent[i]] > priority.key[v];
    return result;
}

// Every rank is examined once in V0. Stamps avoid clearing the mex table per vertex.
void serialColor(const Graph& graph, const Priority& priority, Workspace& work)
{
    vector<Vertex> marks(graph.maxDegree() + 1, graph.size());
    for (Vertex v : priority.descending)
        work.colors[v] = mex(graph, priority, v, work.colors, marks);
}

void scanColor(const Graph& graph, const Priority& priority, bool compact, bool shortcut,
               int threads, Workspace& work)
{
    const Vertex n = graph.size();
    auto& colors = work.colors;
    auto& metrics = work.metrics;
    vector<Vertex> active(compact ? n : 0);
    iota(active.begin(), active.end(), Vertex{0});
    vector<Color> proposed(n, uncolored);
    vector<uint64_t> candidates(shortcut ? n : 0);
    vector<unsigned char> fits(shortcut ? n : 0);
    const Vertex maxDegree = graph.maxDegree();
    Vertex maxPred = 0;
    if (shortcut)
    {
        #pragma omp parallel for num_threads(threads) reduction(max:maxPred)
        for (Vertex v = 0; v < n; ++v)
        {
            const Vertex count = predecessors(graph, priority, v);
            maxPred = max(maxPred, count);
            fits[v] = count < 64;
            candidates[v] = count >= 63 ? UINT64_MAX : (uint64_t{1} << (count + 1)) - 1;
        }
        metrics.maxPredecessors = maxPred;
        ++metrics.barriers;
    }

    size_t remaining = n, width = 0;
    uint64_t tests = 0, hits = 0;
    bool stalled = false;
    #pragma omp parallel num_threads(threads) if(n > 0)
    {
        vector<Vertex> marks(maxDegree + 1, n);
        while (remaining && !stalled)
        {
            const size_t limit = compact ? active.size() : n;
            if (shortcut)
            {
                // Each vertex owns its mask. All workers read the previous
                // round's colors, then publish masks at the implicit barrier.
                #pragma omp for schedule(static)
                for (size_t j = 0; j < limit; ++j)
                {
                    const Vertex v = compact ? active[j] : j;
                    if (colors[v] != uncolored || !fits[v])
                        continue;
                    auto mask = candidates[v];
                    for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                    {
                        const Vertex u = graph.adjacent[i];
                        const Color c = colors[u];
                        if (priority.key[u] > priority.key[v] && c >= 0 && c < 64)
                            mask &= ~(uint64_t{1} << c);
                    }
                    candidates[v] = mask;
                }
            }

            #pragma omp for schedule(static) reduction(+:width,tests,hits)
            for (size_t j = 0; j < limit; ++j)
            {
                const Vertex v = compact ? active[j] : j;
                if (colors[v] != uncolored)
                    continue;
                // Only call mex when committing, so a vertex stamp is never reused.
                if (!shortcut || !fits[v])
                {
                    if (ready(graph, priority, v, colors))
                    {
                        proposed[v] = mex(graph, priority, v, colors, marks);
                        ++width;
                    }
                    continue;
                }

                const auto bit = candidates[v] & (uint64_t{0} - candidates[v]);
                bool waiting = false, blocked = false;
                for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                {
                    const Vertex u = graph.adjacent[i];
                    if (priority.key[u] > priority.key[v] && colors[u] == uncolored)
                    {
                        waiting = true;
                        ++tests;
                        // Large predecessors conservatively retain every low color.
                        if (candidates[u] & bit)
                        {
                            blocked = true;
                            break;
                        }
                    }
                }
                if (!blocked)
                {
                    proposed[v] = __builtin_ctzll(bit);
                    ++width;
                    hits += waiting;
                }
            }
            // Proposals cannot change any color another worker is still reading.
            #pragma omp for schedule(static)
            for (size_t j = 0; j < limit; ++j)
            {
                const Vertex v = compact ? active[j] : j;
                if (proposed[v] != uncolored)
                    colors[v] = proposed[v];
            }
            #pragma omp single
            {
                if (compact)
                    active.erase(remove_if(active.begin(), active.end(),
                                            [&](Vertex v) { return colors[v] != uncolored; }), active.end());
                stalled = width == 0;
                remaining -= width;
                metrics.widths.push_back(width);
                metrics.barriers += shortcut ? 4 : 3;
                width = 0;
            }
        }
    }
    if (stalled)
        throw runtime_error("coloring round made no progress");
    metrics.tests = tests;
    metrics.hits = hits;
}

void setSchedule(const string& schedule, int chunk)
{
    if (schedule == "static")
        omp_set_schedule(omp_sched_static, 0);
    else if (schedule == "guided")
        omp_set_schedule(omp_sched_guided, 1);
    else
        omp_set_schedule(omp_sched_dynamic, chunk);
}

void frontierColor(const Graph& graph, const Priority& priority, int threads,
                   const string& schedule, Workspace& work)
{
    const Vertex n = graph.size();
    if (n == 0)
        return;
    auto counters = make_unique<atomic<Vertex>[]>(n);
    vector<Vertex> current(n), next(n);
    vector<vector<Vertex>> queues(threads);
    vector<size_t> prefix(threads + 1);
    const Vertex maxDegree = graph.maxDegree();
    const int fixedChunk = schedule.rfind("dynamic:", 0) == 0
        ? static_cast<int>(unsignedValue(schedule.substr(8))) : 1;
    size_t count = 0;
    Vertex maxPred = 0;
    auto& metrics = work.metrics;
    auto& colors = work.colors;
    int chunk = fixedChunk;

    #pragma omp parallel num_threads(threads)
    {
        const int id = omp_get_thread_num();
        const int team = omp_get_num_threads();
        vector<Vertex> marks(maxDegree + 1, n);
        auto& local = queues[id];

        #pragma omp for schedule(static) reduction(max:maxPred)
        for (Vertex v = 0; v < n; ++v)
        {
            const Vertex d = predecessors(graph, priority, v);
            maxPred = max(maxPred, d);
            counters[v].store(d, memory_order_relaxed);
            if (!d)
                local.push_back(v);
        }
        // A prefix sum gives each worker an exclusive destination interval.
        #pragma omp single
        {
            for (int t = 0; t < team; ++t)
                prefix[t + 1] = prefix[t] + queues[t].size();
            count = prefix[team];
            metrics.barriers += 3;
        }
        copy(local.begin(), local.end(), current.begin() + prefix[id]);
        #pragma omp barrier

        while (count)
        {
            local.clear();
            if (schedule == "degree")
            {
                #pragma omp single
                {
                    Offset total = 0;
                    for (size_t j = 0; j < count; ++j)
                        total += graph.degree(current[j]);
                    const Offset average = total / count + 1;
                    chunk = max<Offset>(1, min<Offset>(256, min<Offset>(
                        count / (4ULL * team), 256 / average)));
                    ++metrics.barriers;
                }
            }
            setSchedule(schedule, chunk);
            #pragma omp for schedule(runtime)
            for (size_t j = 0; j < count; ++j)
            {
                const Vertex v = current[j];
                colors[v] = mex(graph, priority, v, colors, marks);
            }
            // The color barrier publishes writes. The atomics only count completed
            // predecessors. Their modification order elects exactly one enqueuer.
            #pragma omp for schedule(runtime)
            for (size_t j = 0; j < count; ++j)
            {
                const Vertex v = current[j];
                for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                {
                    const Vertex u = graph.adjacent[i];
                    if (priority.key[v] > priority.key[u] &&
                        counters[u].fetch_sub(1, memory_order_relaxed) == 1)
                        local.push_back(u);
                }
            }
            #pragma omp single
            {
                for (int t = 0; t < team; ++t)
                    prefix[t + 1] = prefix[t] + queues[t].size();
                metrics.widths.push_back(count);
                metrics.barriers += 5;
            }
            copy(local.begin(), local.end(), next.begin() + prefix[id]);
            #pragma omp barrier
            #pragma omp single
            {
                current.swap(next);
                count = prefix[team];
            }
        }
    }
    metrics.maxPredecessors = maxPred;
}
}

void colorGraph(const Graph& graph, const Priority& priority, const string& algo,
                int threads, const string& schedule, Workspace& work)
{
    if (algo == "v0")
        serialColor(graph, priority, work);
    else if (algo == "v3")
        frontierColor(graph, priority, threads, schedule, work);
    else
        scanColor(graph, priority, algo != "v1", algo == "v2", threads, work);
}
