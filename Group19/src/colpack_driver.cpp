#include "cli.hpp"
#include "ColPackHeaders.h"
#include "SMPGCColoring.h"

#include <climits>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <stdexcept>
#include <unistd.h>
#include <omp.h>

using namespace std;

namespace
{
class MatrixFile
{
public:
    string path;

    explicit MatrixFile(const Graph& graph)
    {
        char filename[] = "/tmp/gcolor-colpack-XXXXXX";
        const int fd = mkstemp(filename);
        if (fd < 0)
            throw runtime_error("cannot create temporary ColPack matrix");
        FILE* file = fdopen(fd, "w");
        if (!file)
        {
            close(fd);
            unlink(filename);
            throw runtime_error("cannot open temporary ColPack matrix");
        }
        fprintf(file, "%%%%MatrixMarket matrix coordinate pattern symmetric\n%u %u %llu\n",
                graph.size(), graph.size(), static_cast<unsigned long long>(graph.edges()));
        for (Vertex v = 0; v < graph.size(); ++v)
            for (auto i = graph.offsets[v]; i < graph.offsets[v + 1]; ++i)
                if (graph.adjacent[i] < v)
                    fprintf(file, "%u %u\n", v + 1, graph.adjacent[i] + 1);
        if (fclose(file))
        {
            unlink(filename);
            throw runtime_error("cannot write temporary ColPack matrix");
        }
        path = filename;
    }

    ~MatrixFile() { unlink(path.c_str()); }
    MatrixFile(const MatrixFile&) = delete;
    MatrixFile& operator=(const MatrixFile&) = delete;
};

class SerialLibrary : public ColPack::GraphColoringInterface
{
public:
    SerialLibrary(char* name, char* format) : GraphColoringInterface(SRC_FILE, name, format) {}
    void reset()
    {
        m_s_VertexOrderingVariant.clear();
        vector<int>().swap(m_vi_OrderedVertices);
        vector<int>().swap(m_vi_VertexColors);
    }
};

class ParallelLibrary : public ColPack::SMPGCColoring
{
public:
    explicit ParallelLibrary(const string& name) : SMPGCColoring(name, "mm") {}
    void reset()
    {
        vector<int>().swap(m_global_ordered_vertex);
        vector<int>().swap(m_vertex_color);
    }
};

class LibraryOutput
{
    int saved;

public:
    LibraryOutput() : saved(dup(STDOUT_FILENO))
    {
        cout.flush();
        fflush(stdout);
        if (saved < 0)
            throw runtime_error("cannot preserve stdout");
        if (dup2(STDERR_FILENO, STDOUT_FILENO) < 0)
        {
            close(saved);
            throw runtime_error("cannot redirect ColPack diagnostics");
        }
    }
    ~LibraryOutput()
    {
        cout.flush();
        fflush(stdout);
        dup2(saved, STDOUT_FILENO);
        close(saved);
    }
};
}

int main(int argc, char** argv)
try
{
    const auto o = parseOptions(argc, argv);
    if (o.help)
    {
        printUsage(cout);
        return 0;
    }
    if (!o.priorityFile.empty() || !o.levelsFile.empty() || !o.profileFile.empty())
        throw runtime_error("ColPack output supports colors only");
    if (o.algo.rfind("ref-colpack-", 0) != 0)
        throw runtime_error("select a ColPack algorithm");
    const Graph graph = readGraph(o.graph, o.format);
    if (graph.size() >= INT_MAX || graph.adjacent.size() >= INT_MAX)
        throw runtime_error("graph exceeds ColPack's signed 32-bit CSR");
    const bool parallel = o.algo.rfind("ref-colpack-omp", 0) == 0;
    const map<string, string> colpackOrders{{"ldf","LARGEST_FIRST"}, {"sdl","SMALLEST_LAST"},
                                           {"r","RANDOM"}, {"ff","NATURAL"}};
    MatrixFile matrix(graph);
    ofstream file;
    if (!o.csv.empty() && o.csv != "-")
    {
        file.open(o.csv);
        if (!file)
            throw runtime_error("cannot open CSV output");
    }
    ostream& out = file.is_open() ? file : cout;
    if (!o.csv.empty())
        csvHeader(out);

    unique_ptr<SerialLibrary> serialLibrary;
    unique_ptr<ParallelLibrary> parallelLibrary;
    if (graph.size())
    {
        LibraryOutput diagnostics;
        string fileFormat = "MM";
        if (parallel)
            parallelLibrary = make_unique<ParallelLibrary>(matrix.path);
        else
            serialLibrary = make_unique<SerialLibrary>(matrix.path.data(), fileFormat.data());
    }

    for (int sample = -o.warmup; sample < o.runs; ++sample)
    {
        vector<int> libraryColors;
        double orderTime = 0, colorTime = 0;
        if (graph.size() != 0)
        {
            LibraryOutput diagnostics;
            if (parallel)
            {
                auto& library = *parallelLibrary;
                library.reset();
                const auto start = omp_get_wtime();
                library.global_ordering(colpackOrders.at(o.order), nullptr);
                const auto afterOrder = omp_get_wtime();
                const auto status = library.Coloring(o.threads, o.order == "ldf" ? "D1_OMP_GMMP_LF" : "D1_OMP_GMMP_NT", 0);
                colorTime = omp_get_wtime() - afterOrder;
                orderTime = afterOrder - start;
                if (status != 1)
                    throw runtime_error(o.algo + " failed");
                library.get_vertex_colors(libraryColors);
            }
            else
            {
                auto& library = *serialLibrary;
                library.reset();
                const auto start = omp_get_wtime();
                const auto ordered = library.OrderVertices(colpackOrders.at(o.order));
                const auto afterOrder = omp_get_wtime();
                const auto colored = library.ColPack::GraphColoring::DistanceOneColoring();
                const auto end = omp_get_wtime();
                orderTime = afterOrder - start;
                colorTime = end - afterOrder;
                if (ordered != 1 || colored != 1)
                    throw runtime_error("ColPack serial ordering or coloring failed");
                library.GetVertexColors(libraryColors);
            }
        }
        const vector<Color> colors(libraryColors.begin(), libraryColors.end());
        // Report distinct colors even when the external algorithm leaves gaps.
        const auto used = checkColoring(graph, colors, false);
        if (sample < 0)
            continue;
        if (o.csv.empty())
            out << o.algo << ' ' << o.order << " n=" << graph.size() << " m=" << graph.edges()
                << " colors=" << used << " check=PASS\n";
        else
            csvRow(out, o, graph, sample + 1, orderTime, colorTime, used, nullptr, nullptr, "PASS", "NA");
        if (sample + 1 == o.runs)
            writeVector(o.colorsFile, colors);
    }
    if (file.is_open())
        file.close();
    if (!out)
        throw runtime_error("writing CSV output failed");
    return 0;
}
catch (const exception& error)
{
    cerr << "error: " << error.what() << '\n';
    return 2;
}
