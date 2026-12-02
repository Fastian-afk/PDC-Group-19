#include "graph.hpp"

#include <algorithm>
#include <charconv>
#include <fstream>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>

using namespace std;

uint64_t unsignedValue(const string& value)
{
    uint64_t result;
    const auto parsed = from_chars(value.data(), value.data() + value.size(), result);
    if (parsed.ec != errc{} || parsed.ptr != value.data() + value.size())
        throw runtime_error("invalid unsigned integer: " + value);
    return result;
}

Vertex Graph::maxDegree() const
{
    Offset result = 0;
    for (Vertex v = 0; v < size(); ++v)
        result = max(result, degree(v));
    return result;
}

Graph readGraph(const string& path, string format)
{
    ifstream input(path);
    if (!input)
        throw runtime_error("cannot open graph: " + path);
    if (format == "auto")
    {
        const auto suffix = path.substr(path.find_last_of('.') == string::npos
                                        ? path.size() : path.find_last_of('.'));
        format = suffix == ".mtx" ? "mtx" : suffix == ".snap" ? "snap" : "edge";
    }

    bool weighted = false;
    string line;
    if (format == "mtx")
    {
        string magic, kind, storage, field, symmetry, extra;
        getline(input, line);
        istringstream banner(line);
        if (!(banner >> magic >> kind >> storage >> field >> symmetry) || banner >> extra
            || magic != "%%MatrixMarket" || kind != "matrix" || storage != "coordinate"
            || (field != "pattern" && field != "integer" && field != "real" && field != "complex")
            || (symmetry != "general" && symmetry != "symmetric" &&
                symmetry != "skew-symmetric" && symmetry != "hermitian"))
            throw runtime_error("expected a Matrix Market coordinate banner");
        weighted = field != "pattern";
    }
    else if (format != "edge" && format != "snap")
        throw runtime_error("unknown input format: " + format);

    uint64_t n = 0, expected = 0, rows = 0;
    bool header = format == "snap";
    map<uint64_t, Vertex> labels;
    vector<pair<Vertex, Vertex>> edges;
    while (getline(input, line))
    {
        const auto start = line.find_first_not_of(" \t\r");
        if (start == string::npos || line[start] == '#' || line[start] == '%')
            continue;
        istringstream fields(line);
        string first, second, third, extra;
        if (!(fields >> first >> second))
            throw runtime_error("expected two integers in graph row");
        auto a = unsignedValue(first), b = unsignedValue(second);
        if (!header)
        {
            n = a;
            expected = b;
            if (format == "mtx")
            {
                if (a != b || !(fields >> third))
                    throw runtime_error("Matrix Market graph must be square with a count");
                expected = unsignedValue(third);
            }
            if (fields >> extra || n >= numeric_limits<Vertex>::max())
                throw runtime_error("invalid graph header");
            header = true;
            continue;
        }
        ++rows;
        if (format == "snap")
        {
            if (fields >> extra)
                throw runtime_error("SNAP graph must have two columns");
            labels.try_emplace(a);
            labels.try_emplace(b);
            if (labels.size() >= numeric_limits<Vertex>::max())
                throw runtime_error("too many SNAP vertices");
            // Keep original labels until their sorted dense IDs are known.
            continue;
        }
        if (weighted)
        {
            if (!(fields >> third))
                throw runtime_error("missing Matrix Market entry weight");
        }
        else if (fields >> extra)
            throw runtime_error("unexpected input column");
        if (format == "mtx")
        {
            if (a == 0 || b == 0)
                throw runtime_error("Matrix Market coordinates start at 1");
            --a;
            --b;
        }
        if (a >= n || b >= n)
            throw runtime_error("vertex ID outside graph");
        if (a != b)
            edges.emplace_back(min(a, b), max(a, b));
    }

    if (!header || (format != "snap" && rows != expected))
        throw runtime_error("missing header or incorrect edge count");
    if (format == "snap")
    {
        for (auto& entry : labels)
            entry.second = n++;
        input.clear();
        input.seekg(0);
        while (getline(input, line))
        {
            const auto start = line.find_first_not_of(" \t\r");
            if (start == string::npos || line[start] == '#' || line[start] == '%')
                continue;
            istringstream fields(line);
            string first, second;
            fields >> first >> second;
            const auto a = labels.at(unsignedValue(first)), b = labels.at(unsignedValue(second));
            if (a != b)
                edges.emplace_back(min(a, b), max(a, b));
        }
    }

    sort(edges.begin(), edges.end());
    edges.erase(unique(edges.begin(), edges.end()), edges.end());
    Graph graph;
    graph.offsets.resize(n + 1);
    for (const auto& edge : edges)
    {
        ++graph.offsets[edge.first + 1];
        ++graph.offsets[edge.second + 1];
    }
    for (size_t i = 1; i < graph.offsets.size(); ++i)
        graph.offsets[i] += graph.offsets[i - 1];
    auto writeAt = graph.offsets;
    graph.adjacent.resize(graph.offsets.back());
    // Sorted canonical pairs produce sorted lower and then upper neighbors.
    for (const auto& edge : edges)
    {
        graph.adjacent[writeAt[edge.first]++] = edge.second;
        graph.adjacent[writeAt[edge.second]++] = edge.first;
    }
    return graph;
}
