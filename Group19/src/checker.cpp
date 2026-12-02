#include "graph.hpp"

#include <algorithm>
#include <stdexcept>
#include <vector>

std::size_t checkColoring(const Graph& graph, const std::vector<Color>& colors, bool contiguous)
{
    if (colors.size() != graph.size())
        throw std::runtime_error("incorrect color vector size");
    std::vector<unsigned char> seen(graph.size());
    std::size_t distinct = 0;
    Color highest = -1;
    for (Vertex v = 0; v < graph.size(); ++v)
    {
        const Color c = colors[v];
        if (c < 0 || c >= graph.size())
            throw std::runtime_error("invalid color at vertex " + std::to_string(v));
        highest = std::max(highest, c);
        if (!seen[c])
        {
            seen[c] = 1;
            ++distinct;
        }
        for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
        {
            const Vertex u = graph.adjacent[i];
            if (u > v && colors[u] == c)
                throw std::runtime_error("color conflict on edge " + std::to_string(v) + "-" + std::to_string(u));
        }
    }
    if (contiguous && highest + 1 != static_cast<Color>(distinct))
        throw std::runtime_error("gap in greedy colors");
    return distinct;
}
