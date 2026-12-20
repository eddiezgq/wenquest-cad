# 填充分析的求解器容器（测试 / 开发用）：Ubuntu 20.04 + OpenFOAM 7 + openInjMoldSim（GPLv3，当场从 GitHub 编）。
# 和 Windows 上 WSL 里装的是同一套（mod/WenQuest/moldflow_setup/setup-moldflow.sh）。
FROM ubuntu:20.04
ENV DEBIAN_FRONTEND=noninteractive
COPY setup-moldflow.sh openInjMoldSim-of7-wq26.patch /tmp/
RUN bash /tmp/setup-moldflow.sh v7.1 && rm -rf /var/lib/apt/lists/*
