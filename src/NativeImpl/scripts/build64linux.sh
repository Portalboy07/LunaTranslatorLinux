#!/bin/bash
# Linux x64 构建（在WSL/Linux中运行），产物输出到 ../builds/Release_x64/
cd "$(dirname "$0")"

# 代理：如重新 configure 需要下载依赖，自行导出 http_proxy/https_proxy。

cmake --build ../build/linux -j $(nproc)

# 部署到 files/DLL64（-a保留 .so 版本软链）
mkdir -p ../../files/DLL64
cp -a ../builds/Release_x64/*.so* ../../files/DLL64/
