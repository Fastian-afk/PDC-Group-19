#include "graph.hpp"
#include "priority.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <unordered_set>
#include <vector>

using namespace std;

int main(int argc, char** argv)
try
{
    if (argc != 5)
        throw runtime_error("usage: gen_graphs grid|er|pa|community|path N SEED FILE");
    const string family = argv[1];
    if (family != "grid" && family != "er" && family != "pa" && family != "community" && family != "path")
        throw runtime_error("unknown graph family");
    const uint64_t count = unsignedValue(argv[2]);
    if (count < 16 || count > 2000000)
        throw runtime_error("generator supports 16..2000000 vertices");
    const Vertex n = count;
    uint64_t state = unsignedValue(argv[3]);
    const auto randomBelow = [&](uint64_t limit)
    {
        const uint64_t threshold = (uint64_t{0} - limit) % limit;
        uint64_t word;
        do { word = splitmix(state++); } while (word < threshold);
        return word % limit;
    };

    vector<uint64_t> edges;
    edges.reserve(6 * count);
    const auto encode = [](Vertex a, Vertex b)
    {
        return (uint64_t(min(a, b)) << 32) | max(a, b);
    };
    if (family == "grid" || family == "path")
    {
        const Vertex columns = family == "path" ? n : static_cast<Vertex>(sqrt(n));
        for (Vertex v = 0; v < n; ++v)
        {
            if (v + 1 < n && (v + 1) % columns)
                edges.push_back(encode(v, v + 1));
            if (v + columns < n)
                edges.push_back(encode(v, v + columns));
        }
    }
    else if (family == "pa")
    {
        vector<Vertex> endpoints;
        endpoints.reserve(8 * count);
        for (Vertex v = 1; v < 5; ++v)
            for (Vertex u = 0; u < v; ++u)
            {
                edges.push_back(encode(v, u));
                endpoints.push_back(v);
                endpoints.push_back(u);
            }
        for (Vertex v = 5; v < n; ++v)
        {
            Vertex selected[4];
            for (auto it = begin(selected); it != end(selected); ++it)
            {
                do { *it = endpoints[randomBelow(endpoints.size())]; }
                while (find(begin(selected), it, *it) != it);
                edges.push_back(encode(v, *it));
            }
            for (Vertex u : selected)
            {
                endpoints.push_back(v);
                endpoints.push_back(u);
            }
        }
    }
    else
    {
        unordered_set<uint64_t> seen;
        const uint64_t possible = count * (count - 1) / 2;
        const uint64_t target = min(6 * count, possible);
        seen.reserve(target);
        constexpr Vertex blocks = 8;
        const Vertex blockSize = (n + blocks - 1) / blocks;
        while (edges.size() < target)
        {
            const Vertex a = randomBelow(n);
            Vertex b;
            if (family == "community" && randomBelow(100) < 85)
            {
                const Vertex start = (a / blockSize) * blockSize;
                b = start + randomBelow(min(n - start, blockSize));
            }
            else
                b = randomBelow(n);
            if (a != b && seen.insert(encode(a, b)).second)
                edges.push_back(encode(a, b));
        }
    }
    sort(edges.begin(), edges.end());
    ofstream output(argv[4]);
    output << n << ' ' << edges.size() << '\n';
    for (auto edge : edges)
        output << (edge >> 32) << ' ' << static_cast<Vertex>(edge) << '\n';
    output.close();
    if (!output)
        throw runtime_error("writing graph failed");
    return 0;
}
catch (const exception& e)
{
    cerr << "error: " << e.what() << '\n';
    return 2;
}
