"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

派工路由固定挂在资源路由前面，避免 /pothole/dispatch 被 /{module}/{entry_id}
当成坑槽编号解析。
"""
from __future__ import annotations

from app.routers import dispatch, resource

ROUTERS = [dispatch, resource]
