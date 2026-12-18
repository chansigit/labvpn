# labvpn

在一个 tmux 窗口运行 `labvpn up`，同一台 Linux 主机上、同一账号的其他窗口就能用原生 `ssh` 连接获准访问的目标。启动时无需指定目标 IP。使用 Stanford 的分流 VPN 配置。

这是独立的用户空间工具，未获 Stanford 官方认证。仅在网络管理员和集群规则允许时使用。请勿把交互式登录节点用作常驻服务。参考 [Stanford 的 Linux 认证流程](https://uit.stanford.edu/service/vpn/linux_builtin) 和 [Sherlock 的服务任务说明](https://www.sherlock.stanford.edu/docs/advanced-topics/service-jobs/)。

## 安装

需要 x86_64 Linux、Python 3.8+、OpenSSH 客户端、OpenConnect（需支持 `--no-external-auth` 和 `--script-tun`）。提供的程序是静态链接的 x86_64 Linux 版本。使用前先结束旧版 labvpn 会话。

在 Linux 终端运行下面的命令。下载并验证发布包后安装到自己的主目录，不需要 sudo 或 Docker。升级后可用 `labvpn --version` 确认版本。

```bash
(
  set -eu
  d=$(mktemp -d)
  trap 'rm -rf "$d"' EXIT
  cd "$d"
  url=https://github.com/chansigit/labvpn/releases/download/v2.0.1
  curl -fsSLO "$url/labvpn-linux-x86_64.tar.gz"
  curl -fsSLO "$url/SHA256SUMS"
  sha256sum -c SHA256SUMS
  tar -xzf labvpn-linux-x86_64.tar.gz
  python3 -I install.py
)
```

程序位于 `~/.local/opt/labvpn-v2`，入口是 `~/.local/bin/labvpn`。如果命令未找到，请执行 `export PATH="$HOME/.local/bin:$PATH"`，并检查当前环境能运行 `openconnect --version`。安装器会备份原有的 `~/.ssh/config`，在末尾加入带标记的配置块，并在写入前用 `ssh -G` 检查语法。已有的同名无关文件不会被覆盖。从 v2.0.0 升级时会原地替换程序和管理块。

## 使用

1. 在已激活 OpenConnect 环境的终端进入 `tmux new -As lab`。如果已在 tmux 里，直接在当前窗口运行。
2. 第一个窗口运行 `labvpn up`。默认用当前 Linux 账号作为 SUNet ID。如有不同，请用 `SUNET_ID=yourid labvpn up`。按提示输入密码、完成 Duo，等待 `Ready: native ssh`。
3. 按 Ctrl+B，松手后按 C，新建窗口。使用正常的 SSH 语法，下面的用户名和域名均为示例。

```bash
ssh alice@lab-a.example.org
ssh -p 2222 bob@lab-b.example.org
ssh alice@192.0.2.10
```

仍需核对实验室的 SSH 主机指纹，并使用自己的 SSH 凭据。VPN 登录和目标机器登录彼此独立。每个窗口里的 `hostname` 必须相同，且能访问同一份节点本地 /tmp。允许同一用户的不同 tmux 会话共享。

## 连接范围和排查

- VPN 就绪时，配置会作用于该节点该账号新发起的外部 OpenSSH 连接，包括使用 SSH 的 Git、scp 和 rsync。默认排除 localhost、IPv4 回环、::1、sherlock、Sherlock 域名及常见的集群节点名。它不更改机器的默认路由、系统 DNS 或其他账号的 SSH 配置。
- 已有的 SSH 控制连接或优先配置的 ProxyCommand、ProxyJump 等可能影响结果。使用 `ssh -G your-host | grep -E '^(hostname|proxycommand|proxyjump|proxyusefdpass|controlpath) '` 查看实际配置。需要本次直连时可使用 `ssh -o ProxyCommand=none -S none your-host`。
- `labvpn status` 检查本节点的进程锁和私有套接字，不保证某台机器可达。只支持 IPv4 和通过 VPN DNS 解析出 IPv4 的域名，建议用完整域名。实际访问受网关路由和实验室的权限控制。
- 首次成功后，OpenConnect 对可恢复的网络中断尝试重连最多一小时。会话失效后请重新运行 `labvpn up`。工具不保存密码或认证 Cookie，不会自行发送新的 Duo 验证。已断开的 SSH 需要重新连接。
- 在第一个窗口按 Ctrl+C 停止。停止后新的 SSH 恢复原有配置。此工具不提供断网保护，未启动或尚未就绪时 SSH 仍可按原有方式直连。
- 撤销 SSH 集成时，先停止 VPN，然后运行 `python3 -I ~/.local/opt/labvpn-v2/install.py --remove`。该操作保留备份和程序目录，只移除管理的配置块和命令软链接。

## 隔离与测试

[OpenConnect](https://www.infradead.org/openconnect/nonroot.html) 将隧道交给改过的 [ocproxy](https://github.com/cernekee/ocproxy)。它只在权限为 0700 的用户专属目录创建 Unix 套接字，不开 TCP 监听端口。连接两端都用 Linux SO_PEERCRED 检查 UID。每个通过 VPN 的 SSH 连接会运行一个静态编译的 `labvpn-ssh` 进程，双向转发标准输入和输出。检查连接和转发流量都不需要在当前窗口启动 Python。管理块不设置 `ProxyUseFdpass`，保留已有代理的传输方式。请勿为所有主机统一启用 `ProxyUseFdpass yes`。保护边界是 Linux UID，不能隔离同一账号下的其他进程或系统管理员。

Dockerfile 仅供开发者构建和测试。测试使用无外网的临时容器，真实运行 OpenSSH、tmux 和私有助手，模拟 VPN 端点和成功连接的响应，检查取消连接、DNS 超时后资源回收及多窗口路由。未使用实际 Stanford 凭据。构建脚本会校验下载的 ocproxy 1.60 源码。第三方许可见 [NOTICES.txt](NOTICES.txt)。

```bash
docker build --platform linux/amd64 -t labvpn-build:local .
docker run --platform linux/amd64 --rm -v "$PWD:/work" -w /work labvpn-build:local sh build.sh
docker run --platform linux/amd64 --rm --network none -v "$PWD:/work:ro" -w /work labvpn-build:local python3 -u test.py
```
