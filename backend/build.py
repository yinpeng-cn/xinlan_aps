"""
Nuitka 打包脚本 - 用于将 FastAPI 项目打包为独立可执行文件

使用方法:
    python build.py                 # 默认单文件模式
    python build.py --folder        # 文件夹模式

注意事项:
    - 必须在目标平台上执行打包（Linux 服务器上打包 Linux 可执行文件）
    - 不支持跨平台交叉编译
    - 项目使用 PostgreSQL 数据库
"""

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path


def get_project_root() -> Path:
	"""获取项目根目录"""
	return Path(__file__).parent


def build_with_nuitka(onefile: bool = True):
	"""
	使用 Nuitka 打包项目

	Args:
		onefile: 是否打包为单文件（默认True）
	"""
	project_root = get_project_root()
	current_platform = platform.system().lower()

	# 确定输出文件名（根据当前平台）
	output_name = "fastapiadmin"
	if current_platform == "windows":
		output_name = "fastapiadmin.exe"

	# 基础命令
	cmd = [
		sys.executable,
		"-m",
		"nuitka",
		"--standalone",  # 创建独立可执行文件
		"--enable-plugin=anti-bloat",  # 启用反膨胀插件
		"--enable-plugin=pkg-resources",  # pkg-resources支持
		"--include-package=app",  # 包含整个app包
		"--include-package=alembic",  # 包含alembic
		"--include-package=fastapi",  # 包含fastapi
		"--include-package=fastapi_limiter",  # 包含fastapi_limiter
		"--include-package=starlette",  # 包含starlette
		"--include-package=uvicorn",  # 包含uvicorn
		"--include-package=typer",  # 包含typer
		"--include-package=click",  # 包含click
		"--include-package=apscheduler",  # 包含apscheduler
		"--include-package=langchain",  # 包含langchain
		"--include-package=langchain_core",  # 包含langchain_core
		"--include-package=langchain_openai",
		"--include-package=langchain_anthropic",
		"--include-package=pydantic",  # 包含pydantic
		"--include-package=pydantic_settings",
		"--include-package=sqlalchemy",  # 包含sqlalchemy
		"--include-package=jinja2",  # 包含jinja2
		# MySQL 数据库驱动支持
		"--include-package=asyncmy",  # MySQL异步驱动 (C扩展，需要显式包含)
		"--include-package=pymysql",  # MySQL同步驱动
		"--include-module=asyncmy.connection",  # asyncmy连接模块
		"--include-module=asyncmy.auth",  # asyncmy认证模块（修复ImportError）
		# PostgreSQL 数据库驱动支持
		"--include-package=asyncpg",  # PostgreSQL异步驱动
		"--include-package=psycopg",  # PostgreSQL驱动
		"--include-module=asyncpg.protocol",  # asyncpg协议模块
		"--include-module=asyncpg.pgproto",  # asyncpg协议实现
		# 加密和安全相关
		"--include-package=cryptography",  # 加密库
		"--include-package=bcrypt",  # 密码加密
		"--include-package=passlib",  # 密码处理
		# 其他核心依赖
		"--include-package=redis",  # Redis支持
		"--include-package=loguru",  # 日志
		"--include-package=openpyxl",  # Excel处理
		"--include-package=pandas",  # 数据处理
		"--include-package=PIL",  # 图片处理 (Pillow - 使用导入名PIL而非pip包名pillow)
		# 其他可能需要的依赖
		"--include-package=typer",  # CLI框架
		"--include-package=alembic",  # 数据库迁移
		"--include-package=email_validator",  # 邮箱验证
		"--include-package=multipart",  # 表单解析 (pip包名python_multipart，导入名multipart)
		"--include-package=anyio",  # 异步IO
		"--include-package=sniffio",  # 异步检测
		"--include-package=h11",  # HTTP/1.1
		"--include-package=websockets",  # WebSocket支持
		"--output-dir=dist",  # 输出目录
		f"--output-filename={output_name}",  # 输出文件名
		"--remove-output",  # 清理临时文件
		"--assume-yes-for-downloads",  # 自动下载需要的依赖
		"--lto=no",  # 禁用链接时优化，加快打包速度
		"--prefer-source-code",  # 优先使用源代码，加快打包速度
		"--jobs=4",  # 并行编译，加快打包速度
		"--noinclude-setuptools-mode=nofollow",  # 不包含setuptools
		"--noinclude-IPython-mode=nofollow",  # 不包含IPython
	]

	# 单文件模式
	if onefile:
		cmd.append("--onefile")
		# 单文件模式下需要特殊处理数据文件
		# 使用 --onefile-tempdir-spec 指定解压目录
		cmd.append("--onefile-tempdir-spec={TEMP}/fastapiadmin_{PID}_{TIME}")
		# 单文件模式下禁用控制台窗口（Linux后台运行）
		if current_platform != "windows":
			cmd.append("--disable-console")

	# 平台特定的数据文件处理
	if onefile:
		# 单文件模式下，数据文件需要特殊处理
		# 使用 --include-package-data 包含静态文件到包内
		cmd.extend([
			"--include-package-data=app",  # 包含 app 包的数据文件
			# 注意：env/ 目录不打包进可执行文件，需要放在可执行文件同级目录下
			# 这样支持动态修改配置
		])
	else:
		# 文件夹模式下直接复制数据文件
		cmd.extend([
			"--include-data-dir=static=static",  # 包含静态文件
			"--include-data-file=alembic.ini=alembic.ini",  # 包含alembic配置
			"--include-data-file=banner.txt=banner.txt",  # 包含banner
			# 注意：env/ 目录不打包，需要手动放在输出目录下
		])

	# 添加主入口文件
	cmd.append("main.py")

	print("=" * 60)
	print("开始 Nuitka 打包...")
	print("=" * 60)
	print(f"项目目录: {project_root}")
	print(f"当前平台: {current_platform}")
	print(f"打包模式: {'单文件' if onefile else '文件夹'}")
	print(f"输出文件: {output_name}")
	print(f"数据库: MySQL / PostgreSQL")
	print(f"优化选项: LTO=否, 并行=4线程")
	print("-" * 60)
	print(f"命令: {' '.join(cmd)}")
	print("=" * 60)

	# 执行命令
	try:
		result = subprocess.run(
			cmd,
			cwd=project_root,
			check=True,
			capture_output=False,
		)
		print("=" * 60)
		print("✅ 打包成功!")
		print(f"输出目录: {project_root / 'dist'}")

		# 如果不是单文件模式，复制必要的数据文件到输出目录
		if not onefile:
			copy_data_files(project_root)

		print("=" * 60)
		return result.returncode
	except subprocess.CalledProcessError as e:
		print("=" * 60)
		print(f"❌ 打包失败: {e}")
		print("=" * 60)
		return e.returncode


def copy_data_files(project_root: Path):
	"""
	复制数据文件到输出目录（文件夹模式）
	"""
	dist_dir = project_root / "dist"
	output_dir = dist_dir / "fastapiadmin.dist" if (dist_dir / "fastapiadmin.dist").exists() else dist_dir

	# 确保静态文件目录存在
	static_dest = output_dir / "static"
	if not static_dest.exists():
		print(f"📁 复制静态文件到: {static_dest}")
		import shutil
		if (project_root / "static").exists():
			shutil.copytree(project_root / "static", static_dest, dirs_exist_ok=True)

	# 复制配置文件
	for config_file in ["alembic.ini", "banner.txt"]:
		src = project_root / config_file
		if src.exists():
			dst = output_dir / config_file
			if not dst.exists():
				print(f"📄 复制配置文件: {config_file}")
				import shutil
				shutil.copy2(src, dst)

	# 创建 env 目录提示
	env_dest = output_dir / "env"
	if not env_dest.exists():
		print(f"📁 创建 env 目录（请手动放置 .env 配置文件）: {env_dest}")
		env_dest.mkdir(exist_ok=True)


def main():
	parser = argparse.ArgumentParser(
		description="Nuitka 打包脚本 - FastAPI 项目打包工具（PostgreSQL版本）"
	)
	parser.add_argument(
		"--folder",
		action="store_true",
		help="打包为文件夹模式（默认是单文件模式）"
	)

	args = parser.parse_args()

	# 默认单文件模式，除非指定 --folder
	onefile = not args.folder

	sys.exit(build_with_nuitka(onefile=onefile))


if __name__ == "__main__":
	main()
