#include "cli.hpp"

#include <algorithm>
#include <climits>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <numeric>
#include <stdexcept>
#include <unistd.h>
#include <omp.h>

using namespace std;

namespace
{
int smallInteger(const string& value, int minimum, int maximum = INT_MAX)
{
    const auto parsed = unsignedValue(value);
    if (parsed < static_cast<uint64_t>(minimum) || parsed > static_cast<uint64_t>(maximum))
        throw runtime_error("integer out of range: " + value);
    return parsed;
}

string quote(const string& value)
{
    string result = "\"";
    for (char c : value)
    {
        if (c == '"')
            result += '"';
        result += c;
    }
    return result + '"';
}
}

Options parseOptions(int argc, char** argv)
{
    Options o;
    o.available = max(1L, sysconf(_SC_NPROCESSORS_ONLN));
    if (const char* available = getenv("GCOLOR_AVAILABLE"))
        o.available = smallInteger(available, 1);
    if (getenv("OMP_NUM_THREADS"))
        o.threads = omp_get_max_threads();

    bool explicitOrder = false;
    for (int i = 1; i < argc; ++i)
    {
        const string flag = argv[i];
        if (flag == "--check")
        {
            o.check = true;
            continue;
        }
        if (flag == "--help")
        {
            o.help = true;
            continue;
        }
        if (i + 1 >= argc)
            throw runtime_error("missing option value: " + flag);
        const string value = argv[++i];
        if (flag == "--graph") o.graph = value;
        else if (flag == "--format") o.format = value;
        else if (flag == "--algo") o.algo = value;
        else if (flag == "--order") { o.order = value; explicitOrder = true; }
        else if (flag == "--schedule") o.schedule = value;
        else if (flag == "--seed") o.seed = unsignedValue(value);
        else if (flag == "--threads") o.threads = smallInteger(value, 1);
        else if (flag == "--runs") o.runs = smallInteger(value, 1, 100000);
        else if (flag == "--warmup") o.warmup = smallInteger(value, 0, 100000);
        else if (flag == "--output-csv") o.csv = value;
        else if (flag == "--priority-file") o.priorityFile = value;
        else if (flag == "--colors-file") o.colorsFile = value;
        else if (flag == "--levels-file") o.levelsFile = value;
        else if (flag == "--profile-file") o.profileFile = value;
        else throw runtime_error("unknown option: " + flag);
    }
    if (o.help)
        return o;
    if (o.graph.empty())
        throw runtime_error("--graph is required");
    if (o.order != "ldf" && o.order != "sdl" && o.order != "r" && o.order != "ff")
        throw runtime_error("unknown order: " + o.order);
    if (o.schedule != "static" && o.schedule != "guided" && o.schedule != "degree" &&
        o.schedule != "dynamic")
    {
        if (o.schedule.rfind("dynamic:", 0) != 0)
            throw runtime_error("unknown schedule: " + o.schedule);
        smallInteger(o.schedule.substr(8), 1);
    }
    if (o.algo.rfind("ref-colpack-", 0) == 0)
    {
        if (o.algo == "ref-colpack-omp" && explicitOrder && o.order == "ldf")
            o.algo = "ref-colpack-omp-lf";
        string required;
        if (o.algo == "ref-colpack-lf" || o.algo == "ref-colpack-omp-lf") required = "ldf";
        else if (o.algo == "ref-colpack-sdl") required = "sdl";
        else if (o.algo == "ref-colpack-r") required = "r";
        else if (o.algo == "ref-colpack-ff" || o.algo == "ref-colpack-omp") required = "ff";
        else throw runtime_error("unknown ColPack algorithm: " + o.algo);
        if (explicitOrder && o.order != required)
            throw runtime_error(o.algo + " requires --order " + required);
        o.order = required;
    }
    const bool libraryParallel = o.algo.rfind("ref-colpack-omp", 0) == 0;
    if (o.algo == "v0" || (!libraryParallel && o.algo.rfind("ref-colpack-", 0) == 0))
        o.threads = 1;
    omp_set_dynamic(0);
    // Reject OpenMP limits that would silently change P, especially for GMMP.
    if (o.threads > omp_get_thread_limit())
        throw runtime_error("requested threads exceed OMP_THREAD_LIMIT");
    if (o.algo != "v3")
        o.schedule = libraryParallel ? "library" : "static";
    return o;
}

void printUsage(ostream& out)
{
    out << "gcolor --graph FILE [--format auto|edge|mtx|snap] [--algo v0|v1|v1b|v2|v3|ref-colpack-lf|ref-colpack-sdl|ref-colpack-r|ref-colpack-ff|ref-colpack-omp|ref-colpack-omp-lf]\n"
        "       [--order ldf|sdl|r|ff] [--seed N] [--threads P] [--schedule static|dynamic[:N]|guided|degree]\n"
        "       [--warmup N] [--runs N] [--check] [--output-csv FILE|-]\n"
        "       [--priority-file FILE] [--colors-file FILE] [--levels-file FILE] [--profile-file FILE]\n";
}

void csvHeader(ostream& out)
{
    out << "graph,n,m,max_degree,order,algo,threads,schedule,seed,run,hardware_threads,hardware_status,"
           "t_order_s,t_color_s,t_total_s,colors,rounds,width_min,width_mean,width_max,"
           "candidate_tests,shortcut_hits,barriers,max_predecessors,sdl_levels,degeneracy,check,equals_v0,warmups\n";
}

void csvRow(ostream& out, const Options& options, const Graph& graph, int run, double orderTime,
            double colorTime, size_t colors, const Priority* priority, const Metrics* metrics,
            const string& validity, const string& equals)
{
    out << setprecision(10) << quote(filesystem::path(options.graph).stem().string()) << ','
        << graph.size() << ',' << graph.edges() << ',' << graph.maxDegree() << ',' << options.order << ','
        << options.algo << ',' << options.threads << ',' << options.schedule << ',' << options.seed << ',' << run
        << ',' << options.available << ',' << (options.threads > options.available ? "OVERSUBSCRIBED" : "OK")
        << ',' << orderTime << ',' << colorTime << ',' << orderTime + colorTime << ',' << colors << ',';
    if (metrics && options.algo != "v0")
    {
        const auto& widths = metrics->widths;
        const auto extremes = minmax_element(widths.begin(), widths.end());
        const double average = widths.empty() ? 0 : double(graph.size()) / widths.size();
        out << widths.size() << ',' << (widths.empty() ? 0 : *extremes.first) << ','
            << average << ',' << (widths.empty() ? 0 : *extremes.second) << ',';
        if (options.algo == "v2")
            out << metrics->tests << ',' << metrics->hits;
        else
            out << ',';
        out << ',' << metrics->barriers << ',';
        if (options.algo == "v2" || options.algo == "v3")
            out << metrics->maxPredecessors;
        out << ',';
    }
    else
        out << ",,,,,,,,";
    if (priority && options.order == "sdl" && options.priorityFile.empty())
        out << priority->peelRounds << ',' << priority->degeneracy;
    else
        out << ',';
    out << ',' << validity << ',' << equals << ',' << options.warmup << '\n';
}

void writeVector(const string& path, const vector<Color>& values)
{
    if (path.empty())
        return;
    ofstream output(path);
    if (!output)
        throw runtime_error("cannot open output vector: " + path);
    for (auto value : values)
        output << value << '\n';
    output.close();
    if (!output)
        throw runtime_error("writing output vector failed");
}
