#!/usr/bin/env sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
mkdir -p "$ROOT/engines/bin"
c++ -std=c++17 -O2 -DNDEBUG -Wall -Wextra -pedantic "$ROOT/engines/releaseluau/main.cpp" -o "$ROOT/engines/bin/releaseluau"
"$ROOT/engines/bin/releaseluau" --version
