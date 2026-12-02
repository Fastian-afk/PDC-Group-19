root := ColPack
dirs := $(addprefix $(root)/src/,Utilities BipartiteGraphBicoloring BipartiteGraphPartialColoring GeneralGraphColoring Recovery SMPGC)
sources := $(foreach dir,$(dirs),$(wildcard $(dir)/*.cpp))
objects := $(patsubst $(root)/src/%.cpp,build/%.o,$(sources))
includes := $(addprefix -I,$(root)/inc $(dirs))

install/libColPack.a: $(objects)
	mkdir -p $(@D)
	$(AR) rcs $@ $^

build/%.o: $(root)/src/%.cpp
	mkdir -p $(@D)
	$(CXX) -std=c++11 -O3 -DNDEBUG -fopenmp -MMD -MP $(includes) -c $< -o $@

-include $(objects:.o=.d)
