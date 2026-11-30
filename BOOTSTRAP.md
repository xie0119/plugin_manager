# 稳定 EXE 与外部启动脚本

`PluginManager.exe` 只编译稳定的 `launcher_entry.py`，使用 onedir 目录模式。EXE 调用安装目录内的 `runtime/python/pythonw.exe`，运行外部 `bootstrap.py`；脚本负责显示启动器、检查环境、拉取仓库、安装依赖和运行 `main.py`。不编译、加密或混淆 `bootstrap.py`、业务界面与插件。

修改安装目录中的 `bootstrap.py`，下次双击 EXE 即可生效，不需要重新编译。EXE 不导入或回退执行内置启动脚本，脚本缺失或执行失败会明确报错，并将输出写入 `logs/entry.log`。修改 `launcher_entry.py` 才需要重新编译 EXE。

安装后布局：

```text
安装目录/
  PluginManager.exe            launcher_entry.py 编译的稳定引导入口
  _internal/                   EXE 自身的最小 Python 运行文件（不含 Tk/业务 Qt）
  bootstrap.py                 外部启动脚本，替换后下次启动生效
  launcher-config.json         仓库配置
  runtime/python/              便携 Python 3.12.10（pip / venv / Tk）
  runtime/git/                 MinGit 2.56.1
  repository/                 首次启动时克隆，包含 main.py
  .venv/                      首次启动时创建，安装业务依赖
  logs/entry.log               EXE 与外部脚本的启动输出
  logs/bootstrap.log           环境准备、更新、依赖安装日志
  logs/application.log         工具箱业务日志
```

用户直接安装 `PluginManager-2.2.0-Setup-x64.exe`，不需要安装 Python、Git 或执行下载脚本，也不依赖额外 .NET 安装。安装时不下载 Python/Git，不修改系统 PATH。打开 EXE 后先用便携 `pythonw.exe` 运行 `bootstrap.py`；脚本联网克隆仓库、安装依赖，再使用 `.venv/Scripts/pythonw.exe` 运行 `repository/main.py`，工作目录设为仓库根目录。

默认仓库为 `https://github.com/xie0119/plugin_manager.git`，分支跟随仓库 HEAD。可修改 `launcher-config.json`。本版不嵌入账号密码、不提供登录输入，沿用现有 Git 配置和凭据。

业务仓库更新仅允许快进合并，有本地修改时保留修改并跳过更新；更新网络失败时运行现有版本。依赖安装失败时不运行 main.py。准备阶段关闭启动器会取消当前启动。主窗口就绪后 `bootstrap.py` 结束，EXE 随之退出，main.py 独立运行；业务输出持续写入 logs/application.log。同一安装目录的主程序仍保持单实例。当前不会自动下载或覆盖安装目录中的 `bootstrap.py`，可以关闭启动器后手动替换它。

卸载只删除打包的文件，保留仓库、独立环境、日志和配置。

## 开发构建

使用 Windows x64 Python 3.10+：

```powershell
python -m pip install "pyinstaller>=6,<7" "zstandard>=0.22,<1"
python tools/build_release.py
python tools/build_installer.py --skip-build
```

也可直接 `python tools/build_installer.py` 自动完成两步。安装包输出为 `dist/PluginManager-2.2.0-Setup-x64.exe`；目录版为 `dist/PluginManager/`。`python tools/build_release.py --zip` 可额外生成便携 ZIP。

构建先在独立临时目录完成；已有 `dist/PluginManager/` 会整体保留到带时间戳的备份目录，包含其中已有仓库、独立环境和日志。安装包只允许使用未运行过的干净发布目录，避免将本地运行数据再次打包。

只有构建阶段下载官方 CPython MSI、MinGit ZIP 和 NSIS 的 MSYS2 原生 x64 发行包，验证固定 SHA256，缓存在 `build/downloads`。CPython 通过只读 MSI 数据库 API 和系统 CAB 提取工具展开，不调用安装服务、不注册系统 Python。NSIS 解压使用，不安装完整 MSYS2，不安装到系统。

源码开发仍可 `python main.py`。测试启动器可使用：

```powershell
python bootstrap.py --headless --check-environment --install-dir dist/PluginManager
python bootstrap.py --headless --prepare-only --install-dir dist/PluginManager
```

`--prepare-only` 只准备仓库和依赖，不启动业务界面。验收请使用单独安装目录，避免把测试仓库和日志再次打包。

保留各组件原始许可证：Python 来源为 python.org，Git 来源为 git-for-windows/git Release，NSIS 原生编译器来源为 MSYS2 官方软件仓库。业务插件所需额外依赖和外部程序仍需由仓库声明。

自动更新最多等待 update_timeout（默认 5 秒），超时或连接失败直接回退本地代码；不重复输出同一错误。startup_timeout 默认 60 秒，用于等待主窗口就绪。proxy_url 默认留空，沿用环境变量及 Windows 手动代理；需要时可填 HTTP/HTTPS 代理地址。首次没有本地仓库时仍必须联网，启动器不能修复网络本身的不可达。

EXE 使用 Windows GUI 子系统；外部启动脚本和业务界面均使用 pythonw.exe 运行。Git、pip 和环境检查子进程统一使用 CREATE_NO_WINDOW，不创建黑色控制台窗口。业务输出仍写入 logs/application.log。旧版本的 start.py 和 logs/start.log 不再使用，也不会作为脚本缺失时的回退入口。

标题行右侧提供“重置插件”。点击后先停止当前准备任务，再重新克隆配置的仓库；克隆和入口校验成功才替换旧目录。旧仓库（含自定义插件和设置）移入 repository-backups/，失败不清空旧目录。重置成功后继续安装依赖并启动主程序。准备期间不并发运行重置；取消或关闭可终止准备。也可使用 --reset-plugins --prepare-only 仅重拉并准备依赖。
