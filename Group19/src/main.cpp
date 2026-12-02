#include "cli.hpp"

#include <algorithm>
#include <cerrno>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <sched.h>
#include <unistd.h>
#include <omp.h>

using namespace std;

int main(int argc, char** argv)
try
{
    const auto options = parseOptions(argc, argv);
    if (options.help)
    {
        printUsage(cout);
        return 0;
    }
    const auto& algo = options.algo;
    if (algo.rfind("ref-colpack-", 0) == 0)
    {
        string driver = argv[0];
        const auto slash = driver.find_last_of('/');
        driver = slash == string::npos ? "colpack_driver" : driver.substr(0, slash + 1) + "colpack_driver";
        // libgomp may already have pinned this process to its first place.
        // Restore the allowed OpenMP places before the driver initializes libgomp.
        const int places = omp_get_num_places();
        if (places > 0)
        {
            cpu_set_t permitted;
            CPU_ZERO(&permitted);
            for (int place = 0; place < places; ++place)
            {
                vector<int> ids(omp_get_place_num_procs(place));
                omp_get_place_proc_ids(place, ids.data());
                for (int id : ids)
                    if (id >= 0 && id < CPU_SETSIZE)
                        CPU_SET(id, &permitted);
            }
            if (CPU_COUNT(&permitted) && sched_setaffinity(0, sizeof(permitted), &permitted))
                throw runtime_error("cannot restore OpenMP affinity before ColPack launch");
        }
        execvp(driver.c_str(), argv);
        const int launchError = errno;
        cerr << "SKIP: ColPack driver unavailable. Run scripts/setup_colpack.sh.\n";
        return launchError == ENOENT ? 77 : 2;
    }
    if (algo != "v0" && algo != "v1" && algo != "v1b" && algo != "v2" && algo != "v3")
        throw runtime_error("unknown algorithm: " + algo);

    const Graph graph = readGraph(options.graph, options.format);
    ofstream file;
    if (!options.csv.empty() && options.csv != "-")
    {
        file.open(options.csv);
        if (!file)
            throw runtime_error("cannot open CSV output");
    }
    ostream& out = file.is_open() ? file : cout;
    if (!options.csv.empty())
        csvHeader(out);

    Workspace oracle(graph.size());
    Priority serial;
    if (options.check && algo != "v0")
    {
        serial = makePriority(graph, options.order, options.seed, 1, false, options.priorityFile);
        colorGraph(graph, serial, "v0", 1, "static", oracle);
        checkColoring(graph, oracle.colors, true);
    }
    for (int sample = -options.warmup; sample < options.runs; ++sample)
    {
        Workspace work(graph.size());
        const auto start = omp_get_wtime();
        const auto priority = makePriority(graph, options.order, options.seed, options.threads,
                                           algo != "v0", options.priorityFile);
        const auto afterOrdering = omp_get_wtime();
        colorGraph(graph, priority, algo, options.threads, options.schedule, work);
        const auto end = omp_get_wtime();
        size_t used = graph.size() ? 1 + *max_element(work.colors.begin(), work.colors.end()) : 0;
        if (options.check)
        {
            used = checkColoring(graph, work.colors, true);
            if (algo != "v0")
            {
                if (priority.descending != serial.descending || priority.levels != serial.levels)
                    throw runtime_error("parallel priority or peel levels differ from v0");
                if (work.colors != oracle.colors)
                    throw runtime_error("parallel color vector differs from v0");
            }
        }
        if (sample < 0)
            continue;
        if (options.csv.empty())
            out << algo << ' ' << options.order << " n=" << graph.size() << " m=" << graph.edges()
                << " colors=" << used << " rounds=" << work.metrics.widths.size()
                << " check=" << (options.check ? "PASS" : "SKIP")
                << (options.check && algo != "v0" ? " equals_v0=YES" : "") << '\n';
        else
            csvRow(out, options, graph, sample + 1, afterOrdering - start, end - afterOrdering, used,
                   &priority, &work.metrics, options.check ? "PASS" : "SKIP",
                   options.check ? (algo == "v0" ? "REFERENCE" : "YES") : "NA");
        if (sample + 1 == options.runs)
        {
            writeVector(options.colorsFile, work.colors);
            if (!options.levelsFile.empty())
                writeVector(options.levelsFile, vector<Color>(priority.levels.begin(), priority.levels.end()));
            if (!options.profileFile.empty())
            {
                ofstream profile(options.profileFile);
                profile << "round,width\n";
                for (size_t r = 0; r < work.metrics.widths.size(); ++r)
                    profile << r + 1 << ',' << work.metrics.widths[r] << '\n';
                profile.close();
                if (!profile)
                    throw runtime_error("failed to write frontier profile");
            }
        }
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
