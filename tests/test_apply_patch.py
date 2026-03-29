"""
tests/test_apply_patch.py — apply_patch 工具测试
测试场景：
1. Add File：patch 里只有 *** Add File，验证文件被创建
2. Update File：patch 里只有 *** Update File，验证目标行被替换
3. Delete File：patch 里只有 *** Delete File，验证文件被删除
4. 混合操作：同时 Add + Update + Delete，全部成功
5. 原子性测试：Update File 的目标文件不存在，返回验证失败，其他操作不执行
6. 路径穿越测试：file_path="../../etc/passwd"，返回 PermissionError 信息
7. 父目录自动创建：Add File 路径含不存在的父目录，mkdir -p 后创建成功
"""

import asyncio  # 标准库：异步支持
import shutil  # 标准库：目录删除
import tempfile  # 标准库：临时目录
from pathlib import Path  # 标准库：路径操作

import sys  # 标准库：系统路径
sys.path.insert(0, str(Path(__file__).parent.parent))  # 添加项目根目录到路径

from tools.apply_patch import apply_patch, parse_patch, apply_diff_to_file, FileOperation


async def test_add_file():
    """测试1：Add File —— 新文件被创建，内容与 patch 一致"""
    print("\n=== 测试1：Add File ===")

    # 创建临时目录
    with tempfile.TemporaryDirectory() as tmpdir:
        patch_text = f"""*** Begin Patch
*** Add File: src/hello.py
def hello():
    print("Hello, World!")

if __name__ == "__main__":
    hello()
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证文件被创建
        file_path = Path(tmpdir) / "src" / "hello.py"
        assert file_path.exists(), "文件应该被创建"

        # 验证内容正确
        content = file_path.read_text(encoding="utf-8")
        assert 'def hello():' in content, "内容应该包含函数定义"
        assert 'print("Hello, World!")' in content, "内容应该包含 print 语句"

        print("✅ 测试1通过：Add File 成功创建文件")


async def test_update_file():
    """测试2：Update File —— 目标行被替换，其他行不变"""
    print("\n=== 测试2：Update File ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 先创建原始文件
        original_file = Path(tmpdir) / "main.py"
        original_content = """def main():
    old_call()
    print("Done")

if __name__ == "__main__":
    main()
"""
        original_file.write_text(original_content, encoding="utf-8")

        # 构造 update patch
        patch_text = f"""*** Begin Patch
*** Update File: main.py
@@ 替换 old_call 为 new_call
-    old_call()
+    new_call()
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证文件内容
        updated_content = original_file.read_text(encoding="utf-8")
        assert 'new_call()' in updated_content, "应该包含 new_call()"
        assert 'old_call()' not in updated_content, "不应该包含 old_call()"
        assert 'print("Done")' in updated_content, "其他行应该保持不变"

        print("✅ 测试2通过：Update File 成功替换目标行")


async def test_delete_file():
    """测试3：Delete File —— 文件被删除"""
    print("\n=== 测试3：Delete File ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 先创建要删除的文件
        file_to_delete = Path(tmpdir) / "old_module.py"
        file_to_delete.write_text("# This is old code\n", encoding="utf-8")
        assert file_to_delete.exists(), "测试前文件应该存在"

        # 构造 delete patch
        patch_text = f"""*** Begin Patch
*** Delete File: old_module.py
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证文件被删除
        assert not file_to_delete.exists(), "文件应该被删除"

        print("✅ 测试3通过：Delete File 成功删除文件")


async def test_mixed_operations():
    """测试4：混合操作 —— 同时 Add + Update + Delete，全部成功"""
    print("\n=== 测试4：混合操作 ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 先创建需要 update 和 delete 的文件
        update_file = Path(tmpdir) / "config.py"
        update_file.write_text("DEBUG = False\n", encoding="utf-8")

        delete_file = Path(tmpdir) / "temp.txt"
        delete_file.write_text("temporary data\n", encoding="utf-8")

        # 构造混合 patch
        patch_text = f"""*** Begin Patch
*** Add File: utils/helper.py
def helper():
    return "I am a helper"
*** Update File: config.py
@@ 开启调试模式
-DEBUG = False
+DEBUG = True
*** Delete File: temp.txt
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证结果
        assert "3 成功，0 失败" in result, "应该显示 3 成功 0 失败"

        # 验证 Add
        add_file = Path(tmpdir) / "utils" / "helper.py"
        assert add_file.exists(), "新增文件应该存在"
        assert 'def helper():' in add_file.read_text(encoding="utf-8")

        # 验证 Update
        assert 'DEBUG = True' in update_file.read_text(encoding="utf-8")

        # 验证 Delete
        assert not delete_file.exists(), "删除的文件应该不存在"

        print("✅ 测试4通过：混合操作全部成功")


async def test_atomicity():
    """测试5：原子性 —— Update File 目标不存在，所有操作不执行，返回验证失败"""
    print("\n=== 测试5：原子性测试 ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 只创建 update 的目标文件（让 delete 的目标不存在）
        update_file = Path(tmpdir) / "existing.py"
        update_file.write_text("value = 1\n", encoding="utf-8")

        # 构造包含不存在文件的 patch
        patch_text = f"""*** Begin Patch
*** Add File: new_file.py
content = "new"
*** Update File: existing.py
@@ 修改值
-value = 1
+value = 2
*** Delete File: non_existent.py
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证返回验证失败
        assert "验证失败" in result, "应该返回验证失败"
        assert "未执行任何修改" in result, "应该说明未执行任何修改"

        # 验证其他操作也没有执行（原子性）
        new_file = Path(tmpdir) / "new_file.py"
        assert not new_file.exists(), "Add 操作不应该执行"

        # 验证 update 也没有执行（内容应该还是原来的）
        assert 'value = 1' in update_file.read_text(encoding="utf-8"), "Update 不应该执行"

        print("✅ 测试5通过：原子性保证，验证失败时所有操作回滚")


async def test_path_traversal():
    """测试6：路径穿越防护 —— file_path="../../etc/passwd" 返回权限拒绝错误"""
    print("\n=== 测试6：路径穿越测试 ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 构造包含路径穿越的 patch
        patch_text = f"""*** Begin Patch
*** Add File: ../../etc/passwd
malicious content
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证返回权限错误
        assert "路径穿越拒绝" in result, "应该返回路径穿越拒绝错误"

        print("✅ 测试6通过：路径穿越被正确阻止")


async def test_parent_dir_creation():
    """测试7：父目录自动创建 —— Add File 路径含不存在的父目录，mkdir -p 后创建成功"""
    print("\n=== 测试7：父目录自动创建 ===")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 构造深层目录的 patch
        patch_text = f"""*** Begin Patch
*** Add File: src/deep/nested/dir/module.py
# This is a deeply nested module
def deep_func():
    pass
*** End Patch"""

        # 执行 patch
        result = await apply_patch(patch_text, tmpdir)
        print(f"结果：{result}")

        # 验证文件被创建
        file_path = Path(tmpdir) / "src" / "deep" / "nested" / "dir" / "module.py"
        assert file_path.exists(), "深层目录中的文件应该被创建"

        # 验证内容正确
        content = file_path.read_text(encoding="utf-8")
        assert 'def deep_func():' in content, "内容应该正确"

        print("✅ 测试7通过：父目录自动创建成功")


async def run_all_tests():
    """运行所有测试"""
    print("=" * 60)
    print("apply_patch 工具测试开始")
    print("=" * 60)

    try:
        await test_add_file()
        await test_update_file()
        await test_delete_file()
        await test_mixed_operations()
        await test_atomicity()
        await test_path_traversal()
        await test_parent_dir_creation()

        print("\n" + "=" * 60)
        print("🎉 所有测试通过！")
        print("=" * 60)
        return True

    except AssertionError as e:
        print(f"\n❌ 测试失败：{e}")
        return False
    except Exception as e:
        print(f"\n💥 测试异常：{e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = asyncio.run(run_all_tests())
    exit(0 if success else 1)
