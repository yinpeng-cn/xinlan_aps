"""
测试运行入口脚本
用于运行所有测试用例或指定模块的测试

使用方法:
    # 运行所有测试
    python run_tests.py
    
    # 运行特定模块的测试
    python run_tests.py test_user_management
    
    # 运行特定测试用例
    python run_tests.py test_user_management::TestUserManagement::test_create_user
    
    # 带详细输出运行测试
    python run_tests.py -v
    
    # 运行测试并生成覆盖率报告
    python run_tests.py --cov
"""
import subprocess
import sys
from pathlib import Path


def run_tests(
    test_path: str = "",
    verbose: bool = False,
    coverage: bool = False,
    html_report: bool = False,
    markers: str = ""
):
    """
    运行测试
    
    Args:
        test_path: 测试文件路径或测试用例路径
        verbose: 是否显示详细输出
        coverage: 是否生成覆盖率报告
        html_report: 是否生成 HTML 覆盖率报告
        markers: pytest markers 表达式
    """
    # 构建 pytest 命令
    cmd = [sys.executable, "-m", "pytest"]
    
    # 添加详细选项
    if verbose:
        cmd.append("-v")
    
    # 添加覆盖率选项
    if coverage:
        cmd.extend([
            "--cov=app",
            "--cov-report=term-missing"
        ])
        
        if html_report:
            cmd.append("--cov-report=html:htmlcov")
    
    # 添加 markers 选项
    if markers:
        cmd.extend(["-m", markers])
    
    # 添加测试路径
    if test_path:
        # 如果是相对路径，转换为绝对路径
        if not Path(test_path).is_absolute():
            test_path = Path(__file__).parent / test_path
        cmd.append(str(test_path))
    else:
        # 默认运行 tests 目录下的所有测试
        cmd.append("tests")
    
    print(f"\n{'='*60}")
    print(f"运行测试命令：{' '.join(cmd)}")
    print(f"{'='*60}\n")
    
    # 运行测试
    try:
        result = subprocess.run(cmd, check=False)
        
        print(f"\n{'='*60}")
        if result.returncode == 0:
            print("✓ 测试全部通过!")
        else:
            print("✗ 部分测试失败!")
        print(f"{'='*60}\n")
        
        return result.returncode
    except Exception as e:
        print(f"\n✗ 运行测试时出错：{e}\n")
        return 1


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description="运行测试用例")
    parser.add_argument(
        "test_path",
        nargs="?",
        default="",
        help="测试文件路径或测试用例路径"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="显示详细输出"
    )
    parser.add_argument(
        "--cov",
        action="store_true",
        help="生成覆盖率报告"
    )
    parser.add_argument(
        "--html",
        action="store_true",
        help="生成 HTML 覆盖率报告"
    )
    parser.add_argument(
        "-m", "--markers",
        default="",
        help="pytest markers 表达式"
    )
    
    args = parser.parse_args()
    
    return run_tests(
        test_path=args.test_path,
        verbose=args.verbose,
        coverage=args.cov,
        html_report=args.html,
        markers=args.markers
    )


if __name__ == "__main__":
    sys.exit(main())
