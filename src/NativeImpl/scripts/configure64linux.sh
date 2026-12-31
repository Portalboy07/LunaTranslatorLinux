#!/bin/bash
# Linux x64 配置（在WSL/Linux中运行，仅NativeUtils/CVUtils跨平台部分）
# 依赖：apt install build-essential cmake ninja-build git libopencv-dev protobuf-compiler libprotobuf-dev
cd "$(dirname "$0")"

# 代理：按需自行导出 http_proxy/https_proxy（不再强制使用 WSL 宿主机代理）。

for cmd in cmake ninja protoc; do
    command -v $cmd >/dev/null || { echo "缺少 $cmd：apt install build-essential cmake ninja-build protobuf-compiler libopencv-dev libprotobuf-dev"; exit 1; }
done

cmake ../CMakeLists.txt -B ../build/linux -G Ninja -DCMAKE_BUILD_TYPE=Release "$@"
