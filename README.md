# GNSS 定位数据采集软件

GNSS 定位数据采集软件是一个用于采集和处理 GNSS（全球导航卫星系统）定位数据的 Python 应用程序。

## 功能特性

- GNSS 数据实时采集
- 数据解析和处理
- 图形用户界面
- 报告生成
- 坐标系统转换
- 设备管理

## 项目结构

```
├── config/          # 配置文件
├── core/           # 核心功能模块
├── gui_components/ # GUI组件
├── gui_mainwindow/ # 主窗口
├── gui_plan/       # 计划页面
├── report/         # 报告生成
├── resource/       # 资源文件
├── main.py         # 主程序入口
└── requirements.txt # 依赖包列表
```

## 环境要求

- Python 3.11+
- 依赖包列表见 `requirements.txt`

## 安装和使用

1. 克隆项目

```bash
git clone <repository-url>
cd SixentsTestTools_v1
```

2. 激活虚拟环境

```bash
# Windows PowerShell
venv/Scripts/Activate.ps1

# Windows CMD
venv/Scripts/activate.bat
```

3. 安装依赖

```bash
pip install -r requirements.txt
```

4. 运行程序

```bash
python main.py
```

## 开发说明

项目使用虚拟环境管理依赖，确保在开发时激活虚拟环境。

## 许可证

[添加许可证信息]
