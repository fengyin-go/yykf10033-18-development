"""业务路由汇总：固定路径的审计证据包路由先注册，通用资源路由放最后，
避免 /api/audit 被动态的 /api/{module} 抢先匹配。"""
from __future__ import annotations

from app.routers import audit, resource

ROUTERS = [audit, resource]
