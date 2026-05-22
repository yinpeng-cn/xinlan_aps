"""
模型适配器包
"""
from .base import BaseModelAdapter
from .local_http_adapter import LocalHttpAdapter
from .cloud_http_adapter import CloudHttpAdapter

__all__ = ["BaseModelAdapter", "LocalHttpAdapter", "CloudHttpAdapter"]
