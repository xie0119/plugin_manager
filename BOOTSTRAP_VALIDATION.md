# 启动器 2.2.0 验证记录

安装包：dist/PluginManager-2.2.0-Setup-x64.exe
大小：42680475 字节
SHA256：db13fb682535a4e95bb839c00319f8b8dbca4a80b7015b8849429af72f83ce06

- 36 项启动生命周期、EXE 入口、仓库重置、插件界面及窗口操作测试通过。
- 原 start.py 已改名为 bootstrap.py；EXE 只编译 launcher_entry.py。
- 检查实际 EXE 模块归档，未包含外部 bootstrap 模块或 tkinter 模块。
- 使用真实 EXE、便携 pythonw.exe 和含中文及空格的路径运行探针；移除系统 Python/Git PATH 后，脚本仍正常执行，GetConsoleWindow() 为 0。
- 替换外部 bootstrap.py 后再次启动，新脚本生效，EXE 的 SHA256 保持不变。
- 脚本缺失、语法错误均返回失败并写日志；中文路径下的错误输出使用 UTF-8。交互启动错误对话框通过单元测试。
- 预览版在离线依赖检查后正常打开实际工具箱窗口；bootstrap.py 与 EXE 结束，业务窗口继续运行。
- 主程序与插件保持源码；仓库重置、更新失败保留本地版本、启动后关闭与无控制台行为的回归测试通过。
- 从最终安装包解出 3791 个文件，逐个 SHA256 校验通过；运行解出的 EXE，外部 bootstrap.py 完成便携环境检查。
- 发布目录在重新构建前整体保留到 dist/PluginManager-previous-*，不清空其中已有仓库、独立环境和日志。

日志：logs/entry.log 为 EXE 与外部脚本输出；logs/bootstrap.log 为环境准备日志；logs/application.log 为业务日志。

未执行系统级安装/卸载操作。本版未重新进行在线克隆与真实设备刷写测试。

机器可读结果：dist/installer-info.json、dist/verification-report.json、dist/entry-verification.json；预览结果位于 dist/PluginManager-UI-Preview/PluginManager/preview-verification.json 和 entry-verification.json。
