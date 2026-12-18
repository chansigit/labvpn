# labvpn

在一个 tmux 窗口运行 `labvpn up`，同一台 Linux 主机上、同一账号的其他窗口就能用原生 `ssh` 连接实验室机器。启动时无需指定目标 IP，也不需要 sudo 或 Docker。

## 安装

适用于 **x86_64 Linux**。需要 Python 3.8+、curl、OpenSSH 客户端，以及支持 `--no-external-auth` 和 `--script-tun` 的 OpenConnect。

首次安装、从 v2.0.x 升级，或旧版安装时遇到 `percent_expand: unknown key %i`，都可以运行下面这条命令。如果旧版正在运行，先在 VPN 窗口按 Ctrl+C 停止。

```bash
curl -fsSL https://github.com/chansigit/labvpn/releases/latest/download/get.py | python3 -I
```

这条命令直接运行 [GitHub 最新正式版](https://github.com/chansigit/labvpn/releases/latest)中的 [get.py](get.py)。安装器会核对发布清单中的 SHA-256，安装到 `~/.local/opt/labvpn-v2`，并创建 `~/.local/bin/labvpn`。如果要修改 `~/.ssh/config`，会先用 `ssh -G` 检查新配置并备份原文件。

运行 `labvpn --version` 确认版本。若提示找不到命令，请执行 `export PATH="$HOME/.local/bin:$PATH"`。

## 两个窗口开始使用

**窗口 1**　进入 tmux，激活能运行 `openconnect --version` 的环境，然后启动 VPN。

```bash
labvpn up
```

默认使用 Linux 用户名作为 SUNet ID。若两者不同，运行 `SUNET_ID=yourid labvpn up`。按终端提示输入密码并完成 Duo。看到 `Ready: native ssh` 后保留这个窗口。按 Ctrl+C 可停止 VPN。

**窗口 2**　按 Ctrl+B，松手后按 C 新建窗口。确认两个窗口的 `hostname` 相同，使用你自己的账号和目标地址。

```bash
ssh alice@lab-a.example.org
ssh -p 2222 bob@lab-b.example.org
ssh alice@192.0.2.10
```

VPN 登录和实验室机器的 SSH 登录彼此独立。仍需核对目标机器的主机指纹，并使用自己的 SSH 凭据。

## 更新

从 v2.1.0 起，升级只需一条命令。

```bash
labvpn update
```

命令会检查 GitHub 最新正式版。有新版时，它会自动下载对应版本、校验 SHA-256 并安装。已是最新版就退出，不会重复安装或降级。仅在手动运行更新命令时检查，日常使用 SSH 不触发检查。

| 命令 | 用途 |
| --- | --- |
| `labvpn update --check` | 只检查版本，不下载安装包，VPN 运行时也能用 |
| `labvpn update` | 检查并安装新版 |
| `labvpn --version` | 显示已安装的版本 |
| `labvpn status` | 检查本节点的进程锁和私有套接字 |

如果 VPN 正在运行，安装器会拒绝替换本节点的程序。请先结束依赖 VPN 的工作，在 VPN 窗口按 Ctrl+C，再运行 `labvpn update`。如果多个节点共享主目录，请先在各节点停止 labvpn，只在一处升级。升级后手动运行 `labvpn up`。

## 连接范围和排查

- **安装时报 `percent_expand: unknown key %i`？** v2.1.1 起由安装器直接写入当前账号的数字 UID，兼容 OpenSSH 7.4 和 7.5。重新运行上方安装命令即可。已安装 v2.1.0 的用户也可以运行 `labvpn update`。
- **哪些连接走 VPN？** 就绪后，当前账号在同一节点新开的外部 OpenSSH 连接默认走 VPN，包括使用 SSH 的 Git、scp 和 rsync。localhost、IPv4 回环、`::1`、`sherlock`、Sherlock 域名和常见的集群节点名默认直连。SSH 需要能访问同一份节点本地 `/tmp`。
- **怎么确认路由？** 执行 `ssh -G your-host | grep -E '^(hostname|proxycommand|proxyjump|controlpath) '`，查找 `labvpn-ssh connect`。已有的 ProxyCommand、ProxyJump 或控制连接可能优先。请勿全局启用 `ProxyUseFdpass yes`。仅本次直连可用 `ssh -o ProxyCommand=none -S none your-host`。
- **为什么显示已启动却连不上？** `labvpn status` 只检查本地代理。目标需有 IPv4 地址或能通过 VPN DNS 解析出 IPv4，建议使用完整域名。实际访问取决于网关路由和实验室权限。
- **断线后怎么办？** OpenConnect 会对可恢复的网络中断尝试重连最多一小时。会话失效后重新运行 `labvpn up`。工具不保存密码或认证 Cookie，不会自行发起新的 Duo 验证。中断的 SSH 连接需要重新建立。
- **如何撤销 SSH 集成？** 先停止 VPN，再运行 `python3 -I ~/.local/opt/labvpn-v2/install.py --remove`。此命令移除管理的配置块和命令软链接，保留备份及程序目录。

## 使用边界

labvpn 使用 Stanford 分流 VPN 配置，不修改系统默认路由、DNS 或其他账号的 SSH 配置。**未启动、尚未就绪或停止后，新的 SSH 连接仍可能直连。** 程序不提供断网保护。

[OpenConnect](https://www.infradead.org/openconnect/nonroot.html) 将隧道交给修改过的 [ocproxy](https://github.com/cernekee/ocproxy)。它在权限为 0700 的用户专属目录创建 Unix 套接字，不开 TCP 监听端口。两端通过 Linux SO_PEERCRED 检查 UID，不能隔离同一账号下的其他进程或系统管理员。每条经 VPN 的 SSH 连接由一个静态编译的 `labvpn-ssh` 进程转发，工作窗口无需启动 Python。

这是独立工具，未获 Stanford 官方认证。请仅在网络管理员与集群规则允许时使用，避免把交互式登录节点用作常驻服务。参考 [Stanford 的 Linux 认证流程](https://uit.stanford.edu/service/vpn/linux_builtin) 和 [Sherlock 的服务任务说明](https://www.sherlock.stanford.edu/docs/advanced-topics/service-jobs/)。

## 开发和发布

Dockerfile 仅供开发者构建和测试。构建时校验 ocproxy 1.60 源码。测试在断网容器中运行 OpenSSH、tmux 和私有助手，模拟 VPN 端点及 GitHub 下载，覆盖多窗口路由、UID 隔离、取消连接、DNS 超时和更新失败。第三方许可见 [NOTICES.txt](NOTICES.txt)。

```bash
docker build --platform linux/amd64 -t labvpn-build:local .
docker run --platform linux/amd64 --rm -v "$PWD:/work" -w /work labvpn-build:local sh build.sh
docker run --platform linux/amd64 --rm --network none -v "$PWD:/work:ro" -w /work labvpn-build:local python3 -Bu test.py
python3 package.py dist
```

维护者在 `VERSION` 中设置版本号，按 `vX.Y.Z` 创建 GitHub Release。把 `dist` 中的 `get.py`、`latest.json`、`labvpn-linux-x86_64.tar.gz` 和 `SHA256SUMS` 一起上传后再设为最新正式版。更新器读取 `latest.json`，按版本标签下载并核对安装包。清单和程序都来自同一 GitHub 仓库，校验依赖对该发布来源的信任。
