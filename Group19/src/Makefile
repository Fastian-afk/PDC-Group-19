CXX ?= g++
CXXFLAGS ?= -O3
BASE := -std=c++17 -Wall -Wextra -Wpedantic -fopenmp
COMMON := graph.cpp checker.cpp cli.cpp
CORE := main.cpp color.cpp priority.cpp $(COMMON)
HEADERS := $(wildcard *.hpp)
CP := ../third_party/ColPack
CP_DIRS := $(CP)/inc $(addprefix $(CP)/src/,Utilities BipartiteGraphBicoloring BipartiteGraphPartialColoring GeneralGraphColoring Recovery SMPGC)
CP_FLAGS := $(foreach dir,$(CP_DIRS),-isystem $(dir))
CP_LIB := ../third_party/install/libColPack.a

.PHONY: all debug test bench sanitize colpack colpack-driver tables plots clean
all: gcolor gen_graphs

gcolor: $(CORE) $(HEADERS)
	$(CXX) $(BASE) $(CXXFLAGS) $(CORE) -o $@

gen_graphs: gen_graphs.cpp graph.cpp priority.cpp $(HEADERS)
	$(CXX) $(BASE) $(CXXFLAGS) gen_graphs.cpp graph.cpp priority.cpp -o $@

debug: gcolor-debug
gcolor-debug: $(CORE) $(HEADERS)
	$(CXX) $(BASE) -O0 -g -D_GLIBCXX_ASSERTIONS $(CORE) -o $@

gcolor-asan: $(CORE) $(HEADERS)
	$(CXX) $(BASE) -O1 -g -fno-omit-frame-pointer -no-pie -fsanitize=address,undefined $(CORE) -o $@

comma := ,
TSAN_WRAPS := $(addprefix -Wl$(comma)--wrap=,GOMP_parallel GOMP_barrier GOMP_loop_end GOMP_atomic_start GOMP_atomic_end)
gcolor-tsan: $(CORE) $(HEADERS) tsan_openmp.cpp Makefile
	$(CXX) $(BASE) -O1 -g -fno-omit-frame-pointer -no-pie -fsanitize=thread $(CORE) tsan_openmp.cpp $(TSAN_WRAPS) -o $@

colpack:
	../scripts/setup_colpack.sh
colpack-driver: colpack_driver
colpack_driver: colpack_driver.cpp $(COMMON) $(HEADERS) $(CP_LIB)
	$(CXX) $(BASE) $(CXXFLAGS) $(CP_FLAGS) colpack_driver.cpp $(COMMON) $(CP_LIB) -o $@

test: all
	../scripts/run_tests.sh
bench: all
	../scripts/run_bench.sh
sanitize: gcolor-asan gcolor-tsan gen_graphs
	../scripts/sanitize.sh
tables:
	../scripts/make_tables.py
plots:
	../scripts/make_plots.py
clean:
	rm -f gcolor gen_graphs gcolor-debug gcolor-asan gcolor-tsan colpack_driver
	rm -rf ../third_party/build ../third_party/install
