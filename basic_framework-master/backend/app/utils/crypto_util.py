"""
环境变量加密解密工具
用于保护 .env 文件中的敏感信息（如数据库密码、API密钥等）

使用说明:
1. 直接运行加密工具（交互式）:
   python env/crypto_util.py
   
2. 命令行加密:
   python env/crypto_util.py encrypt <plain_text>

3. 命令行解密:
   python env/crypto_util.py decrypt <encrypted_text>

4. 在 .env 文件中使用加密后的值，格式: ENC(加密后的字符串)
   例如: DATABASE_PASSWORD = "ENC(gAAAAABl...)"

5. 程序会自动检测 ENC() 前缀并解密
"""

import base64
import os
import re
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from app.config.path_conf import ENV_DIR

# 加密密钥从 backend/env/.env.{ENVIRONMENT} 的 CRYPTO_KEY 或 backend/env/.crypto_key 读取


class CryptoUtil:
	"""加密解密工具类"""

	# 加密密钥文件路径（存储在 env 目录下，兼容旧版本）
	KEY_FILE = ENV_DIR / ".crypto_key"
	# 加密字符串的前缀标识
	ENCRYPTED_PREFIX = "ENC("
	ENCRYPTED_SUFFIX = ")"

	@classmethod
	def get_default_key(cls) -> str:
		"""
		获取默认密钥（硬编码密钥优先）
		
		Returns:
			默认密钥字符串
		"""
		env_key = os.getenv("CRYPTO_KEY")
		if env_key:
			return env_key

		env = os.getenv("ENVIRONMENT", "dev")
		env_file = ENV_DIR / f".env.{env}"
		if env_file.exists():
			for line in env_file.read_text(encoding="utf-8").splitlines():
				line = line.strip()
				if not line or line.startswith("#") or "=" not in line:
					continue
				key, value = line.split("=", 1)
				if key.strip() == "CRYPTO_KEY":
					return value.split("#", 1)[0].strip().strip('"').strip("'")

		if cls.KEY_FILE.exists():
			return cls.KEY_FILE.read_text(encoding="utf-8").strip()

		raise FileNotFoundError(f"未找到加密密钥，请在 {env_file} 中配置 CRYPTO_KEY 或创建 {cls.KEY_FILE}")

	@classmethod
	def generate_key(cls) -> bytes:
		"""生成新的加密密钥"""
		return Fernet.generate_key()

	@classmethod
	def generate_key_file(cls, force: bool = False) -> str:
		"""
		生成密钥文件

		Args:
			force: 是否强制重新生成（会覆盖现有密钥）

		Returns:
			生成的密钥（base64编码的字符串）
		"""
		if cls.KEY_FILE.exists() and not force:
			raise FileExistsError(
				f"密钥文件已存在: {cls.KEY_FILE}\n"
				"如需重新生成，请设置 force=True，但这将使所有已加密的数据无法解密！"
			)

		key = cls.generate_key()
		cls.KEY_FILE.write_bytes(key)
		cls.KEY_FILE.chmod(0o600)  # 设置文件权限为仅所有者可读写

		print(f"✅ 密钥文件已生成: {cls.KEY_FILE}")
		print(f"⚠️  请妥善保管此文件，不要提交到版本控制系统！")

		return key.decode()

	@classmethod
	def load_key(cls, hardcoded_key: Optional[str] = None) -> bytes:
		"""
		加载加密密钥

		Args:
			hardcoded_key: 硬编码密钥（用于打包部署），优先级最高

		Returns:
			加密密钥（字节）

		Raises:
			FileNotFoundError: 密钥文件不存在时抛出
		"""
		# 优先使用传入的硬编码密钥
		if hardcoded_key:
			return hardcoded_key.encode()

		return cls.get_default_key().encode()

	@classmethod
	def get_cipher(cls, hardcoded_key: Optional[str] = None) -> Fernet:
		"""
		获取加密器实例
		
		Args:
			hardcoded_key: 硬编码密钥（用于打包部署）
		"""
		key = cls.load_key(hardcoded_key)
		return Fernet(key)

	@classmethod
	def encrypt_string(cls, plain_text: str, hardcoded_key: Optional[str] = None) -> str:
		"""
		加密字符串

		Args:
			plain_text: 待加密的明文字符串
			hardcoded_key: 硬编码密钥（用于打包部署）

		Returns:
			加密后的字符串（base64编码）
		"""
		if not plain_text:
			return plain_text

		cipher = cls.get_cipher(hardcoded_key)
		encrypted_bytes = cipher.encrypt(plain_text.encode())
		return encrypted_bytes.decode()

	@classmethod
	def decrypt_string(cls, encrypted_text: str, hardcoded_key: Optional[str] = None) -> str:
		"""
		解密字符串

		Args:
			encrypted_text: 加密后的字符串
			hardcoded_key: 硬编码密钥（用于打包部署）

		Returns:
			解密后的明文字符串

		Raises:
			InvalidToken: 解密失败时抛出
		"""
		if not encrypted_text:
			return encrypted_text

		try:
			cipher = cls.get_cipher(hardcoded_key)
			decrypted_bytes = cipher.decrypt(encrypted_text.encode())
			return decrypted_bytes.decode()
		except InvalidToken as e:
			raise ValueError(f"解密失败，可能是密钥不匹配或数据已损坏: {str(e)}")

	@classmethod
	def is_encrypted(cls, value: str) -> bool:
		"""
		判断字符串是否为加密格式

		Args:
			value: 待判断的字符串

		Returns:
			是否为加密格式（ENC(...)）
		"""
		if not value or not isinstance(value, str):
			return False

		return value.startswith(cls.ENCRYPTED_PREFIX) and value.endswith(cls.ENCRYPTED_SUFFIX)

	@classmethod
	def decrypt_if_encrypted(cls, value: Optional[str], hardcoded_key: Optional[str] = None) -> Optional[str]:
		"""
		如果是加密字符串则解密，否则返回原值

		Args:
			value: 待处理的字符串
			hardcoded_key: 硬编码密钥（用于打包部署）

		Returns:
			解密后的字符串或原值
		"""
		if not value:
			return value

		if cls.is_encrypted(value):
			# 提取 ENC(...) 中的加密内容
			encrypted_content = value[len(cls.ENCRYPTED_PREFIX):-len(cls.ENCRYPTED_SUFFIX)]
			try:
				return cls.decrypt_string(encrypted_content, hardcoded_key)
			except Exception as e:
				print(f"⚠️  解密失败: {str(e)}")
				return value

		return value

	@classmethod
	def encrypt_with_prefix(cls, plain_text: str, hardcoded_key: Optional[str] = None) -> str:
		"""
		加密字符串并添加 ENC() 前缀

		Args:
			plain_text: 待加密的明文
			hardcoded_key: 硬编码密钥（用于打包部署）

		Returns:
			带前缀的加密字符串，格式: ENC(encrypted_content)
		"""
		encrypted = cls.encrypt_string(plain_text, hardcoded_key)
		return f"{cls.ENCRYPTED_PREFIX}{encrypted}{cls.ENCRYPTED_SUFFIX}"


def main():
	"""命令行工具入口"""
	import sys

	if len(sys.argv) < 2:
		# 交互式模式
		print("=" * 60)
		print("  🔐 环境变量加密工具")
		print("=" * 60)
		print()
		print("请选择操作:")
		print("  1. 加密字符串")
		print("  2. 解密字符串")
		print("  3. 退出")
		print()

		choice = input("请输入选项 [1-3]: ").strip()

		if choice == "1":
			plain_text = input("\n请输入要加密的字符串: ").strip()
			if not plain_text:
				print("❌ 错误: 字符串不能为空")
				sys.exit(1)

			encrypted = CryptoUtil.encrypt_with_prefix(plain_text)
			print("\n" + "=" * 60)
			print("✅ 加密成功！")
			print("=" * 60)
			print(f"\n加密结果:\n{encrypted}")
			print("\n💡 使用方法:")
			print(f"   在 .env 文件中设置: PASSWORD = \"{encrypted}\"")
			print("=" * 60)

		elif choice == "2":
			encrypted_text = input("\n请输入要解密的字符串（包含ENC(...)格式）: ").strip()
			if not encrypted_text:
				print("❌ 错误: 字符串不能为空")
				sys.exit(1)

			try:
				decrypted = CryptoUtil.decrypt_if_encrypted(encrypted_text)
				print("\n" + "=" * 60)
				print("✅ 解密成功！")
				print("=" * 60)
				print(f"\n解密结果: {decrypted}")
				print("=" * 60)
			except Exception as e:
				print(f"\n❌ 解密失败: {str(e)}")
				sys.exit(1)

		elif choice == "3":
			print("\n👋 再见！")
			sys.exit(0)
		else:
			print("\n❌ 无效的选项")
			sys.exit(1)
		return

	command = sys.argv[1]

	if command == "genkey":
		key = CryptoUtil.generate_key_file()
		print(f"当前使用的密钥文件: {CryptoUtil.KEY_FILE}")
		print(f"CRYPTO_KEY = \"{key}\"")

	elif command == "encrypt":
		if len(sys.argv) < 3:
			print("错误: 请提供要加密的字符串")
			print("用法: python crypto_util.py encrypt <plain_text>")
			sys.exit(1)
		plain_text = sys.argv[2]
		encrypted = CryptoUtil.encrypt_with_prefix(plain_text)
		print("=" * 60)
		print("✅ 加密成功！")
		print("=" * 60)
		print(f"\n加密结果:\n{encrypted}")
		print("\n💡 使用方法:")
		print(f"   在 .env 文件中设置: PASSWORD = \"{encrypted}\"")
		print("=" * 60)

	elif command == "decrypt":
		if len(sys.argv) < 3:
			print("错误: 请提供要解密的字符串")
			print("用法: python crypto_util.py decrypt <encrypted_text>")
			sys.exit(1)
		encrypted_text = sys.argv[2]
		try:
			decrypted = CryptoUtil.decrypt_if_encrypted(encrypted_text)
			print("=" * 60)
			print("✅ 解密成功！")
			print("=" * 60)
			print(f"\n解密结果: {decrypted}")
			print("=" * 60)
		except Exception as e:
			print(f"❌ 解密失败: {str(e)}")
			sys.exit(1)

	else:
		print(f"未知命令: {command}")
		print("\n可用命令:")
		print("  encrypt <text>  - 加密字符串")
		print("  decrypt <text>  - 解密字符串")
		print("  (无参数)        - 交互式模式")
		sys.exit(1)


if __name__ == "__main__":
	main()
