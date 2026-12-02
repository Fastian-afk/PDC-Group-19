#pragma once
#include "color.hpp"

#include <iosfwd>

struct Options
{
    std::string graph, format = "auto", order = "ldf", algo = "v0", schedule = "static";
    std::string csv, priorityFile, colorsFile, levelsFile, profileFile;
    int threads = 4, runs = 1, warmup = 0, available = 1;
    std::uint64_t seed = 42;
    bool check = false, help = false;
};

Options parseOptions(int argc, char** argv);
void printUsage(std::ostream&);
void csvHeader(std::ostream&);
void csvRow(std::ostream&, const Options&, const Graph&, int run, double orderTime, double colorTime,
            std::size_t colors, const Priority*, const Metrics*, const std::string& validity,
            const std::string& equals);
void writeVector(const std::string&, const std::vector<Color>&);
