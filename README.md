# PluginManager

一个轻量的 PySide6 桌面工具启动器。保留原有浅灰背景、白色侧栏、蓝色选中态和左右分栏界面；宿主只负责发现插件、展示列表和嵌入界面。

插件是独立的工具，不依赖启动器的业务服务。当前示例支持独立运行和嵌入运行。

已接入“蓝牙批量 OTA”插件：在左侧选择后嵌入右侧，支持手表与 modem 批量升级、并发处理、版本核验及记录导出。源码位于 `plugins/bt_batch_ota_tool/`，业务代码复制自 BtBatchOtaTool，运行时不依赖原工具目录。根目录依赖清单已包含其蓝牙运行依赖。

已接入“蓝牙 Shell 调试”插件（`plugins/bt_shell_tool/`），与“蓝牙批量 OTA”同属“蓝牙工具”组。它提供 BLE 扫描连接、Shell 终端、命令历史、结果继续查询与设备信息查询，使用独立协议副本；说明见 [插件文档](plugins/bt_shell_tool/README.md)。

## 运行

需要 Python 3.10+。

Windows 下可双击根目录 `start.bat`：首次自动创建项目 `.venv`（优先使用 Python 3.11，也支持现有便携 Python 或其他 3.10+ 版本），安装根目录清单中的工具箱及插件依赖，再用该环境启动。后续启动复用 `.venv`，已满足的依赖不会重复下载；安装失败会保留报错并停止启动。

手动运行时，请使用同一个 Python 安装依赖和启动：

```powershell
python -m pip install -r requirements.txt
python main.py
```

也可使用 `python -m launcher`。指定外部插件目录：

```powershell
python main.py --plugins-dir D:\my-tools
```

窗口初次打开只读取描述文件；点击左侧工具才导入其代码。左侧按插件 `config.json` 中的 `category` 自动分组，同名组别合并，未填写时归入“其他工具”。分组标题显示数量并支持折叠；折叠只隐藏列表，不停止或卸载已经打开的工具。

F5 刷新插件，Ctrl+F 搜索。搜索覆盖名称、描述、组别和 `keywords`，自动展开命中的组别并隐藏没有结果的组别；清空搜索恢复原折叠状态。刷新会关闭已加载的插件界面，再扫描并恢复当前选择和组别折叠状态；尚未提交的界面状态由插件自行处理。

## 插件结构

每个插件使用一个独立目录：

```text
plugins/
  my_tool/
    config.json
    plugin.py
    helpers.py          # 可选，插件自己的业务模块
    resources/          # 可选
    requirements.txt    # 可选，插件自己声明依赖
    settings.json       # 可选，运行设置，由插件自行管理
```

启动器只扫描 `plugins/` 的直接子目录，不执行没有描述文件的脚本，不自动安装依赖。

### config.json

```json
{
  "id": "my_tool",
  "name": "我的工具",
  "description": "工具用途",
  "entry": "plugin.py",
  "version": "1.0.0",
  "category": "常用工具",
  "keywords": ["批处理", "文件管理"],
  "icon": "",
  "enabled": true
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| id | 是 | 唯一标识，1–64 位，以字母或数字开头，可含点、短横线和下划线 |
| name | 是 | 左侧显示名称 |
| entry | 是 | 插件目录内的 Python 入口文件，相对路径 |
| description | 否 | 描述，可搜索 |
| version | 否 | 展示用版本号 |
| category | 否 | 所属组别，填一个组名；同名自动归为一组，留空显示在“其他工具” |
| keywords | 否 | 搜索关键词字符串列表，例如 `["固件升级", "OTA"]`；不作为分组 |
| icon | 否 | 插件目录内的图标相对路径，留空则不显示图标 |
| enabled | 否 | 布尔值，默认 true；false 时不加载 |

缺失入口、错误字段、重复 ID 等问题会显示在启动器中，不影响其他有效插件。

组别由各插件自行声明，宿主不预设业务分类。例如蓝牙批量 OTA 配置 `"category": "蓝牙工具"`，文本工具配置 `"category": "文本工具"`。修改插件 `config.json` 后按 F5 刷新即可更新组别，无需修改宿主代码或重新编译 EXE。

### 最小入口

```python
import sys
from PySide6.QtWidgets import QApplication, QLabel


def create_widget(parent=None):
    return QLabel("我的工具", parent)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = create_widget()
    window.setWindowTitle("我的工具")
    window.resize(800, 600)
    window.show()
    sys.exit(app.exec())
```

启动器唯一要求是 `create_widget(parent=None)` 返回有效的 `QWidget`。导入时不要创建 `QApplication`、打开窗口或启动业务任务。独立启动逻辑放在 `if __name__ == "__main__"` 内。

插件资源以 `Path(__file__).resolve().parent` 为基准，不能依赖当前工作目录，也不要导入 `launcher`。

嵌入时，每个插件拥有独立的 Python 包命名空间，可用 `from .helpers import ...` 导入自己的辅助模块，避免插件间同名模块冲突。直接执行 `plugin.py` 时没有包上下文；复杂的多文件工具可以使用自己的包入口或提供独立启动脚本。示例插件不依赖相对导入，可以直接运行：

```powershell
python plugins/folder_text_tool/plugin.py
```

### 界面风格

工具箱通过 `launcher.ui.theme.apply_theme(app)` 一次应用全局主题。通用控件的配色、字体、圆角、边框、焦点、禁用状态及下拉/增减箭头统一定义在 `launcher/ui/style.qss`，图标位于 `launcher/ui/assets/`。普通插件直接使用标准 Qt 控件即可继承，无需复制样式或依赖工具箱的 Python 模块。

以下可选属性用于声明控件用途，外观仍由全局主题管理。创建时设置即可：

| 控件及属性 | 用途 |
| --- | --- |
| `QPushButton.setProperty("secondary", True)` | 次级按钮 |
| `QLabel.setProperty("uiRole", "toolTitle")` | 工具标题 |
| `QLabel.setProperty("uiRole", "sectionTitle")` | 分区标题 |
| `QLabel.setProperty("uiRole", "badge")` | 版本等徽标 |
| `QLabel.setProperty("uiRole", "status")` | 状态文字 |
| `QLabel.setProperty("uiRole", "hint")` | 辅助提示 |
| `QLabel.setProperty("uiRole", "helpText")` | 多行说明 |
| `QPlainTextEdit.setProperty("uiRole", "log")` | 浅色日志区 |
| `QWidget.setProperty("uiRole", "toolSurface")` | 工具内容背景 |

提示与说明文字（`hint`、`helpText`）统一沿用 OTA 提示的 13px 等效字号、0.5px 字间距及深灰文字色；设备表格统一使用较大的字号和行高。插件不再单独设置这些字体。

插件确有特殊需求时，在自己的控件或根面板上调用 `setStyleSheet()` 覆盖即可，只影响当前插件。现有插件也支持自行添加本地 `style.qss` 作为显式覆盖；默认不附带本地样式文件。嵌入时不要调用 `QApplication.setStyleSheet()`，以免改动其他插件。

现有插件在项目目录内独立运行时会读取同一份全局主题；没有全局主题文件时使用 Qt 默认样式或插件自己定义的局部样式。

### 任务与资源

嵌入界面在 GUI 主线程创建。文件批处理、网络请求等耗时任务由插件自行放入工作线程，界面更新通过 Qt 信号回到主线程。

刷新和退出会对已加载的插件调用 `QWidget.close()`，然后释放界面并清理其包及子模块。插件应在自己的 `closeEvent()` 中停止定时器、结束工作任务、关闭连接，接受关闭事件，并且不要启用 `WA_QuitOnClose`。启动器不能替插件安全终止未清理的线程。

有不能立即中断的任务时，插件可提供 `can_unload()`。返回 `False` 会阻止本次刷新或关闭，保留所有插件界面及模块。批量 OTA 插件会请求平稳停止并等待正在处理的设备完成；主窗口在退出等待结束后自动关闭。普通插件无需实现此方法。

`config.json` 只用于描述插件。业务数据、用户设置、日志和依赖全部由插件管理；示例将输入保存在自己的 `settings.json`，不会覆盖描述文件。

### 运行边界

嵌入插件与宿主共用一个进程和 Python 环境。命名空间隔离避免同名辅助模块冲突，不提供进程、权限或第三方依赖版本隔离。加载可信的本地插件；不同插件的第三方依赖需彼此兼容。

## 开发与验证

```powershell
python -m pip install -e ".[dev]"
python -m ruff check .
python -m unittest discover -s tests -v
```

测试使用 Qt offscreen，覆盖描述文件校验、延迟导入、模块隔离、失败重试、刷新清理、样式继承、示例功能和独立运行。

项目代码分为：

| 位置 | 职责 |
| --- | --- |
| launcher/manifest.py | 描述文件校验与目录扫描，无 Qt 依赖 |
| launcher/plugin_manager.py | 入口导入、控件缓存、模块和界面清理 |
| launcher/ui/ | 左右分栏界面、搜索和主题 |
| launcher/app.py | QApplication 创建与启动参数 |
| plugins/folder_text_tool/ | 无宿主依赖的完整示例 |
| tests/ | 回归测试 |

不再包含共享蓝牙、设备管理、事件总线、配置服务、运行时依赖安装或自定义二进制插件包。

## Windows 安装包

现在只编译 `launcher_entry.py` 为 EXE 引导入口，使用 PyInstaller onedir 目录版。EXE 调用自带的 `runtime/python/pythonw.exe` 运行外部 `bootstrap.py`，由它显示启动器、拉取仓库、安装依赖并运行 `main.py`。修改 `bootstrap.py` 后下次启动直接生效，无需重新编译 EXE；业务界面与插件也保留源码。

```powershell
python -m pip install "pyinstaller>=6,<7" "zstandard>=0.22,<1"
python tools/build_installer.py
```

也可双击 `build.bat`。输出 `dist/PluginManager-2.2.0-Setup-x64.exe`；目录版为 `dist/PluginManager/`。最终用户无需预装 Python、Git，也无需运行下载脚本。重新构建会将旧发布目录整体保留为 `dist/PluginManager-previous-时间戳-*`，再生成干净的新发布目录。

源码开发仍使用 `python main.py`。完整目录、仓库配置、更新与卸载说明见 [BOOTSTRAP.md](BOOTSTRAP.md)。
