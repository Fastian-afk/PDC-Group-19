#pragma once
#include "graph.hpp"

struct Priority
{
    std::vector<std::uint64_t> key;
    std::vector<Vertex> descending;
    std::vector<Vertex> levels;
    Vertex peelRounds = 0;
    Vertex degeneracy = 0;
};

std::uint64_t splitmix(std::uint64_t value);
Priority makePriority(const Graph&, const std::string& order, std::uint64_t seed,
                      int threads, bool parallel, const std::string& priorityFile);
