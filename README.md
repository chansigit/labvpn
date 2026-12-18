# labvpn

运行 `labvpn up`，完成登录后就能在当前终端或同一节点的其他 tmux 窗口使用原生 `ssh`。无需预先指定目标 IP，也不需要 sudo 或 Docker。

## 安装

适用于 **x86_64 Linux**。需要 Python 3.8+、curl、OpenSSH 客户端，以及支持 `--authenticate`、`--cookie-on-stdin`、`--no-external-auth` 和 `--script-tun` 的 OpenConnect。

首次安装、从 v2.0.x 升级，或旧版安装时遇到 `percent_expand: unknown key %i`，都可以运行下面这条命令。如果 VPN 正在运行，先用 `labvpn down` 停止。v2.1.x 及更早的版本请在 VPN 窗口按 Ctrl+C。

```bash
curl -fsSL https://github.com/chansigit/labvpn/releases/latest/download/get.py | python3 -I
```

这条命令直接运行 [GitHub 最新正式版](https://github.com/chansigit/labvpn/releases/latest)中的 [get.py](get.py)。安装器会核对发布清单中的 SHA-256，安装到 `~/.local/opt/labvpn-v2`，并创建 `~/.local/bin/labvpn`。如果要修改 `~/.ssh/config`，会先用 `ssh -G` 检查新配置并备份原文件。

运行 `labvpn --version` 确认版本。若提示找不到命令，请执行 `export PATH="$HOME/.local/bin:$PATH"`。

## 开始使用

在分配到的 Linux 节点上，激活能运行 `openconnect --version` 的环境，然后执行以下命令。

```bash
labvpn up
```

默认使用 Linux 用户名作为 SUNet ID。若两者不同，运行 `SUNET_ID=yourid labvpn up`。密码和 Duo 仍在当前终端交互验证。**看到绿色 `READY` 后，命令行会自动返回。** 不用添加 `&`，也无需专门留一个 tmux 窗口。

```bash
labvpn status
ssh alice@lab-a.example.org
ssh -p 2222 bob@lab-b.example.org
```

换成你自己的账号和主机名。其他窗口需使用相同的 Linux 账号、节点和节点本地 `/tmp`。VPN 登录和实验室机器的 SSH 登录彼此独立，仍需核对目标机器的主机指纹并使用自己的 SSH 凭据。

工作结束后运行 `labvpn down`。停止 VPN 会中断通过它建立的连接。后台进程仍受当前作业和节点策略约束，Slurm 作业结束后可能被清理。

| 命令 | 用途 |
| --- | --- |
| `labvpn up` | 在终端登录，SSH 代理就绪后在后台运行 |
| `labvpn up --foreground` | 保留前台连接及 OpenConnect 输出，便于排查问题 |
| `labvpn status` | 查看当前节点的 SSH 代理状态 |
| `labvpn down` | 停止本节点上自己的连接，也可用于前台模式 |

绿色 `READY` 表示本地代理就绪，黄色 `CONNECTING` 或 `BUSY` 表示正在连接或更新，红色 `OFFLINE` 表示已停止。只有就绪时 `labvpn status` 返回退出码 0。重定向、管道、`TERM=dumb` 或设置了 `NO_COLOR` 时不输出颜色。

### 终端提示

针对 Stanford 的 `Password:` 和 `Response:` 隐藏输入提示，labvpn 保留 Duo 的可选项，并将输入提示统一为以下两行。提示不含颜色，不等待换行。

```text
Please Input SUNET ID Password:
Choose MFA Response:
```

使用终端触发器时，请启用即时匹配。可分别使用以下正则表达式，允许行尾空格。

```regex
^Please Input SUNET ID Password:[ \t]*$
^Choose MFA Response:[ \t]*$
```

仅凭提示文字无法确认输入接收方。建议只在自己启动的登录流程中使用密码管理器，填入前确认，不要把密码写进触发器或脚本。Duo 仍由本人确认。OpenConnect 直接读取输入。默认模式用 `--authenticate` 完成登录，并通过匿名管道将会话 Cookie 传给后台 OpenConnect，不写入文件、命令行或环境变量。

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

如果 VPN 正在运行，安装器会拒绝替换本节点的程序。请先结束依赖 VPN 的工作，用 `labvpn down` 停止连接，再运行 `labvpn update`。v2.1.x 及更早版本请先在原窗口按 Ctrl+C。如果多个节点共享主目录，请先在各节点停止 labvpn，只在一处升级。升级后手动运行 `labvpn up`。如果后台启动失败，可运行 `labvpn up --foreground` 查看连接过程。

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

Dockerfile 仅供开发者构建和测试。构建时校验 ocproxy 1.60 源码。测试在断网容器中运行 OpenSSH、tmux 和私有助手，模拟 VPN 端点及 GitHub 下载，覆盖登录提示、后台启动与停止、多窗口路由、UID 隔离、取消连接、DNS 超时和更新失败。第三方许可见 [NOTICES.txt](NOTICES.txt)。

```bash
docker build --platform linux/amd64 -t labvpn-build:local .
docker run --platform linux/amd64 --rm -v "$PWD:/work" -w /work labvpn-build:local sh build.sh
docker run --platform linux/amd64 --rm --network none -v "$PWD:/work:ro" -w /work labvpn-build:local python3 -Bu test.py
python3 package.py dist
```

维护者在 `VERSION` 中设置版本号，按 `vX.Y.Z` 创建 GitHub Release。把 `dist` 中的 `get.py`、`latest.json`、`labvpn-linux-x86_64.tar.gz` 和 `SHA256SUMS` 一起上传后再设为最新正式版。更新器读取 `latest.json`，按版本标签下载并核对安装包。清单和程序都来自同一 GitHub 仓库，校验依赖对该发布来源的信任。
