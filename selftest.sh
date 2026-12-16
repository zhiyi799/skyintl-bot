#!/usr/bin/env bash
# 一键自检:协议层单测 + 45 条指令端到端(会自己起服务端和假 QQ 网关,跑完自动清)
set -e
cd "$(dirname "$0")"
python3 tests/test_proto.py
python3 tests/test_wing_buffs.py
python3 tests/test_qq_e2e.py
