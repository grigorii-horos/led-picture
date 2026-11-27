# Host simulator: builds the portable core sources with g++ (needs system zlib).
CORE := ../../firmware/components/lp_core
SRCS := main.cpp $(wildcard $(CORE)/*.cpp)
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

lpsim: $(SRCS) $(wildcard $(CORE)/*.h)
	$(CXX) $(CXXFLAGS) -I$(CORE) -o $@ $(SRCS) -lz

clean:
	rm -f lpsim
.PHONY: clean
