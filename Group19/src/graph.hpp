#pragma once
#include <cstdint>
#include <string>
#include <vector>

using Vertex = std::uint32_t;
using Offset = std::uint64_t;
using Color = std::int64_t;
constexpr Color uncolored = -1;

struct Graph
{
    std::vector<Offset> offsets{0};
    std::vector<Vertex> adjacent;
    Vertex size() const { return offsets.size() - 1; }
    Offset edges() const { return adjacent.size() / 2; }
    Offset degree(Vertex v) const { return offsets[v + 1] - offsets[v]; }
    Vertex maxDegree() const;
};

Graph readGraph(const std::string& path, std::string format);
std::uint64_t unsignedValue(const std::string& value);
std::size_t checkColoring(const Graph& graph, const std::vector<Color>& colors, bool contiguous);
