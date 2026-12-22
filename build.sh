#!/bin/sh
set -eu
PATH="$HOME/.cargo/bin:$PATH"
export PATH
RKNN_ROOT=${RKNN_ROOT:?Set RKNN_ROOT to rknpu2/runtime/Linux/librknn_api}
c++ -O3 -std=c++17 -fPIC -shared infer.cpp -I"$RKNN_ROOT/include" -L"$RKNN_ROOT/aarch64" -lrknnrt -lcrypto -Wl,-rpath,"$RKNN_ROOT/aarch64" -o libp2infer.so.new
mv -f libp2infer.so.new libp2infer.so
RUSTFLAGS="${RUSTFLAGS:-} -L native=$(pwd) -l dylib=p2infer -C link-arg=-Wl,-rpath,$(pwd)" cargo build --release --locked "$@"
