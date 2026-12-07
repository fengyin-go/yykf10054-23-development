"""业务路由汇总：通用资源路由 + 申诉试诊流转专用路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import dispute, resource

ROUTERS = [resource, dispute]
