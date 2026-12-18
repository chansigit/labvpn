#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -f ocproxy_1.60.orig.tar.gz || curl -fsSLo ocproxy_1.60.orig.tar.gz https://deb.debian.org/debian/pool/main/o/ocproxy/ocproxy_1.60.orig.tar.gz
echo 'a7367647f07df33869e2f79da66b6f104f6495ae806b12a8b8d9ca82fb7899ac  ocproxy_1.60.orig.tar.gz' | sha256sum -c -
root=$PWD
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tar -xzf ocproxy_1.60.orig.tar.gz -C "$work"
cd "$work/ocproxy-1.60"
patch -p1 < "$root/private.patch"
sh autogen.sh
./configure --disable-vpnns CFLAGS="-O2 -ffunction-sections -fdata-sections" LDFLAGS="-static -Wl,--gc-sections"
make -j3 ocproxy
strip ocproxy
install -m 755 ocproxy "$root/labvpn-unix"
cc -std=c11 -Wall -Wextra -Werror -Os -s -static -pthread "$root/ssh-client.c" -o labvpn-ssh
install -m 755 labvpn-ssh "$root/labvpn-ssh"
