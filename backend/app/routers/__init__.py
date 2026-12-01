"""业务路由汇总：固定路径的协同路由在前，通用资源路由在后。

`/api/{module}` 是动态路径，会吞掉 `/api/shelter-handling/...` 这类固定前缀，
所以专有路由必须先注册；main.py 按本列表顺序 include。
"""
from __future__ import annotations

from app.routers import cross_module, shelter_handling, resource

ROUTERS = [cross_module, shelter_handling, resource]