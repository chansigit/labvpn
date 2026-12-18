// Linux OpenSSH ProxyCommand. No Python or external commands on the SSH path.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <ctype.h>
#include <err.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static int cluster_node(const char *host)
{
    // Short names like sh04-ln08 or sh04-01n01. '?' in ssh_config also matches letters.
    const char *pattern = strlen(host) == 9 ? "sh##-ln##" : "sh##-##n##";
    for (; *pattern; ++pattern, ++host) {
        unsigned char c = *host;
        if (*pattern == '#' ? !isdigit(c) : tolower(c) != *pattern)
            return 0;
    }
    return !*host;
}

static int active(const char *host)
{
    if (cluster_node(host))
        return 0;
    int fd = open("lock", O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0)
        return 0;
    int busy = flock(fd, LOCK_SH | LOCK_NB) < 0 && errno == EWOULDBLOCK;
    close(fd);
    return busy;
}

static void write_all(int fd, const unsigned char *data, size_t len)
{
    while (len) {
        ssize_t n = write(fd, data, len);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            err(1, "write");
        data += n;
        len -= n;
    }
}

static void negotiate(int fd, const char *host, const char *port)
{
    unsigned char req[4 + 1 + 253 + 2] = {5, 1, 0, 1}, reply[10];
    size_t pos = 8;
    if (inet_pton(AF_INET, host, req + 4) != 1) {
        size_t len = strlen(host), label = 0;
        if (len && host[len-1] == '.')
            --len;
        if (!len || len > 253 || host[0] == '-')
            errx(1, "expected IPv4 or a DNS name");
        for (size_t i = 0; i < len; i++) {
            unsigned char c = host[i];
            if (c == '.' && label) {
                label = 0;
            } else if (!(isalnum(c) || c == '-' || c == '_') || ++label > 63) {
                errx(1, "invalid DNS name");
            }
        }
        if (!label)
            errx(1, "invalid DNS name");
        req[3] = 3;
        req[4] = len;
        memcpy(req + 5, host, len);
        pos = 5 + len;
    }
    char *end;
    long p = strtol(port, &end, 10);
    if (*end || p < 1 || p > 65535)
        errx(1, "invalid port");
    req[pos++] = p >> 8;
    req[pos++] = p & 255;

    write_all(fd, req, 3); // SOCKS5, one method, no authentication
    if (recv(fd, reply, 2, MSG_WAITALL) != 2 || memcmp(reply, "\005\000", 2))
        errx(1, "invalid private proxy greeting");
    write_all(fd, req, pos);
    if (recv(fd, reply, 10, MSG_WAITALL) != 10 || memcmp(reply, "\005\000\000\001", 4))
        errx(1, "VPN could not reach %s:%s. Check DNS, port and access.", host, port);
}

// Blocking copies in independent directions keep memory bounded under backpressure.
static void relay(int from, int to)
{
    unsigned char buf[32768];
    for (;;) {
        ssize_t n = read(from, buf, sizeof(buf));
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0)
            err(1, "read");
        if (!n)
            return;
        write_all(to, buf, n);
    }
}

static void *upload(void *arg)
{
    int fd = *(int *)arg;
    relay(STDIN_FILENO, fd);
    shutdown(fd, SHUT_WR);
    return NULL;
}

int main(int argc, char **argv)
{
    char dir[64];
    struct stat st;
    uid_t uid = getuid();
    snprintf(dir, sizeof(dir), "/tmp/labvpn-%lu", (unsigned long)uid);
    int root = open(dir, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (root < 0 || fstat(root, &st) || st.st_uid != uid ||
        (st.st_mode & 07777) != 0700 || fchdir(root))
        errx(1, "missing or unsafe private VPN directory");
    close(root);
    if (argc == 3 && !strcmp(argv[1], "active"))
        return !active(argv[2]);
    if (argc != 4 || strcmp(argv[1], "connect"))
        errx(1, "expected connect HOST PORT");

    struct sockaddr_un addr = {.sun_family = AF_UNIX, .sun_path = "ssh.sock"};
    struct ucred peer;
    socklen_t size = sizeof(peer);
    alarm(30);
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0 || connect(fd, (struct sockaddr *)&addr, sizeof(addr)))
        err(1, "private VPN socket");
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) ||
        size != sizeof(peer) || peer.uid != uid)
        errx(1, "wrong private proxy owner");
    negotiate(fd, argv[2], argv[3]);
    alarm(0);
    pthread_t thread;
    int rc = pthread_create(&thread, NULL, upload, &fd);
    if (rc)
        errx(1, "upload thread: %s", strerror(rc));
    relay(fd, STDOUT_FILENO);
    return 0;
}
