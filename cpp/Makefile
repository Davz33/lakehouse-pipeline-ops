CXX ?= c++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

.PHONY: all clean

all: build/lakehouse_loop

build/lakehouse_loop: src/main.cpp
	mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -rf build
