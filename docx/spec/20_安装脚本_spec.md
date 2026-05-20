# 安装脚本 - 功能规范 (Item 20)

## 概述
一键安装脚本，在全新机器上设置完整的 Hermes 记忆系统。

## 实现
- `scripts/install_personal_assistant.sh`
- 步骤：Python 检查 → 目录创建 → 依赖安装 → 数据库初始化 → 环境配置
- 路径通过 `$@` 传递（非字符串插值）

## 测试
- shellcheck 验证；Python 内联数据库验证
