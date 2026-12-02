#pragma once
#include "priority.hpp"

struct Metrics
{
    std::uint64_t tests = 0, hits = 0, barriers = 0;
    Vertex maxPredecessors = 0;
    std::vector<std::size_t> widths;
};

struct Workspace
{
    std::vector<Color> colors;
    Metrics metrics;
    explicit Workspace(Vertex n) : colors(n, uncolored) { metrics.widths.reserve(n); }
};

void colorGraph(const Graph&, const Priority&, const std::string& algo,
                int threads, const std::string& schedule, Workspace&);
