import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator

from app.common.enums import EnvironmentEnum
from app.config.path_conf import BASE_DIR, ENV_DIR

# 加密密钥从 backend/env/.env.{ENVIRONMENT} 的 CRYPTO_KEY 或 backend/env/.crypto_key 读取


class Settings(BaseSettings):
	"""系统配置类"""

	model_config = SettingsConfigDict(
		env_file_encoding="utf-8",
		extra="ignore",
		case_sensitive=True,  # 区分大小写
	)

	@classmethod
	def settings_customise_sources(
		cls,
		settings_cls,
		init_settings,
		env_settings,
		dotenv_settings,
		file_secret_settings,
	):
		"""自定义配置源，动态加载对应环境的 .env 文件"""
		from pydantic_settings import DotEnvSettingsSource

		env = os.getenv('ENVIRONMENT', 'dev')
		env_file = ENV_DIR / f".env.{env}"

		# 如果环境文件存在，则使用它
		if env_file.exists():
			return (
				init_settings,
				env_settings,
				DotEnvSettingsSource(
					settings_cls,
					env_file=env_file,
					env_file_encoding="utf-8",
					case_sensitive=True,
				),
			)
		else:
			# 环境文件不存在，仅使用环境变量和默认值
			print(f"⚠️  环境文件不存在: {env_file}，使用默认配置")
			return (init_settings, env_settings)

	@staticmethod
	def _decrypt_field(value: str) -> str:
		"""解密配置字段（如果已加密）"""
		if not value:
			return value

		try:
			# 延迟导入，避免循环依赖
			from app.utils.crypto_util import CryptoUtil
			return CryptoUtil.decrypt_if_encrypted(value)
		except Exception as e:
			# 如果解密失败或密钥文件不存在，返回原值并打印警告
			print(f"⚠️  配置解密警告: {str(e)}")
			return value

	# ================================================= #
	# ******************* 项目环境 ****************** #
	# ================================================= #
	ENVIRONMENT: EnvironmentEnum = EnvironmentEnum.DEV

	# ================================================= #
	# ******************* 服务器配置 ****************** #
	# ================================================= #
	SERVER_HOST: str = "0.0.0.0"  # 允许访问的IP地址
	SERVER_PORT: int = 8001  # 服务端口
	# Node-RED /hooks/aps-migrate endpoint, reachable from this backend.
	XINLAN_SYNC_HOOK_URL: str = ""
	XINLAN_SYNC_HOOK_TOKEN: str = ""
	# Node-RED /hooks/aps-mes-dispatch: writes the export packet into ERPUSER.X_CUSTOMORDERPLAN.
	XINLAN_MES_HOOK_URL: str = ""
	XINLAN_MES_HOOK_TOKEN: str = ""
	# Node-RED /hooks/aps-mes-gonxuhaos: reads existing GONXUHAOS so batches keep numbering across runs.
	XINLAN_MES_GONXUHAOS_URL: str = ""

	# ================================================= #
	# ******************* API文档配置 ****************** #
	# ================================================= #
	DEBUG: bool = True  # 调试模式
	TITLE: str = "🎉 FastapiAdmin 🎉 "  # 文档标题
	VERSION: str = "0.1.0"  # 版本号
	DESCRIPTION: str = (
		"该项目是一个基于python的web服务框架，基于fastapi和sqlalchemy实现。"  # 文档描述
	)
	SUMMARY: str = "接口汇总"  # 文档概述
	DOCS_URL: str = "/docs"  # Swagger UI路径
	REDOC_URL: str = "/redoc"  # ReDoc路径
	ROOT_PATH: str = "/api/v1"  # API路由前缀

	# ================================================= #
	# ******************** 日志配置 ******************** #
	# ================================================= #
	LOGGER_LEVEL: str = "DEBUG"  # 日志级别

	# ================================================= #
	# ******************** 跨域配置 ******************** #
	# ================================================= #
	CORS_ORIGIN_ENABLE: bool = True  # 是否启用跨域
	ALLOW_ORIGINS: list[str] = ["*"]  # 允许的域名列表
	ALLOW_METHODS: list[str] = ["*"]  # 允许的HTTP方法
	ALLOW_HEADERS: list[str] = ["*"]  # 允许的请求头
	ALLOW_CREDENTIALS: bool = True  # 是否允许携带cookie
	CORS_EXPOSE_HEADERS: list[str] = ["X-Request-ID"]

	# ================================================= #
	# ******************* 登录认证配置 ****************** #
	# ================================================= #
	SECRET_KEY: str  # JWT密钥
	ALGORITHM: str = "HS256"  # JWT算法
	ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 1440  # access_token过期时间(秒)24小时
	REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 1440  # refresh_token过期时间(秒)24小时
	OAUTH_ACCESS_TOKEN_EXPIRE_MINUTES: int = 7200  # OAuth2颁发token过期时间(秒)2小时
	OAUTH_REFRESH_TOKEN_EXPIRE_DAYS: int = 30  # OAuth2 refresh_token过期时间(天)
	OAUTH_AUTH_CODE_EXPIRE_MINUTES: int = 10  # OAuth2授权码过期时间(分钟)
	TOKEN_TYPE: str = "bearer"  # token类型
	TOKEN_REQUEST_PATH_EXCLUDE: list[str] = [
		"api/v1/auth/login",
		"api/v1/auth/sso-login",
		"api/v1/auth/captcha/get",
		"api/v1/oauth/token",
		"api/v1/oauth/authorize",
		"api/v1/system/oauth/client/info",
	]  # JWT / RBAC 路由白名单

	# ================================================= #
	# ******************* SSO安全配置 ****************** #
	# ================================================= #
	SSO_RATE_LIMIT_ENABLE: bool = True  # 是否启用SSO登录频率限制
	SSO_RATE_LIMIT_MAX_ATTEMPTS: int = 5  # 单IP每分钟最大尝试次数
	SSO_RATE_LIMIT_WINDOW_SECONDS: int = 60  # 频率限制窗口(秒)
	SSO_ALLOWED_ORIGINS: list[str] = []  # SSO postMessage允许的来源域名白名单（空=允许同源）
	OAUTH_PKCE_REQUIRED: bool = False  # 是否强制要求PKCE（生产环境建议True）

	@field_validator('SECRET_KEY', mode='before')
	@classmethod
	def decrypt_secret_key(cls, v: str) -> str:
		"""解密 JWT 密钥"""
		return cls._decrypt_field(v)

	# ================================================= #
	# ******************** 数据库配置 ******************* #
	# ================================================= #
	SQL_DB_ENABLE: bool = True  # 是否启用数据库
	SQL_SCRIPT_ENABLE: bool = True  # 是否启用 SQL 初始化脚本（启动时自动执行 backend/sql/{db_type}/*.sql）
	DATABASE_ECHO: bool | Literal["debug"] = False  # 是否显示SQL日志
	ECHO_POOL: bool | Literal["debug"] = False  # 是否显示连接池日志
	POOL_SIZE: int = 10  # 连接池大小
	MAX_OVERFLOW: int = 20  # 最大溢出连接数
	POOL_TIMEOUT: int = 30  # 连接超时时间(秒)
	POOL_RECYCLE: int = 1800  # 连接回收时间(秒)
	POOL_USE_LIFO: bool = True  # 是否使用LIFO连接池
	POOL_PRE_PING: bool = True  # 是否开启连接预检
	FUTURE: bool = True  # 是否使用SQLAlchemy 2.0特性
	AUTOCOMMIT: bool = False  # 是否自动提交
	AUTOFETCH: bool = False  # 是否自动刷新
	EXPIRE_ON_COMMIT: bool = False  # 是否在提交时过期

	# MySQL/PostgreSQL数据库连接
	DATABASE_TYPE: Literal["mysql", "postgres", "sqlite"] = "mysql"
	DATABASE_HOST: str = "localhost"
	DATABASE_PORT: int = 3306
	DATABASE_USER: str = "root"
	DATABASE_PASSWORD: str = ""
	DATABASE_NAME: str = "fastapiadmin"
	# 定时任务持久化地址；留空＝与主库同库（public.apscheduler_jobs）。dev 指向本地文件，避免与同库其他实例互相删除任务。
	SCHEDULER_JOBSTORE_URL: str = ""

	@field_validator('DATABASE_PASSWORD', mode='before')
	@classmethod
	def decrypt_database_password(cls, v: str) -> str:
		"""解密数据库密码"""
		return cls._decrypt_field(v)

	# ================================================= #
	# ******************** Redis配置 ******************* #
	# ================================================= #
	REDIS_ENABLE: bool = False  # 是否启用Redis
	REDIS_HOST: str = "localhost"
	REDIS_PORT: int = 6379
	REDIS_DB_NAME: int = 1
	REDIS_USER: str = ""
	REDIS_PASSWORD: str = ""

	@field_validator('REDIS_PASSWORD', mode='before')
	@classmethod
	def decrypt_redis_password(cls, v: str) -> str:
		"""解密 Redis 密码"""
		return cls._decrypt_field(v)

	# ================================================= #
	# ******************** 验证码配置 ******************* #
	# ================================================= #
	CAPTCHA_ENABLE: bool = True  # 是否启用验证码
	CAPTCHA_EXPIRE_SECONDS: int = 60 * 1  # 验证码过期时间(秒) 1分钟
	CAPTCHA_FONT_SIZE: int = 40  # 字体大小
	CAPTCHA_FONT_PATH: Path = BASE_DIR / "static" / "assets" / "font" / "Arial.ttf"  # 字体路径

	# ================================================= #
	# ********************* 日志配置 ******************* #
	# ================================================= #
	OPERATION_LOG_RECORD: bool = True  # 是否记录操作日志
	IGNORE_OPERATION_FUNCTION: list[str] = ["get_captcha_for_login"]  # 忽略记录的函数
	OPERATION_RECORD_METHOD: list[str] = [
		"POST",
		"PUT",
		"PATCH",
		"DELETE",
		"HEAD",
		"OPTIONS",
	]  # 需要记录的请求方法

	# ================================================= #
	# ******************* Gzip压缩配置 ******************* #
	# ================================================= #
	GZIP_ENABLE: bool = True  # 是否启用Gzip
	GZIP_MIN_SIZE: int = 1000  # 最小压缩大小(字节)
	GZIP_COMPRESS_LEVEL: int = 4  # 压缩级别(1-9)，级别4在CPU与压缩率之间最佳平衡

	# ================================================= #
	# ***************** 静态文件配置 ***************** #
	# ================================================= #
	STATIC_ENABLE: bool = True  # 是否启用静态文件
	STATIC_URL: str = "/static"  # 访问路由
	STATIC_DIR: str = "static"  # 目录名
	STATIC_ROOT: Path = BASE_DIR.joinpath(STATIC_DIR)  # 绝对路径

	# ================================================= #
	# ***************** 动态文件配置 ***************** #
	# ================================================= #
	UPLOAD_FILE_PATH: Path = Path("static/upload")  # 上传目录
	UPLOAD_MACHINE: str = "A"  # 上传机器标识
	ALLOWED_EXTENSIONS: list[str] = [  # 允许的文件类型
		".gif",
		".jpg",
		".jpeg",
		".png",
		".ico",
		".svg",
		".xls",
		".xlsx",
		".pdf",
		".doc",
		".docx",
		".ppt",
		".pptx",
		".txt",
		".zip",
		".rar",
		".7z",
		".mp4",
		".mp3",
		".avi",
		".mov",
		".webm",
		".json",
		".xml",
		".csv",
		".md",
	]
	MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 最大文件大小(10MB)

	# ================================================= #
	# ***************** Swagger配置 ***************** #
	# ================================================= #
	SWAGGER_CSS_URL: str = "static/swagger/swagger-ui/swagger-ui.css"
	SWAGGER_JS_URL: str = "static/swagger/swagger-ui/swagger-ui-bundle.js"
	REDOC_JS_URL: str = "static/swagger/redoc/bundles/redoc.standalone.js"
	FAVICON_URL: str = "static/swagger/favicon.png"

	# ================================================= #
	# ******************* MinIO配置 ******************* #
	# ================================================= #
	UPLOAD_STORAGE_MODE: Literal["local", "minio", "both"] = "local"  # 上传存储模式: local-仅本地, minio-仅MinIO, both-同时保存
	MINIO_ENABLE: bool = False  # 是否启用MinIO
	MINIO_ENDPOINT: str = "localhost:9000"  # MinIO服务地址
	MINIO_ACCESS_KEY: str = ""  # 访问密钥
	MINIO_SECRET_KEY: str = ""  # 秘密密钥
	MINIO_BUCKET_NAME: str = "default"  # 默认存储桶名称
	MINIO_SECURE: bool = False  # 是否使用HTTPS

	@field_validator('MINIO_SECRET_KEY', mode='before')
	@classmethod
	def decrypt_minio_secret_key(cls, v: str) -> str:
		"""解密 MinIO Secret Key"""
		return cls._decrypt_field(v)

	# ================================================= #
	# ******************* 营销系统对接 ****************** #
	# ================================================= #
	MARKETING_BASE_URL: str = ""           # 营销系统 base URL；空字符串走 mock
	MARKETING_API_KEY: str = ""            # Bearer Token；空字符串表示免认证
	MARKETING_TIMEOUT: float = 10.0        # HTTP 超时秒数
	MARKETING_MOCK: bool = True            # 强制走 mock；true 时即使配了 BASE_URL 也走 mock

	# ================================================= #
	# ******************* 内网同步鉴权 ****************** #
	# ================================================= #
	XINLAN_INTERNAL_KEY: str = ""          # Node-RED 等内网同步调用的共享密钥；空字符串表示关闭该通道
	XINLAN_INTERNAL_TENANT_ID: str = "1"   # 共享密钥绑定的租户ID

	# ================================================= #
	# ******************* 请求限制配置 ****************** #
	# ================================================= #
	REQUEST_LIMITER_REDIS_PREFIX: str = "fastapiadmin:request_limiter:"

	# ================================================= #
	# ******************* 重构配置 ******************* #
	# ================================================= #
	@property
	def MIDDLEWARE_LIST(self) -> list[str | None]:
		"""获取项目根目录"""
		# 中间件列表
		MIDDLEWARES: list[str | None] = [
			"app.core.middlewares.CustomCORSMiddleware" if self.CORS_ORIGIN_ENABLE else None,
			"app.core.middlewares.RequestLogMiddleware" if self.OPERATION_LOG_RECORD else None,
			"app.core.middlewares.CustomGZipMiddleware" if self.GZIP_ENABLE else None,
		]
		return MIDDLEWARES

	@property
	def EVENT_LIST(self) -> list[str | None]:
		"""获取事件列表"""
		EVENTS: list[str | None] = [
			"app.core.database.redis_connect" if self.REDIS_ENABLE else None,
		]
		return EVENTS

	@property
	def ASYNC_DB_URI(self) -> str:
		"""获取异步数据库连接"""
		if self.DATABASE_TYPE not in ("mysql", "postgres", "sqlite"):
			raise ValueError(
				f"数据库驱动不支持: {self.DATABASE_TYPE}, 异步数据库请选择 mysql、postgres、sqlite"
			)
		db_connect: str = ""
		if self.DATABASE_TYPE == "mysql":
			db_connect = f"mysql+asyncmy://{self.DATABASE_USER}:{quote_plus(self.DATABASE_PASSWORD)}@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}?charset=utf8mb4"
		elif self.DATABASE_TYPE == "postgres":
			db_connect = f"postgresql+asyncpg://{self.DATABASE_USER}:{quote_plus(self.DATABASE_PASSWORD)}@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}"
		else:
			db_connect = f"sqlite+aiosqlite:///{self.DATABASE_NAME}.db"
		return db_connect

	@property
	def DB_URI(self) -> str:
		"""获取同步数据库连接"""
		if self.DATABASE_TYPE not in ("mysql", "postgres", "sqlite"):
			raise ValueError(
				f"数据库驱动不支持: {self.DATABASE_TYPE}, 同步数据库请选择 mysql、postgres、sqlite"
			)
		db_connect: str = ""
		if self.DATABASE_TYPE == "mysql":
			db_connect = f"mysql+pymysql://{self.DATABASE_USER}:{quote_plus(self.DATABASE_PASSWORD)}@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}?charset=utf8mb4"
		elif self.DATABASE_TYPE == "postgres":
			db_connect = f"postgresql+psycopg://{self.DATABASE_USER}:{quote_plus(self.DATABASE_PASSWORD)}@{self.DATABASE_HOST}:{self.DATABASE_PORT}/{self.DATABASE_NAME}"
		else:
			db_connect = f"sqlite:///{self.DATABASE_NAME}.db"
		return db_connect

	@property
	def REDIS_URI(self) -> str:
		"""获取Redis连接"""
		if self.REDIS_USER:
			return f"redis://{self.REDIS_USER}:{quote_plus(self.REDIS_PASSWORD)}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB_NAME}"
		else:
			return f"redis://:{quote_plus(self.REDIS_PASSWORD)}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB_NAME}"

	@property
	def FASTAPI_CONFIG(self) -> dict[str, Any]:
		"""获取FastAPI应用属性"""
		return {
			"debug": self.DEBUG,
			"title": self.TITLE,
			"version": self.VERSION,
			"description": self.DESCRIPTION,
			"summary": self.SUMMARY,
			"docs_url": None,
			"redoc_url": None,
			"root_path": self.ROOT_PATH,
			"responses": {
				200: {"description": "成功"},
				400: {"description": "请求参数错误"},
				401: {"description": "未认证"},
				403: {"description": "未授权"},
				404: {"description": "资源不存在"},
				422: {"description": "请求参数验证错误"},
				500: {"description": "服务器内部错误"},
			},
		}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
	"""获取配置实例（带缓存）"""
	return Settings()


def get_settings_no_cache() -> Settings:
	"""获取配置实例（不带缓存，用于重新加载）"""
	return Settings()


# 默认配置实例（首次导入时创建，使用默认环境或已设置的环境变量）
settings = get_settings()
